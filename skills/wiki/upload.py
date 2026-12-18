#!/usr/bin/env python3
"""
Upload markdown files to a BookStack wiki via the REST API.

The wiki address is BOOKSTACK_URL and auth is an API token pair (id + secret) issued in
BookStack under Profile -> Access & Security -> API Tokens, both in ~/.claude/.env. See README.md.

Mermaid handling: fenced ```mermaid blocks are NOT understood by BookStack.
They are rendered to PNG locally (mermaid-cli + a system Chrome) and uploaded
to the page's image gallery; the block is replaced by an <img> in the page HTML.

Dependencies:
  python3 -m pip install --user markdown    # --break-system-packages too on a Homebrew python3; README.md
  npm install --prefix ~/.claude/vendor/wiki-tools    # provides node_modules/.bin/mmdc
"""

import argparse
import glob
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Optional
import urllib.error
import urllib.parse
import urllib.request
import uuid

import markdown

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(SCRIPT_DIR, os.pardir, os.pardir, "lib"))
import claude_env  # noqa: E402

DEFAULT_ENV_FILE = str(claude_env.ENV_FILE)
# Installed dependencies live outside the skill: node_modules is ~415M against ~30K of skill text,
# and a skills/ subtree that size slows every scan, backup and grep over it.
VENDOR_DIR = os.path.expanduser("~/.claude/vendor/wiki-tools")

USER_AGENT = "wiki-uploader/2.0"
IMAGE_TYPE_GALLERY = "gallery"
LIST_COUNT_MAX = 500  # BookStack caps `count` at 500 on listing endpoints
HTTP_TOO_MANY_REQUESTS = 429
RETRY_AFTER_FALLBACK_SEC = 60
API_ERROR_EXCERPT = 300

# Fenced mermaid block: opening ```mermaid (or ~~~), body, matching closing fence.
MERMAID_FENCE_RE = re.compile(
    r"(?ms)^[ \t]*(`{3,}|~{3,})[ \t]*mermaid[ \t]*\n(.*?)\n[ \t]*\1[ \t]*$"
)

# Any code fence line; group 2 is the info string. Column 0 only: Python-Markdown's fenced_code,
# which renders the page, ignores the 1-3-space indent CommonMark allows.
CODE_FENCE_RE = re.compile(r"^(`{3,}|~{3,})(.*)$")

# src/href attribute in the converted HTML; local image references are picked out of these.
ASSET_ATTR_RE = re.compile(r'(?P<attr>src|href)="(?P<ref>[^"]+)"')
LOCAL_IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".gif", ".webp")

# /books/<book>[/(chapter|page)/<slug>] — the tail of any BookStack content URL.
CONTENT_PATH_RE = re.compile(
    r"^/?books/(?P<book>[^/]+)(?:/(?P<kind>chapter|page)/(?P<slug>[^/]+))?/?$"
)

# Leading YAML front matter (agent-written markdown carries it; BookStack would render it as text).
FRONT_MATTER_RE = re.compile(r"\A---[ \t]*\r?\n.*?\r?\n---[ \t]*(?:\r?\n|\Z)", re.DOTALL)

RESOURCE_BY_KIND = {"book": "books", "chapter": "chapters", "page": "pages"}

# Candidate Chrome/Chromium binaries for puppeteer when mermaid-cli ships no bundled browser.
CHROME_CANDIDATES = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
]
CHROME_CACHE_GLOBS = [
    os.path.expanduser(
        "~/.cache/puppeteer/chrome/*/chrome-mac*/Google Chrome for Testing.app/"
        "Contents/MacOS/Google Chrome for Testing"
    ),
    os.path.expanduser(
        "~/Library/Caches/ms-playwright/chromium*/chrome-mac/Chromium.app/"
        "Contents/MacOS/Chromium"
    ),
]


# --------------------------------------------------------------------------- #
# Credentials
# --------------------------------------------------------------------------- #
def resolve_token(args) -> str:
    """Build the `id:secret` token. CLI flags win over env vars, env vars over the file."""
    token_id = args.token_id or claude_env.get("BOOKSTACK_TOKEN_ID", args.env_file)
    secret = args.token_secret or claude_env.get("BOOKSTACK_TOKEN_SECRET", args.env_file)
    if not token_id or not secret:
        raise SystemExit(
            "ERROR: no API token. Provide --token-id/--token-secret, export "
            "BOOKSTACK_TOKEN_ID/BOOKSTACK_TOKEN_SECRET, or fill "
            f"{args.env_file} (keys: .env.example at the ~/.claude root)."
        )
    return f"{token_id}:{secret}"


_base_urls: dict[str, str] = {}
LOCAL_HOSTS = ("localhost", "127.0.0.1")


def is_secure_address(url: str) -> bool:
    """https with a host, or http to this machine: every request carries the token."""
    parts = urllib.parse.urlsplit(url)
    return bool(parts.hostname) and (
        parts.scheme == "https" or (parts.scheme == "http" and parts.hostname in LOCAL_HOSTS)
    )


def base_url(env_file: str = DEFAULT_ENV_FILE) -> str:
    """The wiki address: BOOKSTACK_URL from the environment, else from `env_file`.

    Resolved on its own, not bound to the token's source: a BOOKSTACK_URL exported in the shell wins over
    the file even when the token comes from the file or from flags (skills/wiki/README.md §Address and token).
    Read at the first request, not at import, so `--help` and the tests run without the key.
    There is no default address.
    """
    if env_file not in _base_urls:
        url = claude_env.get("BOOKSTACK_URL", env_file).rstrip("/")
        if not url:
            raise SystemExit(
                "ERROR: no wiki address. Export BOOKSTACK_URL or fill it in "
                f"{env_file} (keys: .env.example at the ~/.claude root)."
            )
        if not is_secure_address(url):
            raise SystemExit(
                "ERROR: BOOKSTACK_URL must start with https:// (http:// only for localhost or 127.0.0.1): "
                "the API token travels with every request."
            )
        _base_urls[env_file] = url
    return _base_urls[env_file]


# --------------------------------------------------------------------------- #
# Markdown / title helpers
# --------------------------------------------------------------------------- #
def strip_front_matter(md_text: str) -> str:
    """Drop leading YAML front matter — BookStack has no notion of it and would print it verbatim."""
    return FRONT_MATTER_RE.sub("", md_text, count=1)


def first_h1_index(lines: list[str]) -> Optional[int]:
    """Index of the first `# ` heading outside fenced code — a shell comment in a code block is not a title."""
    fence: Optional[str] = None
    for i, line in enumerate(lines):
        match = CODE_FENCE_RE.match(line)
        if match:
            marker = match.group(1)
            if fence is None:
                fence = marker
            elif marker[0] == fence[0] and len(marker) >= len(fence) and not match.group(2).strip():
                fence = None
            continue
        if fence is None and line.startswith("# "):
            return i
    return None


def md_to_html(md_text: str) -> str:
    """Convert markdown to HTML. Strips the first H1 (BookStack uses the name field for title)."""
    lines = md_text.split("\n")
    h1 = first_h1_index(lines)
    if h1 is not None:
        del lines[h1]
    return markdown.markdown(
        "\n".join(lines).strip(),
        extensions=["fenced_code", "tables", "toc"],
        output_format="html",
    )


def extract_title_from_md(md_text: str) -> str:
    """Extract page title from the first H1 in markdown."""
    lines = md_text.split("\n")
    h1 = first_h1_index(lines)
    return lines[h1][2:].strip() if h1 is not None else ""


# --------------------------------------------------------------------------- #
# Mermaid rendering
# --------------------------------------------------------------------------- #
def resolve_mmdc(explicit: Optional[str]) -> list[str]:
    """Return the command prefix to invoke mermaid-cli. Falls back to npx."""
    if explicit:
        return [explicit]
    vendored = os.path.join(VENDOR_DIR, "node_modules", ".bin", "mmdc")
    if os.path.exists(vendored):
        return [vendored]
    on_path = shutil.which("mmdc")
    if on_path:
        return [on_path]
    npx = shutil.which("npx")
    if npx:
        return [npx, "-y", "@mermaid-js/mermaid-cli"]
    raise RuntimeError(
        "mermaid-cli (mmdc) not found. Run `npm install --prefix ~/.claude/vendor/wiki-tools`, "
        "or `npm i -g @mermaid-js/mermaid-cli`, or pass --mmdc PATH."
    )


def resolve_chrome(explicit: Optional[str]) -> Optional[str]:
    """Locate a Chrome/Chromium binary for puppeteer (when none is bundled)."""
    if explicit:
        return explicit
    env = os.environ.get("PUPPETEER_EXECUTABLE_PATH")
    if env and os.path.exists(env):
        return env
    for path in CHROME_CANDIDATES:
        if os.path.exists(path):
            return path
    for pattern in CHROME_CACHE_GLOBS:
        matches = sorted(glob.glob(pattern))
        if matches:
            return matches[-1]
    return None


def render_mermaid(
    source: str, out_png: str, mmdc: list[str], chrome: Optional[str],
    scale: int, theme: str, background: str,
) -> None:
    """Render one mermaid diagram to PNG via mermaid-cli."""
    with tempfile.TemporaryDirectory() as tmp:
        mmd_path = os.path.join(tmp, "diagram.mmd")
        with open(mmd_path, "w", encoding="utf-8") as f:
            f.write(source)

        cmd = list(mmdc) + [
            "-i", mmd_path, "-o", out_png,
            "-b", background, "-s", str(scale), "-t", theme,
        ]
        env = dict(os.environ)
        env["PUPPETEER_SKIP_DOWNLOAD"] = "true"
        if chrome:
            cfg_path = os.path.join(tmp, "puppeteer.json")
            with open(cfg_path, "w", encoding="utf-8") as f:
                json.dump(
                    {"executablePath": chrome,
                     "args": ["--no-sandbox", "--disable-setuid-sandbox"]},
                    f,
                )
            cmd += ["-p", cfg_path]

        result = subprocess.run(cmd, env=env, capture_output=True, text=True)
        if result.returncode != 0 or not os.path.exists(out_png):
            raise RuntimeError(
                f"mermaid render failed (exit {result.returncode}):\n"
                f"{result.stdout}\n{result.stderr}"
            )


def extract_mermaid_blocks(md_text: str) -> tuple[str, list[str]]:
    """Replace each ```mermaid block with a unique placeholder token.

    Returns (markdown_with_placeholders, [diagram_source, ...]). Placeholders are
    pure-alphanumeric tokens that survive markdown conversion untouched.
    """
    sources: list[str] = []

    def repl(match: re.Match) -> str:
        sources.append(match.group(2))
        return placeholder_token(len(sources) - 1)

    new_md = MERMAID_FENCE_RE.sub(repl, md_text)
    return new_md, sources


def placeholder_token(index: int) -> str:
    return f"xMERMAIDDIAGRAM{index}PLACEHOLDERx"


def find_local_images(html: str, base_dir: str) -> dict[str, str]:
    """Relative src/href refs that resolve to an image file next to the markdown -> absolute path.

    Both attributes count: a clickable screenshot (`[![alt](img/x.jpg)](img/x.jpg)`) links the
    same file, and a href left relative would 404 on the wiki while the <img> itself renders.
    """
    found: dict[str, str] = {}
    for match in ASSET_ATTR_RE.finditer(html):
        ref = match.group("ref")
        if ref in found or ":" in ref or ref.startswith(("/", "#")):
            continue
        path = os.path.normpath(os.path.join(base_dir, urllib.parse.unquote(ref)))
        if path.lower().endswith(LOCAL_IMAGE_EXTENSIONS) and os.path.isfile(path):
            found[ref] = path
    return found


def has_mermaid(path: str) -> bool:
    if not os.path.exists(path):
        return False
    with open(path, encoding="utf-8") as f:
        return bool(MERMAID_FENCE_RE.search(f.read()))


# --------------------------------------------------------------------------- #
# BookStack REST client
# --------------------------------------------------------------------------- #
class ApiError(RuntimeError):
    pass


class BookStackApi:
    """Thin wrapper over /api. Every response is JSON except image upload, which posts multipart."""

    def __init__(self, token: str, env_file: str = DEFAULT_ENV_FILE):
        self.token = token
        self.env_file = env_file
        self._book_slugs: dict[int, str] = {}

    def api_url(self, path: str) -> str:
        return f"{base_url(self.env_file)}/api{path}"

    # --- transport --------------------------------------------------------- #
    def _send(self, req: urllib.request.Request) -> bytes:
        req.add_header("Authorization", f"Token {self.token}")
        req.add_header("User-Agent", USER_AGENT)
        for attempt in (1, 2):
            try:
                with urllib.request.urlopen(req) as resp:
                    return resp.read()
            except urllib.error.HTTPError as e:
                # BookStack throttles the API per minute; one wait-and-retry turns a
                # batch upload of many files into a slow success instead of a failure.
                if e.code == HTTP_TOO_MANY_REQUESTS and attempt == 1:
                    delay = self._retry_after(e)
                    print(f"  Rate limited by wiki, waiting {delay}s...")
                    time.sleep(delay)
                    continue
                raise ApiError(self._error_message(e)) from e
        raise ApiError("unreachable")

    @staticmethod
    def _retry_after(e: urllib.error.HTTPError) -> int:
        try:
            return max(1, int(e.headers.get("Retry-After", "")))
        except (TypeError, ValueError):
            return RETRY_AFTER_FALLBACK_SEC

    @staticmethod
    def _error_message(e: urllib.error.HTTPError) -> str:
        body = e.read().decode("utf-8", "replace")
        try:
            message = json.loads(body)["error"]["message"]
        except (ValueError, KeyError, TypeError):
            message = body.strip()[:API_ERROR_EXCERPT]
        hint = " — check the API token id/secret" if e.code in (401, 403) else ""
        return f"HTTP {e.code} from {e.url}: {message}{hint}"

    def request(self, method: str, path: str, payload: Optional[dict] = None) -> dict:
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(self.api_url(path), data=data, method=method)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        raw = self._send(req)
        return json.loads(raw) if raw else {}

    def list(self, resource: str, **filters) -> list[dict]:
        query = {f"filter[{k}]": v for k, v in filters.items()}
        query["count"] = LIST_COUNT_MAX
        return self.request("GET", f"/{resource}?{urllib.parse.urlencode(query)}")["data"]

    def _post_multipart(self, path: str, fields: dict[str, str],
                        file_field: str, file_path: str) -> dict:
        """POST a multipart/form-data request with one file part."""
        boundary = "----wikiuploader" + uuid.uuid4().hex
        crlf = "\r\n"
        body = bytearray()

        for name, value in fields.items():
            body.extend(f"--{boundary}{crlf}".encode())
            body.extend(
                f'Content-Disposition: form-data; name="{name}"{crlf}{crlf}'.encode()
            )
            body.extend(f"{value}{crlf}".encode())

        filename = os.path.basename(file_path)
        ctype = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        with open(file_path, "rb") as f:
            file_bytes = f.read()
        body.extend(f"--{boundary}{crlf}".encode())
        body.extend(
            f'Content-Disposition: form-data; name="{file_field}"; '
            f'filename="{filename}"{crlf}'.encode()
        )
        body.extend(f"Content-Type: {ctype}{crlf}{crlf}".encode())
        body.extend(file_bytes)
        body.extend(crlf.encode())
        body.extend(f"--{boundary}--{crlf}".encode())

        req = urllib.request.Request(self.api_url(path), data=bytes(body), method="POST")
        req.add_header("Content-Type", f"multipart/form-data; boundary={boundary}")
        return json.loads(self._send(req))

    # --- reference resolution ---------------------------------------------- #
    def _resolve(self, resource: str, ref: str) -> dict:
        """Resolve a numeric id / content URL / bare slug to a full API object.

        Accepts what a browser gives you (`https://wiki.example.org/books/x/page/y`, or the
        bare path), the id from the API, or a slug — a slug is only accepted when it is
        unique across the wiki, so an ambiguous one fails loudly instead of guessing.
        """
        ref = ref.strip()
        if ref.isdigit():
            return self.request("GET", f"/{resource}/{ref}")

        path = urllib.parse.urlparse(ref).path if "//" in ref else ref
        match = CONTENT_PATH_RE.match(path)
        if match and match.group("slug"):
            expected = {"chapter": "chapters", "page": "pages"}[match.group("kind")]
            if expected != resource:
                raise ApiError(f"{ref!r} points at a {match.group('kind')}, expected {resource[:-1]}")
            book = self._resolve("books", match.group("book"))
            return self._single(resource, ref, book_id=book["id"], slug=match.group("slug"))
        if match and resource == "books":
            return self._single(resource, ref, slug=match.group("book"))
        return self._single(resource, ref, slug=path.strip("/"))

    def _single(self, resource: str, ref: str, **filters) -> dict:
        found = self.list(resource, **filters)
        if len(found) != 1:
            raise ApiError(
                f"{resource[:-1]} {ref!r}: {len(found)} matches (expected exactly 1)"
            )
        # Listing entries are trimmed; re-read to get the full object.
        return self.request("GET", f"/{resource}/{found[0]['id']}")

    def find_book(self, ref: str) -> dict:
        return self._resolve("books", ref)

    def find_chapter(self, ref: str) -> dict:
        return self._resolve("chapters", ref)

    def find_page(self, ref: str) -> dict:
        return self._resolve("pages", ref)

    def resolve_any(self, ref: str) -> tuple[str, dict]:
        """Resolve a reference whose kind was not stated. Returns ('book'|'chapter'|'page', object).

        A URL carries its own kind. A bare slug is looked up across all three kinds and is
        accepted only when exactly one entity owns it. A bare numeric id is rejected: books,
        chapters and pages have independent id spaces, so `659` matches three different things
        and picking one would silently overwrite the wrong entity.
        """
        ref = ref.strip()
        if ref.isdigit():
            raise ApiError(
                f"{ref!r}: a bare numeric id is ambiguous here (books, chapters and pages have "
                "separate id spaces). Pass the page/chapter URL, or say the kind explicitly with "
                "--chapter / --update / --book."
            )

        path = urllib.parse.urlparse(ref).path if "//" in ref else ref
        match = CONTENT_PATH_RE.match(path)
        if match and match.group("slug"):
            kind = match.group("kind")
            return kind, self._resolve(RESOURCE_BY_KIND[kind], ref)
        if match:
            return "book", self.find_book(ref)

        slug = path.strip("/")
        hits = [
            (kind, item)
            for kind, resource in RESOURCE_BY_KIND.items()
            for item in self.list(resource, slug=slug)
        ]
        if len(hits) != 1:
            where = ", ".join(f"{k} #{i['id']} {i['name']!r}" for k, i in hits) or "nothing"
            raise ApiError(f"slug {slug!r}: {len(hits)} matches (expected exactly 1) — {where}")
        kind, item = hits[0]
        return kind, self.request("GET", f"/{RESOURCE_BY_KIND[kind]}/{item['id']}")

    def book_slug(self, book_id: int) -> str:
        if book_id not in self._book_slugs:
            self._book_slugs[book_id] = self.request("GET", f"/books/{book_id}")["slug"]
        return self._book_slugs[book_id]

    def content_url(self, kind: str, item: dict) -> str:
        return f"{base_url(self.env_file)}/books/{self.book_slug(item['book_id'])}/{kind}/{item['slug']}"

    # --- content operations ------------------------------------------------ #
    def find_or_create_chapter(self, book: dict, name: str, dry_run: bool = False) -> Optional[dict]:
        """Reuse a chapter with that exact name in the book, else create it (None under dry-run).

        Matching is by name, not by slug: BookStack transliterates cyrillic names into
        their slug, so a locally guessed slug would never match a russian chapter title.
        """
        wanted = name.strip().casefold()
        for chapter in self.list("chapters", book_id=book["id"]):
            if chapter["name"].strip().casefold() == wanted:
                print(f"  Chapter already exists: {self.content_url('chapter', chapter)}")
                return chapter
        if dry_run:
            print(f"  [dry-run] chapter '{name}' would be created in book '{book['name']}'")
            return None
        print(f"  Creating chapter '{name}'...")
        chapter = self.request("POST", "/chapters", {"book_id": book["id"], "name": name})
        print(f"  Chapter: {self.content_url('chapter', chapter)}")
        return chapter

    def create_page(self, target: dict, name: str, html: str) -> dict:
        print("  Creating page...")
        return self.request("POST", "/pages", {**target, "name": name, "html": html})

    def update_page(self, page_id: int, name: str, html: str) -> dict:
        print("  Saving page (PUT)...")
        return self.request("PUT", f"/pages/{page_id}", {"name": name, "html": html})

    def upload_image(self, page_id: int, png_path: str) -> str:
        """Upload an image to the page's gallery. Returns the full-size URL."""
        result = self._post_multipart(
            "/image-gallery",
            {"type": IMAGE_TYPE_GALLERY, "uploaded_to": str(page_id),
             "name": os.path.basename(png_path)},
            "image", png_path,
        )
        url = result.get("url")
        if not url:
            raise ApiError(f"gallery upload returned no url: {json.dumps(result)[:API_ERROR_EXCERPT]}")
        return url


# --------------------------------------------------------------------------- #
# Per-file processing
# --------------------------------------------------------------------------- #
def process_file(api: BookStackApi, filepath: str, target: dict, page: Optional[dict],
                 args, mmdc: list[str], chrome: Optional[str]) -> str:
    with open(filepath, encoding="utf-8") as f:
        md_content = strip_front_matter(f.read())

    title = args.title or extract_title_from_md(md_content)
    if not title:
        title = os.path.splitext(os.path.basename(filepath))[0]

    print(f"{'=' * 60}")
    print(f"Uploading: {filepath}")
    print(f"  Title: {title}")

    md_wo, diagrams = extract_mermaid_blocks(md_content)
    if diagrams:
        print(f"  Mermaid diagrams found: {len(diagrams)}")
    html_content = md_to_html(md_wo)
    print(f"  Size: {len(md_content)} bytes MD -> {len(html_content)} bytes HTML")
    local_images = find_local_images(html_content, os.path.dirname(os.path.abspath(filepath)))
    if local_images:
        print(f"  Local images found: {len(local_images)}")

    tmp_dir = tempfile.mkdtemp(prefix="wiki-mermaid-")
    try:
        # Rendered before anything is sent: a broken diagram or a missing toolchain must fail
        # while the wiki is still untouched, and a dry-run then proves the render works too.
        pngs = []
        for i, source in enumerate(diagrams):
            png = os.path.join(tmp_dir, f"diagram-{i}.png")
            print(f"  Rendering diagram {i + 1}/{len(diagrams)}...")
            render_mermaid(
                source, png, mmdc, chrome,
                args.mermaid_scale, args.mermaid_theme, args.mermaid_bg,
            )
            pngs.append(png)

        if args.dry_run:
            print("  [dry-run] nothing sent")
            return ""

        # Images are attached to a page id, so a new page with images is created first
        # (placeholders / local refs still in the body) and saved again once the images have URLs.
        created = None
        if (pngs or local_images) and page is None:
            page = created = api.create_page(target, title, html_content)
        try:
            for i, png in enumerate(pngs):
                print(f"  Uploading diagram {i + 1}/{len(pngs)}...")
                url = api.upload_image(page["id"], png)
                token = placeholder_token(i)
                image = f'<p><img src="{url}" alt="diagram {i + 1}"></p>'
                # The placeholder sits in its own paragraph -> <p>token</p>; swap the whole paragraph.
                html_content = html_content.replace(f"<p>{token}</p>", image)
                html_content = html_content.replace(token, image)  # safety net
            for i, (ref, path) in enumerate(local_images.items()):
                print(f"  Uploading image {i + 1}/{len(local_images)}: {ref}")
                url = api.upload_image(page["id"], path)
                html_content = html_content.replace(f'src="{ref}"', f'src="{url}"')
                html_content = html_content.replace(f'href="{ref}"', f'href="{url}"')
            if page is not None:
                page = api.update_page(page["id"], title, html_content)
            else:
                page = api.create_page(target, title, html_content)
        # OSError covers URLError and socket timeouts, which _send does not wrap in ApiError.
        except (ApiError, OSError) as e:
            if created is not None:
                raise ApiError(
                    f"{e} — page was already created with placeholders, fix it with "
                    f"--update {api.content_url('page', created)}"
                ) from e
            raise
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    url = api.content_url("page", page)
    print(f"  Done: {url}")
    return url


def resolve_target(api: BookStackApi, args) -> tuple[dict, Optional[dict]]:
    """Returns (parent for new pages, page to overwrite). Exactly one of them is filled."""
    if args.target:
        kind, item = api.resolve_any(args.target)
        if kind == "page":
            if len(args.files) > 1:
                raise ApiError("--target resolves to a page; overwriting takes a single file")
            # Printed before anything is written: this line is what a caller reads back to
            # the user to confirm which article is about to be replaced.
            print(f"Target page (WILL BE OVERWRITTEN): {item['name']!r}")
            print(f"  {api.content_url('page', item)}\n")
            return {}, item
        if kind == "chapter":
            print(f"Target chapter (new page will be created): {item['name']!r}")
            print(f"  {api.content_url('chapter', item)}\n")
            return {"chapter_id": item["id"]}, None
        print(f"Target book (new page will be created): {item['name']!r}")
        print(f"  {base_url(api.env_file)}/books/{item['slug']}\n")
        return {"book_id": item["id"]}, None
    if args.update:
        page = api.find_page(args.update)
        print(f"Target page: {api.content_url('page', page)}\n")
        return {}, page
    if args.new_chapter:
        book = api.find_book(args.book)
        chapter = api.find_or_create_chapter(book, args.new_chapter, dry_run=args.dry_run)
        print()
        return {"chapter_id": chapter["id"] if chapter else None}, None
    if args.chapter:
        chapter = api.find_chapter(args.chapter)
        print(f"Target chapter: {api.content_url('chapter', chapter)}\n")
        return {"chapter_id": chapter["id"]}, None
    book = api.find_book(args.book)
    print(f"Target book: {base_url(api.env_file)}/books/{book['slug']}\n")
    return {"book_id": book["id"]}, None


def main():
    parser = argparse.ArgumentParser(
        description="Upload markdown files to BookStack wiki (renders mermaid to images)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # One target flag, kind detected from the reference (create in a chapter / replace a page):
  python3 upload.py --target https://wiki.example.org/books/handbook/chapter/data-layer article.md
  python3 upload.py --target https://wiki.example.org/books/handbook/page/roadmap article.md

  # Explicit kind:
  python3 upload.py --chapter /books/handbook/chapter/data-layer article.md
  python3 upload.py --book handbook article1.md article2.md docs/*.md
  python3 upload.py --update /books/handbook/page/my-page article.md

Book / chapter / page references accept a full URL, the /books/... path, a slug,
or the numeric API id. --target additionally rejects a bare numeric id, which is
ambiguous without a stated kind.
""",
    )
    parser.add_argument("--token-id", help="BookStack API token id (overrides env and --env-file)")
    parser.add_argument("--token-secret", help="BookStack API token secret")
    parser.add_argument("--env-file", default=DEFAULT_ENV_FILE,
                        help=f"File with BOOKSTACK_URL and BOOKSTACK_TOKEN_ID/SECRET (default: {DEFAULT_ENV_FILE})")
    parser.add_argument("--target", metavar="REF",
                        help="Destination with the kind inferred from the reference: a chapter or "
                             "book URL creates a new page there, a page URL replaces that page")
    parser.add_argument("--chapter", metavar="REF",
                        help="Chapter to upload into: URL, /books/<book>/chapter/<slug>, slug or id")
    parser.add_argument("--book", metavar="REF",
                        help="Book: URL, /books/<slug>, slug or id. Alone — upload into the book "
                             "root; with --new-chapter — where the chapter is created")
    parser.add_argument("--new-chapter", metavar="NAME",
                        help="Create (or reuse by name) a chapter with this name in --book, "
                             "then upload the files into it")
    parser.add_argument("--update", metavar="REF",
                        help="Update an existing page instead of creating a new one. "
                             "Only works with a single file")
    parser.add_argument("--title",
                        help="Override page title (only works with a single file). "
                             "By default, the first H1 from the markdown is used")
    parser.add_argument("--dry-run", action="store_true",
                        help="Resolve the target, convert the files and render diagrams; "
                             "write nothing to the wiki")
    parser.add_argument("--mmdc", help="Path to mermaid-cli (mmdc) binary.")
    parser.add_argument("--chrome", help="Path to Chrome/Chromium for puppeteer.")
    parser.add_argument("--mermaid-scale", type=int, default=3,
                        help="Render scale factor for diagrams (default: 3).")
    parser.add_argument("--mermaid-theme", default="default",
                        help="Mermaid theme: default/neutral/dark/forest (default: default).")
    parser.add_argument("--mermaid-bg", default="white",
                        help="Diagram background (default: white; use 'transparent' for none).")
    parser.add_argument("files", nargs="+", help="Markdown files to upload")
    args = parser.parse_args()

    if not (args.target or args.chapter or args.book or args.update):
        parser.error("specify a target: --target REF, --chapter REF, --book REF or --update REF")
    if args.target and (args.chapter or args.book or args.update or args.new_chapter):
        parser.error("--target cannot be combined with --chapter / --book / --update / --new-chapter")
    if args.update and (args.chapter or args.book or args.new_chapter):
        parser.error("--update cannot be combined with --chapter / --book / --new-chapter")
    if args.new_chapter and not args.book:
        parser.error("--new-chapter requires --book REF")
    if args.new_chapter and args.chapter:
        parser.error("--new-chapter and --chapter are mutually exclusive")
    if args.title and len(args.files) > 1:
        parser.error("--title can only be used with a single file")
    if args.update and len(args.files) > 1:
        parser.error("--update can only be used with a single file")

    token = resolve_token(args)

    # Resolve the mermaid toolchain lazily — only fail if a file actually has diagrams.
    needs_mermaid = any(has_mermaid(fp) for fp in args.files)
    mmdc: list[str] = []
    chrome: Optional[str] = None
    if needs_mermaid:
        mmdc = resolve_mmdc(args.mmdc)
        chrome = resolve_chrome(args.chrome)
        print(f"mermaid-cli: {' '.join(mmdc)}")
        print(f"chrome: {chrome or '(puppeteer default)'}\n")

    api = BookStackApi(token, args.env_file)
    try:
        target, page = resolve_target(api, args)
    except ApiError as e:
        print(f"ERROR: {e}")
        sys.exit(1)

    results = []
    for filepath in args.files:
        if not os.path.exists(filepath):
            print(f"SKIP: {filepath} not found")
            results.append((filepath, "", "NOT FOUND"))
            continue
        try:
            url = process_file(api, filepath, target, page, args, mmdc, chrome)
            results.append((filepath, url, "DRY-RUN" if args.dry_run else "OK"))
        except (ApiError, RuntimeError, OSError) as e:
            print(f"  ERROR: {e}")
            results.append((filepath, "", f"FAILED: {e}"))

    print(f"\n{'=' * 60}")
    print("RESULTS:")
    for name, url, status in results:
        print(f"  [{status}] {name}")
        if url:
            print(f"         {url}")
    if any(status.startswith("FAILED") or status == "NOT FOUND" for _, _, status in results):
        sys.exit(1)


if __name__ == "__main__":
    main()
