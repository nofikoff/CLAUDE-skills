#!/usr/bin/env python3
"""site_crawl — the `site-crawl` source of /seo: the internal-link graph of the project's own site, and in the same
pass the facts of its pages — the first og:image and that image's answer and size (ADR-061, pages_file.py).

Snapshot layout and stop rules: ../references/contract.md §Layout, §Source contract, §Sources.

Usage: site_crawl.py --base-url URL [--base-url URL ...] [--host-map PROD=LOCAL ...] [--root DIR]
                     [--today YYYY-MM-DD] [--limit N] [--pause SECONDS] [--timeout SECONDS]
Exit codes: 0 snapshot written · 2 usage error · 3 stopped, nothing written.
"""
import argparse
import csv
import datetime
import gzip
import http.client
import socket
import struct
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

import map_file
import pages_file
from seo_status import find_root, iso_date

MAX_PAGES = 500
# Enough for the EXIF and thumbnail a JPEG may carry before its frame header. The stream is cut rather than asked
# for with Range, which a server may ignore; the rest of the file is never read.
IMAGE_HEAD_BYTES = 256 * 1024
IMAGE_FACTS = ("og_image_status", "og_image_type", "og_image_width", "og_image_height", "og_image_location")
PAUSE_SECONDS = 1.0
TIMEOUT_SECONDS = 15.0
MAX_BODY_BYTES = 5 * 1024 * 1024
MAX_SITEMAPS = 50
USER_AGENT = "seo-skill-site-crawl"
SNAPSHOT_DIR = "docs/_local/seo/site"
COLUMNS = ("source", "fetched_at", "geo", "lang", "from_url", "http_status", "to_url", "anchor")
HTML_TYPES = ("text/html", "application/xhtml+xml")
SITEMAP_NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"

ASK = {
    "429": "повторить позже или увеличить паузу (--pause)",
    "5xx": "проверить сайт и повторить",
    "network": "проверить адрес сайта и доступность",
    "auth": "открыть доступ или дать адрес без авторизации",
}


class Stop(Exception):
    def __init__(self, url: str, what: str, ask: str):
        super().__init__(f"{url} — {what}")
        self.url, self.what, self.ask = url, what, ask


class Page:
    def __init__(self, status: int, url: str, content_type: str = "", text: str = "", location: str = ""):
        self.status, self.url, self.content_type, self.text = status, url, content_type, text
        self.location = location


host_key = map_file.host_key


def _origin(url: str) -> Tuple[str, str]:
    parts = urllib.parse.urlsplit(url)
    return parts.scheme.lower(), parts.netloc.lower()


def _swap_origin(url: str, origin: Tuple[str, str]) -> str:
    return urllib.parse.urlunsplit(origin + urllib.parse.urlsplit(url)[2:])


def _wire(url: str) -> str:
    """The address as it goes on the wire: http.client sends ASCII only, while addresses here keep a decoded path."""
    parts = urllib.parse.urlsplit(url)
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, urllib.parse.quote(parts.path, safe="/%:@!$&'()*+,;=~"),
                                    urllib.parse.quote(parts.query, safe="=&%/:@!$'()*+,;~"), parts.fragment))


class HostMap:
    """Production host → local origin: requests go to the local build, every address the crawl sees stays production."""

    def __init__(self, pairs: Optional[List[Tuple[str, str]]] = None):
        self.local: Dict[str, Tuple[str, str]] = {}
        self.prod: Dict[Tuple[str, str], Tuple[str, str]] = {}
        for prod, local in pairs or []:
            self.local[host_key(_origin(prod)[1])] = _origin(local)
            self.prod[_origin(local)] = _origin(prod)

    def to_local(self, url: str) -> str:
        origin = self.local.get(host_key(urllib.parse.urlsplit(url).netloc))
        return _swap_origin(url, origin) if origin else url

    def to_prod(self, url: str) -> str:
        origin = self.prod.get(_origin(url))
        return _swap_origin(url, origin) if origin else url


class Site:
    """One host of the site."""

    def __init__(self, base_url: str):
        parts = urllib.parse.urlsplit(base_url)
        self.scheme = parts.scheme.lower()
        self.netloc = parts.netloc.lower()
        self.key = host_key(self.netloc)
        self.home = self.url("/")

    def url(self, path: str) -> str:
        return f"{self.scheme}://{self.netloc}{path or '/'}"

    def own(self, href: str, base: str) -> Optional[str]:
        """The normalized address of a link to this host — base origin, decoded path, no query, no fragment — or None.
        Decoded, because one page reaches the crawl both raw and percent-encoded (a Cyrillic sitemap and its links)."""
        parts = urllib.parse.urlsplit(urllib.parse.urljoin(base, href.strip()))
        if parts.scheme.lower() not in ("http", "https") or host_key(parts.netloc) != self.key:
            return None
        return self.url(urllib.parse.unquote(parts.path))


class Sites:
    """The hosts of one site: a link to any of them is internal; addresses are production even when `hosts` maps them."""

    def __init__(self, sites: List[Site], hosts: HostMap):
        self.by_key: Dict[str, Site] = {}
        for site in sites:
            self.by_key.setdefault(site.key, site)
        self.hosts = hosts

    def __iter__(self):
        return iter(self.by_key.values())

    def site_of(self, url: str) -> Optional[Site]:
        return self.by_key.get(host_key(urllib.parse.urlsplit(url).netloc))

    def own(self, href: str, base: str) -> Optional[str]:
        url = self.hosts.to_prod(urllib.parse.urljoin(base, href.strip()))
        site = self.site_of(url)
        return site.own(url, url) if site else None


def same_address(site: Site, url: str, newurl: str) -> bool:
    """A redirect that only changes scheme or `www.`: normalized to the base origin it points at itself."""
    target = site.own(newurl, url)
    return target is not None and target == site.own(url, url)


class _Redirects(urllib.request.HTTPRedirectHandler):
    """Judges a redirect on production addresses and follows it to the local build."""

    def __init__(self, sites: Sites):
        super().__init__()
        self.sites = sites

    def follow(self, url: str, newurl: str) -> bool:
        raise NotImplementedError

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        url, newurl = self.sites.hosts.to_prod(req.full_url), self.sites.hosts.to_prod(newurl)
        if not self.follow(url, newurl):
            return None
        return super().redirect_request(req, fp, code, msg, headers, _wire(self.sites.hosts.to_local(newurl)))


class _Refuse(_Redirects):
    """Robots and sitemaps belong to their host: a hop to another host surfaces as the 3xx itself, unrequested."""

    def follow(self, url, newurl):
        return host_key(urllib.parse.urlsplit(newurl).netloc) == host_key(urllib.parse.urlsplit(url).netloc)


class _PageRedirects(_Redirects):
    """Pages are graph nodes: an internal redirect surfaces as the 3xx itself and becomes a snapshot row."""

    def follow(self, url, newurl):
        site = self.sites.site_of(url)
        return site is not None and same_address(site, url, newurl)


class _ImageRedirects(_Redirects):
    """A preview image may move within the site; a hop to another host is recorded, never requested."""

    def follow(self, url, newurl):
        return self.sites.site_of(newurl) is not None


class Fetcher:
    def __init__(self, sites: Sites, pause: float, timeout: float):
        self.hosts = sites.hosts
        self.opener = urllib.request.build_opener(_Refuse(sites))
        self.page_opener = urllib.request.build_opener(_PageRedirects(sites))
        self.image_opener = urllib.request.build_opener(_ImageRedirects(sites))
        self.pause, self.timeout = pause, timeout
        self.requests = 0
        self.images = 0

    def _wait(self) -> None:
        if self.requests:
            time.sleep(self.pause)
        self.requests += 1

    def image(self, url: str) -> Dict[str, str]:
        """The facts of one preview image on a site host. Only 429 stops the crawl: a broken image is what the
        link-preview rules exist to find, so a 4xx, a 5xx and no answer are recorded as its status."""
        self._wait()
        self.images += 1
        local = self.hosts.to_local(url)
        req = urllib.request.Request(_wire(local), headers={"User-Agent": USER_AGENT})
        facts = dict.fromkeys(IMAGE_FACTS, "")
        try:
            with self.image_opener.open(req, timeout=self.timeout) as resp:
                head = resp.read(IMAGE_HEAD_BYTES)
                facts.update(og_image_status=str(resp.status), og_image_type=resp.headers.get_content_type())
                size = image_size(head)
                if size:
                    facts.update(og_image_width=str(size[0]), og_image_height=str(size[1]))
        except urllib.error.HTTPError as e:
            if e.code == 429:
                raise Stop(url if local == url else f"{url} ({local})", "429 Too Many Requests", ASK["429"])
            facts["og_image_status"] = str(e.code)
            location = e.headers.get("Location", "") if e.headers else ""
            if 300 <= e.code < 400 and location:
                facts["og_image_location"] = self.hosts.to_prod(urllib.parse.urljoin(local, location))
        except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError,
                http.client.HTTPException, OSError):
            facts["og_image_status"] = "error"
        return facts

    def get(self, url: str, page: bool = False) -> Page:
        """`page`: a crawl node — its internal redirects are reported, not followed; robots and sitemaps follow them."""
        self._wait()
        local = self.hosts.to_local(url)
        shown = url if local == url else f"{url} ({local})"
        req = urllib.request.Request(_wire(local), headers={"User-Agent": USER_AGENT})
        opener = self.page_opener if page else self.opener
        try:
            with opener.open(req, timeout=self.timeout) as resp:
                body = resp.read(MAX_BODY_BYTES)
                ctype = resp.headers.get_content_type()
                if body[:2] == b"\x1f\x8b":
                    body = gzip.decompress(body)
                text = body.decode(resp.headers.get_content_charset() or "utf-8", errors="replace")
                return Page(resp.status, self.hosts.to_prod(resp.geturl()), ctype, text)
        except urllib.error.HTTPError as e:
            if e.code == 429:
                raise Stop(shown, "429 Too Many Requests", ASK["429"])
            if e.code >= 500:
                raise Stop(shown, f"{e.code} {e.reason}", ASK["5xx"])
            location = e.headers.get("Location", "") if e.headers else ""
            target = self.hosts.to_prod(urllib.parse.urljoin(local, location)) if location else ""
            return Page(e.code, url, location=target)
        except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError,
                http.client.HTTPException, OSError) as e:
            reason = getattr(e, "reason", None) or e
            raise Stop(shown, f"нет ответа: {reason}", ASK["network"])


def image_size(data: bytes) -> Optional[Tuple[int, int]]:
    """(width, height) from the head of a PNG, GIF, WebP or JPEG file; None for any other format or a cut-off head."""
    if data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR" and len(data) >= 24:
        size = struct.unpack(">II", data[16:24])
    elif data[:6] in (b"GIF87a", b"GIF89a") and len(data) >= 10:
        size = struct.unpack("<HH", data[6:10])
    elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        size = _webp_size(data)
    elif data[:2] == b"\xff\xd8":
        size = _jpeg_size(data)
    else:
        size = None
    return size if size and size[0] > 0 and size[1] > 0 else None


def _webp_size(data: bytes) -> Optional[Tuple[int, int]]:
    kind = data[12:16]
    if kind == b"VP8 " and len(data) >= 30 and data[23:26] == b"\x9d\x01\x2a":
        w, h = struct.unpack("<HH", data[26:30])
        return w & 0x3FFF, h & 0x3FFF
    if kind == b"VP8L" and len(data) >= 25 and data[20] == 0x2F:
        bits = struct.unpack("<I", data[21:25])[0]
        return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    if kind == b"VP8X" and len(data) >= 30:
        return int.from_bytes(data[24:27], "little") + 1, int.from_bytes(data[27:30], "little") + 1
    return None


def _jpeg_size(data: bytes) -> Optional[Tuple[int, int]]:
    # Segments up to the first frame header (SOF0–SOF15 but DHT C4, JPG C8, DAC CC); its height precedes its width.
    i = 2
    while i + 4 <= len(data):
        if data[i] != 0xFF:
            return None
        marker = data[i + 1]
        if marker == 0xFF:
            i += 1
            continue
        if marker == 0x01 or 0xD0 <= marker <= 0xD8:
            i += 2
            continue
        if marker in (0xD9, 0xDA):
            return None
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            if i + 9 > len(data):
                return None
            h, w = struct.unpack(">HH", data[i + 5:i + 9])
            return w, h
        i += 2 + struct.unpack(">H", data[i + 2:i + 4])[0]
    return None


class _Links(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lang = ""
        self.og_image: Optional[str] = None
        self.links: List[Tuple[str, str]] = []
        self._href: Optional[str] = None
        self._text: List[str] = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "html" and a.get("lang"):
            self.lang = a["lang"].strip()
        elif tag == "meta" and self.og_image is None:
            # Preview clients take the first declaration and read `name` as well as `property`.
            key = (a.get("property") or a.get("name") or "").strip().lower()
            content = (a.get("content") or "").strip()
            if key == "og:image" and content:
                self.og_image = content
        elif tag == "a" and a.get("href") is not None:
            self._href, self._text = a["href"], []
        elif tag == "img" and self._href is not None and a.get("alt"):
            self._text.append(a["alt"])

    def handle_data(self, data):
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._href is not None:
            self.links.append((self._href, " ".join(" ".join(self._text).split())))
            self._href = None


def _robots(site: Site, fetch: Fetcher) -> urllib.robotparser.RobotFileParser:
    # Own request instead of RobotFileParser.read(): read() turns 401/403 into "disallow all" and a 5xx into
    # "deny everything" silently, where the contract wants a stop with a message.
    url = site.url("/robots.txt")
    page = fetch.get(url)
    if page.status in (401, 403):
        raise Stop(url, str(page.status), ASK["auth"])
    rp = urllib.robotparser.RobotFileParser(url)
    rp.parse(page.text.splitlines() if page.status == 200 else [])
    return rp


def _sitemap_urls(site: Site, sites: Sites, fetch: Fetcher, rp: urllib.robotparser.RobotFileParser) -> List[str]:
    pending = list(rp.site_maps() or [site.url("/sitemap.xml")])
    seen: Set[str] = set()
    found: List[str] = []
    while pending and len(seen) < MAX_SITEMAPS:
        url = sites.hosts.to_prod(pending.pop(0))
        if url in seen or site.own(url, site.home) is None:
            continue
        seen.add(url)
        page = fetch.get(url)
        if page.status in (401, 403):
            raise Stop(url, str(page.status), ASK["auth"])
        if page.status != 200:
            continue
        try:
            tree = ET.fromstring(page.text.encode("utf-8"))
        except ET.ParseError:
            continue
        locs = [(e.text or "").strip() for e in tree.iter(f"{SITEMAP_NS}loc")]
        if tree.tag == f"{SITEMAP_NS}sitemapindex":
            pending += locs
        else:
            found += [u for u in (sites.own(l, site.home) for l in locs) if u]
    return found


def preview_address(content: Optional[str], page_url: str, sites: Sites) -> str:
    """The og:image as an absolute production address, or "" when the page declares none a client could fetch."""
    if not content:
        return ""
    url = sites.hosts.to_prod(urllib.parse.urljoin(page_url, content))
    return url if urllib.parse.urlsplit(url).scheme.lower() in ("http", "https") else ""


def crawl(sites: Sites, fetch: Fetcher, limit: int) -> Tuple[List[Dict[str, str]], List[Dict[str, str]], int, int]:
    """(snapshot rows, page facts, pages fetched, addresses left in the queue at the limit); the first row is the first
    host's home. A preview image on a site host is fetched once per pass, whatever number of pages names it."""
    robots: Dict[str, urllib.robotparser.RobotFileParser] = {}
    queue: List[str] = []
    for site in sites:
        robots[site.key] = _robots(site, fetch)
        queue += [site.home] + _sitemap_urls(site, sites, fetch, robots[site.key])
    homes = {site.home for site in sites}

    def allowed(u: str) -> bool:
        return robots[host_key(urllib.parse.urlsplit(u).netloc)].can_fetch(USER_AGENT, u)

    queued: Set[str] = set()
    order: List[str] = []
    for u in queue:
        if u not in queued:
            queued.add(u)
            order.append(u)
    rows: List[Dict[str, str]] = []
    pages: List[Dict[str, str]] = []
    images: Dict[str, Dict[str, str]] = {}
    done: Set[str] = set()
    fetched = 0
    i = 0
    while i < len(order) and fetched < limit:
        url = order[i]
        i += 1
        if url in done or not allowed(url):
            continue
        page = fetch.get(url, page=True)
        fetched += 1
        if url in homes and page.status in (401, 403):
            raise Stop(url, str(page.status), ASK["auth"])
        final = sites.own(page.url, url) or url
        done.update({url, final})
        stamp = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
        base = {"source": "site-crawl", "fetched_at": stamp, "geo": "", "from_url": final,
                "http_status": str(page.status)}
        target = sites.own(page.location, url) if 300 <= page.status < 400 and page.location else None
        if target:
            rows.append(dict(base, lang="", to_url=target, anchor=""))
            if target not in queued:
                queued.add(target)
                order.append(target)
            continue
        if page.status != 200 or page.content_type not in HTML_TYPES:
            rows.append(dict(base, lang="", to_url="", anchor=""))
            continue
        parser = _Links()
        parser.feed(page.text)
        image = preview_address(parser.og_image, final, sites)
        facts = dict.fromkeys(IMAGE_FACTS, "")
        if image and sites.site_of(image) is not None:
            if image not in images:
                images[image] = fetch.image(image)
            facts = images[image]
        pages.append(dict(source=base["source"], fetched_at=stamp, geo="", lang=parser.lang, url=final,
                          http_status=base["http_status"], og_image=image, **facts))
        links = [(sites.own(href, final), anchor) for href, anchor in parser.links]
        links = [(to, anchor) for to, anchor in links if to]
        for to, anchor in links:
            rows.append(dict(base, lang=parser.lang, to_url=to, anchor=anchor))
            if to not in queued:
                queued.add(to)
                order.append(to)
        if not links:
            rows.append(dict(base, lang=parser.lang, to_url="", anchor=""))
    left = sum(1 for u in order[i:] if u not in done and allowed(u))
    return rows, pages, fetched, left


def write(root: Path, today: datetime.date, rows: List[Dict[str, str]], pages: List[Dict[str, str]]) -> Tuple[str, str]:
    """Both files of the pass or neither: the audit reads page facts only beside a links snapshot of the same date."""
    pages_rel = pages_file.write(root, today, pages)
    rel = f"{SNAPSHOT_DIR}/{today.isoformat()}-links.csv"
    path = root / rel
    try:
        with path.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=COLUMNS)
            w.writeheader()
            w.writerows(rows)
    except BaseException:
        (root / pages_rel).unlink()
        raise
    return rel, pages_rel


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Internal-link graph of the project's own site.")
    ap.add_argument("--base-url", action="append", required=True, help="site address: http(s)://host[:port]")
    ap.add_argument("--root", type=Path, help="project root; default: git toplevel of the cwd, else the cwd")
    ap.add_argument("--today", type=iso_date, help="date in the snapshot name; default: local today")
    ap.add_argument("--limit", type=int, default=MAX_PAGES)
    ap.add_argument("--pause", type=float, default=PAUSE_SECONDS)
    ap.add_argument("--timeout", type=float, default=TIMEOUT_SECONDS)
    ap.add_argument("--host-map", action="append", default=[], metavar="PROD=LOCAL",
                    help="fetch a --base-url host from a local address, keep production addresses in the snapshot")
    args = ap.parse_args(argv)
    for url in args.base_url:
        if not map_file.BASE_URL.fullmatch(url):
            ap.error(f"не адрес сайта: {url}")
    if args.root is not None and not args.root.is_dir():
        ap.error(f"--root не каталог: {args.root}")
    sites = Sites([Site(url) for url in args.base_url], HostMap())
    pairs: List[Tuple[str, str]] = []
    for value in args.host_map:
        prod, _, local = value.partition("=")
        if not (map_file.BASE_URL.fullmatch(prod) and map_file.BASE_URL.fullmatch(local)):
            ap.error(f"--host-map не пара адресов PROD=LOCAL: {value}")
        if sites.site_of(prod) is None:
            ap.error(f"--host-map: хоста {prod} нет среди --base-url")
        pairs.append((prod, local))
    for side, what in ((0, "production-хост"), (1, "локальный адрес")):
        keys = [host_key(_origin(p[0])[1]) if side == 0 else _origin(p[1]) for p in pairs]
        if len(set(keys)) != len(keys):
            ap.error(f"--host-map: {what} повторяется")
    sites.hosts = HostMap(pairs)
    root, _, _ = find_root(args.root.resolve() if args.root else None)
    fetch = Fetcher(sites, args.pause, args.timeout)
    try:
        rows, pages, fetched, left = crawl(sites, fetch, args.limit)
    except Stop as e:
        print(f"остановка: {e.url} — {e.what}\nнужно от автора: {e.ask}", file=sys.stderr)
        return 3
    rel, pages_rel = write(root, args.today or datetime.date.today(), rows, pages)
    print(f"снимок: {rel}\nфакты страниц: {pages_rel}\nстраниц: {fetched}\nне обойдено: {left}\n"
          f"картинок превью: {fetch.images}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
