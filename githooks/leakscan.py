#!/usr/bin/env python3
"""Leak scanner behind the git hooks of ~/.claude: denylist entries and real key values stay out of commits.

Contract: githooks/README.md. A matched value is never printed: a match
prints its class and alias, and every path is printed with its denylist matches replaced by the alias.
Python 3.9 and stdlib only (ADR-012): the IDE's git client runs hooks with /usr/bin/python3.
"""
import argparse
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path
from typing import Iterator, List, NamedTuple, Optional, Sequence, Set, Tuple

CLASSES = ("personal", "employer", "infra", "third-party")
MODES = ("staged", "message", "body", "tree", "history", "prepush")
MIN_SECRET = 12
BINARY_PROBE = 8000  # git's own heuristic: a NUL byte in the first 8000 bytes
PATHSPEC_CHUNK = 50000  # bytes of path names per `git diff`: far below ARG_MAX, which also holds the environment
SCISSORS = "# ------------------------ >8 ------------------------"
SYMLINK = "120000"
GITLINK = "160000"
HUNK = re.compile(r"^@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
EXPORT = re.compile(r"^export\s+")
IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
# JSON key files also hold URLs, project ids and account names; only fields named like a credential count.
SECRET_FIELD = re.compile(r"(?i)secret|token|passw|private_key|api_?key|client_id|key_id")
# A URL under such a key is a public address that code quotes; under any other key it may carry the secret.
ADDRESS_NAME = re.compile(r"(?i)(?<![a-z])(?:url|uri|host|endpoint|addr)")
# Classes whose alias comes from the scanned data (a key or file name, a ref name), not from the denylist.
DATA_ALIAS = ("secret", "root")
ZERO_SHA = re.compile(r"^0+$")
# `https://user:token@host/…` and `user@host:path`: a remote typed with credentials reaches pre-push as typed.
URL_USERINFO = re.compile(r"^([A-Za-z][A-Za-z0-9+.-]*://)?[^/\s]*@")
OBJECT_NAME = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
C_ESCAPES = {"a": 7, "b": 8, "t": 9, "n": 10, "v": 11, "f": 12, "r": 13, '"': 34, "\\": 92}


class ScanError(Exception):
    """Exit 2: the scan cannot be trusted — not a repository, an unreadable file."""


class Refusal(ScanError):
    """Exit 2 before any file is read: no summary line is printed, so nothing reads as a clean pass."""


class Entry(NamedTuple):
    regex: "re.Pattern"
    alias: str
    cls: str


class Report:
    def __init__(self, entries: Optional[List[Entry]]):
        self.entries = entries or []
        self.secrets: List[Tuple[str, str]] = []
        self.out: List[str] = []
        self.errors: List[str] = []
        self.places: Set[str] = set()
        self.matches = 0
        self._printed: Set[str] = set()
        self._masked = {}

    def mask(self, text: str) -> str:
        if text in self._masked:
            return self._masked[text]
        # Matches are taken on the original text and merged: replacing entry by entry would let a short entry
        # break the match of a longer one that contains it, and the tail of the longer one would be printed.
        spans = sorted(((m.start(), m.end(), entry.alias) for entry in self.entries
                        for m in entry.regex.finditer(text) if m.end() > m.start()),
                       key=lambda span: (span[0], -span[1]))
        merged: List[list] = []
        for start, end, alias in spans:
            if merged and start < merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], end)
            else:
                merged.append([start, end, alias])
        parts: List[str] = []
        cursor = 0
        for start, end, alias in merged:
            parts.append(text[cursor:start])
            parts.append(f"<{alias}>")
            cursor = end
        parts.append(text[cursor:])
        shown = "".join(parts)
        self._masked[text] = shown
        return shown

    def hit(self, place: str, where: str, cls: str, alias: str) -> None:
        # A denylist alias is the author's own safe word; a name taken from the data can carry the entry itself.
        shown = self.mask(alias) if cls in DATA_ALIAS else alias
        line = f"{where}: {cls} → {shown}"
        if line in self._printed:
            return
        self._printed.add(line)
        self.out.append(line)
        self.matches += 1
        self.places.add(place)

    def note(self, line: str) -> None:
        self.out.append(line)

    def text(self, place: str, where: str, line: str, secrets: bool) -> None:
        for entry in self.entries:
            if entry.regex.search(line):
                self.hit(place, where, entry.cls, entry.alias)
        if secrets:
            for value, alias in self.secrets:
                if value in line:
                    self.hit(place, where, "secret", alias)

    def path(self, path: str) -> None:
        for entry in self.entries:
            if entry.regex.search(path):
                self.hit(path, f"{self.mask(path)}: path", entry.cls, entry.alias)

    def private(self, path: str, why: str) -> None:
        self.hit(path, f"{self.mask(path)}: path", "private", why)


# --- denylist and secrets -------------------------------------------------------------------------------


def load_denylist(path: Path) -> Tuple[List[Entry], List[str]]:
    """A broken line is an error, never a silent skip: the other entries still scan (githooks/README.md §Denylist)."""
    try:
        lines = path.read_text(encoding="utf-8").split("\n")
    except (OSError, UnicodeDecodeError):
        raise ScanError(f"cannot read the denylist {path}")
    entries: List[Entry] = []
    errors: List[str] = []
    for number, line in enumerate(lines, 1):
        line = line.rstrip("\r")
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        fields = line.split("\t")
        if len(fields) != 3:
            errors.append(f"denylist line {number}: expected regex, alias and class separated by tabs")
            continue
        pattern, alias, cls = fields[0], fields[1].strip(), fields[2].strip()
        if cls not in CLASSES:
            errors.append(f"denylist line {number}: class is not one of {', '.join(CLASSES)}")
            continue
        try:
            regex = re.compile(pattern)
        except re.error:
            errors.append(f"denylist line {number}: regex does not compile")
            continue
        if regex.search(""):
            errors.append(f"denylist line {number}: regex matches the empty string")
            continue
        entries.append(Entry(regex, alias, cls))
    return entries, errors


def candidates(value: str, name: str) -> Iterator[str]:
    """The checkable parts of a key's value; `name` is the key (or the file) it sits under."""
    public_url = ADDRESS_NAME.search(name) is not None
    for part in value.split("\n"):
        part = part.strip()
        if len(part) < MIN_SECRET or part.startswith("-----"):  # PEM armour is public text that code quotes
            continue
        if "://" in part and public_url:  # an identifying host is the denylist's job
            continue
        yield part


def json_secrets(node, name: str, trail: str, field: Optional[str]) -> Iterator[Tuple[str, str]]:
    """`field` is the key a credential-named value sits under, None elsewhere."""
    if isinstance(node, dict):
        for key, value in node.items():
            path = f"{trail}.{key}" if trail else str(key)
            yield from json_secrets(value, name, path, str(key) if SECRET_FIELD.search(str(key)) else None)
    elif isinstance(node, list):
        for value in node:
            yield from json_secrets(value, name, trail, field)
    elif isinstance(node, str) and field is not None:
        for part in candidates(node, field):
            yield part, f"{name}:{trail}"


def read_secrets(path: Path) -> List[Tuple[str, str]]:
    """(value, alias) pairs; the alias is the key name for KEY=VALUE and JSON, the file name for a raw token."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        raise ScanError(f"cannot read secrets file {path}")
    try:
        data = json.loads(text)
    except ValueError:
        data = None
    if isinstance(data, (dict, list)):
        return list(json_secrets(data, path.name, "", None))
    body = [line.strip() for line in text.split("\n")]
    found: List[Tuple[str, str]] = []
    # Line by line: a stray line (a note, a continuation) is a raw token and leaves the other keys alone.
    for line in (line for line in body if line and not line.startswith("#")):
        if "=" in line:  # any line with `=` is a pair, as lib/claude_env.py reads it, whatever the key's spelling
            key, value = line.split("=", 1)
            key = EXPORT.sub("", key.strip())
            found.extend((part, key) for part in candidates(value.strip().strip("\"'"), key))
            if IDENTIFIER.fullmatch(key):
                continue
        # Not an assignment by its key: a base64 token ends in `=` too, and stays a raw token as before.
        found.extend((part, path.name) for part in candidates(line, path.name))
    return found


def default_secret_files(top: Path) -> List[Path]:
    """`.env` plus every owner-only dotfile at the toplevel: key files are chmod 600 by convention here."""
    files = []
    env = top / ".env"
    if env.is_file():
        files.append(env)
    for path in sorted(top.iterdir()):
        if path == env or not path.name.startswith(".") or os.path.islink(path) or not path.is_file():
            continue
        if stat.S_IMODE(path.stat().st_mode) & 0o077 == 0:
            files.append(path)
    return files


def load_secrets(explicit: Optional[List[str]], top: Optional[Path]) -> List[Tuple[str, str]]:
    if explicit:
        files = [Path(p) for p in explicit]
    elif os.environ.get("LEAKSCAN_SECRETS"):
        files = [Path(p) for p in os.environ["LEAKSCAN_SECRETS"].split(":") if p]
    elif top is not None:
        files = default_secret_files(top)
    else:
        files = []
    pairs: List[Tuple[str, str]] = []
    seen: Set[str] = set()
    for path in files:
        for value, alias in read_secrets(path):
            if value not in seen:
                seen.add(value)
                pairs.append((value, alias))
    return pairs


# --- git ------------------------------------------------------------------------------------------------


def git(args: Sequence[str], cwd: Path, stdin: Optional[bytes] = None) -> bytes:
    proc = subprocess.run(["git", *args], cwd=str(cwd), input=stdin,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if proc.returncode != 0:
        name = next((a for a in args if not a.startswith("-") and "=" not in a), "")
        raise ScanError(f"git {name} failed with exit {proc.returncode}")
    return proc.stdout


def git_ok(args: Sequence[str], cwd: Path) -> Optional[str]:
    try:
        proc = subprocess.run(["git", *args], cwd=str(cwd), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except OSError:
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.decode("utf-8", "replace").strip()


def toplevel(cwd: Path) -> Optional[Path]:
    top = git_ok(["rev-parse", "--show-toplevel"], cwd)
    return Path(top) if top else None


def private_home(cwd: Path) -> Tuple[Optional[Path], bool]:
    """(the work tree that holds the untracked private/ and key files, whether `cwd` is in a linked worktree).

    A linked worktree checks out tracked files only, so its own toplevel has neither: they stay at the main work
    tree, the parent of the common git directory. None: that tree cannot be found (a bare or a
    `--separate-git-dir` main), and the caller refuses instead of scanning without them.
    """
    top = toplevel(cwd)
    if top is None:
        return None, False
    # Joined with `cwd` here: git prints them relative at a toplevel, and `--path-format=absolute` needs git 2.31.
    printed = (git_ok(["rev-parse", "--git-dir", "--git-common-dir"], cwd) or "").splitlines()
    if len(printed) != 2:
        raise Refusal("cannot tell whether this is a linked worktree: git rev-parse did not answer")
    git_dir, common = (os.path.realpath(os.path.join(str(cwd), line)) for line in printed)
    if git_dir == common:
        return top, False
    if os.path.basename(common) == ".git":
        return Path(common).parent, True
    return None, True


def in_private(path: str) -> bool:
    return path == "private" or path.startswith("private/")


def link_escape(path: str, target: str) -> Optional[str]:
    """Why a symlink at repo-relative `path` must not be published, or None when it stays inside."""
    if os.path.isabs(target):
        return "symlink outside the repository"
    resolved = os.path.normpath(os.path.join(os.path.dirname(path), target))
    if resolved == ".." or resolved.startswith("../"):
        return "symlink outside the repository"
    if in_private(resolved):
        return "symlink into private/"
    return None


def c_unquote(data: bytes) -> str:
    body = data[1:-1] if len(data) > 1 and data.endswith(b'"') else data[1:]
    out = bytearray()
    i = 0
    while i < len(body):
        byte = body[i]
        if byte == 0x5C and i + 1 < len(body):
            octal = body[i + 1:i + 4]
            if len(octal) == 3 and all(0x30 <= b <= 0x37 for b in octal):
                out.append(int(octal, 8))
                i += 4
                continue
            out.append(C_ESCAPES.get(chr(body[i + 1]), body[i + 1]))
            i += 2
            continue
        out.append(byte)
        i += 1
    return out.decode("utf-8", "replace")


def header_path(data: bytes) -> Optional[str]:
    if data.startswith(b'"'):
        text = c_unquote(data)
    else:
        # git ends the name with a TAB when it contains a space, for patch(1)
        text = (data[:-1] if data.endswith(b"\t") else data).decode("utf-8", "replace")
    if text == "/dev/null":
        return None
    return text[2:] if text.startswith("b/") else text


def raw_records(data: bytes) -> Iterator[Tuple[str, str, str, str, str]]:
    """(status, new mode, new sha, new path, old path) from `git diff --raw -z`.

    The old path differs from the new one only for a rename or a copy.
    """
    fields = data.split(b"\0")
    i = 0
    while i < len(fields):
        meta = fields[i].decode("utf-8", "replace")
        if not meta.startswith(":"):
            i += 1
            continue
        _old_mode, new_mode, _old_sha, new_sha, status = meta[1:].split(" ")[:5]
        count = 2 if status[0] in "RC" else 1
        yield status[0], new_mode, new_sha, os.fsdecode(fields[i + count]), os.fsdecode(fields[i + 1])
        i += 1 + count


def redact_url(remote: str) -> str:
    """`remote` without the userinfo of a URL: the credentials a push was typed with are never printed."""
    return URL_USERINFO.sub(lambda m: m.group(1) or "", remote)


def added_lines(patch: bytes) -> Iterator[Tuple[str, int, str]]:
    """(path, new line number, text) of every `+` line; hunk counts tell content from headers."""
    path: Optional[str] = None
    number = old_left = new_left = 0
    for raw in patch.split(b"\n"):
        if old_left > 0 or new_left > 0:
            if raw.startswith(b"+"):
                if path is not None:
                    yield path, number, raw[1:].decode("utf-8", "replace").rstrip("\r")
                number += 1
                new_left -= 1
                continue
            if raw.startswith(b"-"):
                old_left -= 1
                continue
            if raw.startswith(b"\\"):
                continue
            old_left = new_left = 0
        if raw.startswith(b"diff --git "):
            path = None
        elif raw.startswith(b"+++ "):
            path = header_path(raw[4:])
        else:
            hunk = HUNK.match(raw.decode("utf-8", "replace"))
            if hunk:
                old_left = int(hunk.group(1)) if hunk.group(1) is not None else 1
                number = int(hunk.group(2))
                new_left = int(hunk.group(3)) if hunk.group(3) is not None else 1


# --- modes ----------------------------------------------------------------------------------------------


def has_nul(top: Path, sha: str) -> bool:
    """A NUL byte in the first BINARY_PROBE bytes of the blob. Only that head is read: a large blob is never loaded."""
    with subprocess.Popen(["git", "cat-file", "blob", sha], cwd=str(top), stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as proc:
        head = proc.stdout.read(BINARY_PROBE)
        if len(head) == BINARY_PROBE:
            proc.terminate()
        elif proc.wait() != 0:
            raise ScanError(f"git cat-file failed with exit {proc.returncode}")
    return b"\0" in head


def chunk_paths(groups: Sequence[Sequence[str]], limit: int = PATHSPEC_CHUNK) -> List[List[str]]:
    """The paths in argument lists of up to `limit` bytes, the paths of one group never apart: a rename needs both."""
    chunks: List[List[str]] = []
    size = 0
    for group in groups:
        weight = sum(len(os.fsencode(path)) for path in group)
        if not chunks or size + weight > limit:
            chunks.append([])
            size = 0
        chunks[-1].extend(group)
        size += weight
    return chunks


def scan_staged(report: Report, top: Path) -> None:
    records = [r for r in raw_records(git(["diff", "--cached", "--raw", "-z", "-M", "--no-abbrev"], top))
               if r[0] != "D"]
    probed: dict = {}
    readable: List[List[str]] = []  # per entry that is not binary, the paths one diff has to see together
    for status, mode, sha, path, source in records:
        if status in ("A", "R", "C"):
            report.path(path)
        if in_private(path):
            report.private(path, "private/")
        elif mode == SYMLINK:
            why = link_escape(path, os.fsdecode(git(["cat-file", "blob", sha], top)))
            if why:
                report.private(path, why)
        # git calls a file binary by its attributes too (`-diff`, `binary`), so the NUL byte decides here, as in `tree`.
        binary = False
        if mode not in (SYMLINK, GITLINK) and not ZERO_SHA.match(sha):
            if sha not in probed:
                probed[sha] = has_nul(top, sha)
            binary = probed[sha]
        if binary:
            report.note(f"{report.mask(path)}: binary")
        else:
            readable.append([path] if source == path else [source, path])
    # --text: the attributes of a text file must not hide its lines from the patch; the pathspec keeps a binary
    # file out of it (a patch holds the whole content), and is literal so that `*` in a name matches nothing else.
    for paths in chunk_paths(readable):
        patch = git(["--literal-pathspecs", "-c", "core.quotePath=false", "diff", "--cached", "--text", "-U0",
                     "--no-color", "--no-ext-diff", "--no-textconv", "-M", "--src-prefix=a/", "--dst-prefix=b/",
                     "--", *paths], top)
        for path, number, line in added_lines(patch):
            report.text(path, f"{report.mask(path)}:{number}", line, secrets=True)


def verbose_tail(lines: Sequence[str], start: int) -> bool:
    """True when the scissors line at `start` opens the `commit -v` diff: git's own `#` lines, then `diff --git`.

    A scissors line written into the message by hand (`commit -m` keeps it) hides nothing below it.
    """
    index = start + 1
    while index < len(lines) and lines[index].startswith("#"):
        index += 1
    return index < len(lines) and lines[index].startswith("diff --git ")


def read_message(path: Path) -> List[str]:
    """The lines of the file with their CR kept (no newline translation): git's scissors rule depends on it."""
    return path.read_bytes().decode("utf-8", "replace").split("\n")


def message_head(lines: Sequence[str]) -> Sequence[str]:
    """The lines git keeps of a message: all of them but the `commit -v` tail below its scissors line.

    git cuts at a scissors line that ends in LF, so after an editor that writes CRLF it cuts nothing and commits
    the diff, removed lines included, as message text. The tail is read the way git reads it, never wider.
    """
    for index, line in enumerate(lines):
        if line == SCISSORS and verbose_tail(lines, index):
            return lines[:index]
    return lines


def scan_message(report: Report, path: Path) -> None:
    try:
        lines = read_message(path)
    except OSError:
        raise ScanError(f"cannot read {report.mask(str(path))}")
    shown = report.mask(str(path))
    # '#'-led lines are checked: `commit -m` and `-F` keep them, and git strips them only after this hook.
    for number, line in enumerate(message_head(lines), 1):
        report.text(str(path), f"{shown}:{number}", line.rstrip("\r"), secrets=True)


def print_body(path: Path) -> int:
    """The message as `message` reads it, for gitleaks: the one place that decides where the `commit -v` tail starts."""
    try:
        lines = read_message(path)
    except OSError:
        print("leakscan: cannot read the message file", file=sys.stderr)
        return 2
    head = message_head(lines)
    sys.stdout.flush()
    sys.stdout.buffer.write(("\n".join(head) + ("\n" if len(head) < len(lines) else "")).encode("utf-8"))
    return 0


def require_repository(directory: Path) -> None:
    if git_ok(["rev-parse", "--git-dir"], directory) is None:
        raise ScanError(f"not a git repository: {directory}")


def scan_tree(report: Report, directory: Path) -> None:
    require_repository(directory)
    seen: Set[str] = set()
    for record in git(["ls-files", "-s", "-z"], directory).split(b"\0"):
        if not record:
            continue
        meta, _, raw_path = record.partition(b"\t")
        path = os.fsdecode(raw_path)
        if path in seen:  # an unmerged path is listed once per stage
            continue
        seen.add(path)
        mode = meta.split(b" ")[0].decode()
        shown = report.mask(path)
        report.path(path)
        if in_private(path):
            report.private(path, "private/")
            continue
        if mode == GITLINK:
            continue
        full = directory / path
        # os.path.islink, not Path.is_symlink: Python 3.9 raises on EACCES there, a traceback with the path unmasked.
        if mode == SYMLINK or os.path.islink(full):
            try:
                target = os.readlink(str(full)) if os.path.islink(full) else full.read_text(encoding="utf-8")
            except FileNotFoundError:
                continue
            except OSError:
                report.errors.append(f"cannot read {shown}")
                continue
            report.text(path, f"{shown}:1", target, secrets=True)
            why = link_escape(path, target)
            if why:
                report.private(path, why)
            continue
        try:
            data = full.read_bytes()
        except FileNotFoundError:  # deleted in the working tree, still in the index
            continue
        except OSError:
            report.errors.append(f"cannot read {shown}")
            continue
        if b"\0" in data[:BINARY_PROBE]:
            report.note(f"{shown}: binary")
            continue
        for number, line in enumerate(data.decode("utf-8", "replace").split("\n"), 1):
            report.text(path, f"{shown}:{number}", line.rstrip("\r"), secrets=True)


def scan_history(report: Report, directory: Path) -> None:
    require_repository(directory)
    log = git(["log", "--all", "-z", "--format=%H%x1f%an%x1f%ae%x1f%cn%x1f%ce%x1f%B"], directory)
    identities: Set[Tuple[str, str]] = set()
    for record in log.split(b"\0"):
        fields = record.decode("utf-8", "replace").split("\x1f", 5)
        if len(fields) < 6:
            continue
        sha, author, author_mail, committer, committer_mail, body = fields
        sha = sha.strip()
        short = sha[:7]
        identities.add((author, author_mail))
        identities.add((committer, committer_mail))
        report.text(sha, f"commit {short}: author", f"{author} <{author_mail}>", secrets=True)
        report.text(sha, f"commit {short}: committer", f"{committer} <{committer_mail}>", secrets=True)
        for number, line in enumerate(body.split("\n"), 1):
            report.text(sha, f"commit {short}: message:{number}", line, secrets=True)
    report.note(f"leakscan: identities {len(identities)}")


def parse_update(line: str, number: int) -> Tuple[str, str, str, str]:
    """`<local ref> <local sha> <remote ref> <remote sha>`; only the local ref can hold spaces.

    git passes the source of a push as typed (`main@{1 week ago}`), so the line is split from the right.
    A line that still does not parse stops the push: a check that cannot read its input must not pass it.
    """
    parts = line.rsplit(" ", 3)
    if len(parts) != 4 or not OBJECT_NAME.match(parts[1]) or not OBJECT_NAME.match(parts[3]):
        raise ScanError(f"pre-push input line {number} cannot be parsed")
    return parts[0], parts[1], parts[2], parts[3]


def stored_commits(url: str, top: Path) -> List[str]:
    """Commits and tags this clone holds that the remote at `url` advertises: what a push there has published.

    The remote is asked, not the remote-tracking refs of this clone: after `set-url` or a fetch without --prune
    those still name the history `origin` led to before, and a root reachable only from them has not reached this remote.
    """
    try:
        listing = git(["ls-remote", "--", url], top).decode("utf-8", "replace")
    except ScanError:
        raise ScanError("cannot list the refs of the remote")
    names = sorted({line.split("\t", 1)[0] for line in listing.splitlines()
                    if OBJECT_NAME.match(line.split("\t", 1)[0])})
    if not names:
        return []
    checked = git(["cat-file", "--batch-check"], top, stdin="".join(f"{name}\n" for name in names).encode())
    return [fields[0] for fields in (line.split() for line in checked.decode("utf-8", "replace").splitlines())
            if len(fields) == 3 and fields[1] in ("commit", "tag")]


def scan_prepush(report: Report, remote: str, url: str, top: Path, updates: str) -> None:
    """Refuse a push that carries a commit without parent the remote does not store: the public history has one
    root (ADR-064). `url` is where git pushes (the hook's second argument), `remote` what was typed."""
    if remote == "archive":
        return
    named = os.environ.get("LEAKSCAN_ALLOW_ROOT", "").strip()
    allowed = git_ok(["rev-parse", "--verify", "--quiet", f"{named}^{{commit}}"], top) if named else None
    if named and allowed is None:  # else the root is refused with no word about the variable
        raise Refusal("LEAKSCAN_ALLOW_ROOT does not name a commit")
    stored: Optional[List[str]] = None
    for number, line in enumerate(updates.splitlines(), 1):
        if not line.strip():
            continue
        local_ref, local_sha, _remote_ref, remote_sha = parse_update(line, number)
        if ZERO_SHA.match(local_sha):
            continue
        if stored is None:
            stored = stored_commits(url, top)
        known = list(stored)
        if not ZERO_SHA.match(remote_sha) and git_ok(["cat-file", "-e", f"{remote_sha}^{{commit}}"], top) is not None:
            known.append(remote_sha)
        walk = "".join([f"{local_sha}\n"] + [f"^{sha}\n" for sha in known])
        for root in git(["rev-list", "--max-parents=0", "--stdin"], top, stdin=walk.encode()).decode().split():
            if root != allowed:
                report.hit(local_ref, f"commit {root[:7]}", "root", local_ref)
    if report.matches:
        report.note("leakscan: a commit without parent would carry another history to "
                    + report.mask(redact_url(remote)))


# --- entry point ----------------------------------------------------------------------------------------


def parse(argv: Optional[Sequence[str]]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="leakscan.py", description=__doc__.split("\n")[0])
    parser.add_argument("mode", choices=MODES)
    parser.add_argument("target", nargs="?", help="message file, directory, or remote name")
    parser.add_argument("url", nargs="?", help="prepush: the URL git pushes to (default: the remote name)")
    parser.add_argument("--denylist", help="default: $LEAKSCAN_DENYLIST, else <main work tree>/private/denylist.tsv")
    parser.add_argument("--secrets", nargs="+", action="extend",
                        help="default: $LEAKSCAN_SECRETS (':'-separated), else <main work tree>/.env and key files")
    args = parser.parse_args(argv)
    if args.mode != "staged" and not args.target:
        parser.error(f"{args.mode} needs a target")
    if args.url and args.mode != "prepush":
        parser.error(f"{args.mode} takes one target")
    return args


def denylist_path(explicit: Optional[str], home: Optional[Path]) -> Optional[Path]:
    if explicit:
        return Path(explicit)
    if os.environ.get("LEAKSCAN_DENYLIST"):
        return Path(os.environ["LEAKSCAN_DENYLIST"])
    return home / "private" / "denylist.tsv" if home else None


def require_sources(args: argparse.Namespace, home: Optional[Path], linked: bool, found: bool) -> None:
    """Refuse where a scan would run without the list or the key values it is meant to have (README §Limits).

    A plain work tree without a list is the public clone: `staged` and `message` check key values only.
    `tree` and `history` are the checks before publication, and a linked worktree is where the list is not at the
    caller's toplevel: a pass without the list reads as a clean one in both.
    """
    if args.mode == "prepush":  # reads neither the list nor key values: it only masks the names it prints
        return
    listed = bool(args.denylist or os.environ.get("LEAKSCAN_DENYLIST"))
    keyed = bool(args.secrets or os.environ.get("LEAKSCAN_SECRETS"))
    sources = "--denylist or $LEAKSCAN_DENYLIST"
    if linked and home is None and not (listed and keyed):
        raise Refusal("linked worktree whose main work tree is not found: pass --denylist and --secrets, "
                      "or set LEAKSCAN_DENYLIST and LEAKSCAN_SECRETS")
    if linked and not listed and not found:
        raise Refusal(f"linked worktree: private/denylist.tsv is missing at its main work tree: restore it, "
                      f"or give {sources}")
    if args.mode in ("tree", "history") and not found:
        raise Refusal(f"{args.mode} needs the denylist and none was found: pass {sources}")


def run(args: argparse.Namespace, report: Report, top: Optional[Path], home: Optional[Path]) -> None:
    if args.mode != "prepush":
        # tree and history take the values of the caller's main work tree, like the denylist: gitleaks misses shapes.
        report.secrets = load_secrets(args.secrets, home)
    if args.mode == "message":
        scan_message(report, Path(args.target))
        return
    if args.mode in ("tree", "history"):
        directory = Path(args.target)
        (scan_tree if args.mode == "tree" else scan_history)(report, directory)
        return
    if top is None:
        raise ScanError("not a git repository: .")
    if args.mode == "staged":
        scan_staged(report, top)
    else:
        scan_prepush(report, args.target, args.url or args.target, top, sys.stdin.read())


def main(argv: Optional[Sequence[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except AttributeError:
            pass
    args = parse(argv)
    if args.mode == "body":
        return print_body(Path(args.target))
    report = Report(None)
    try:
        cwd = Path.cwd()
        top = toplevel(cwd)
        home, linked = private_home(cwd)
        listing = denylist_path(args.denylist, home)
        found = listing is not None and listing.exists()
        require_sources(args, home, linked, found)
        if found:
            entries, errors = load_denylist(listing)
            report = Report(entries)
            report.errors.extend(errors)
        else:
            print("leakscan: no denylist, skipped", file=sys.stderr)
        run(args, report, top, home)
    except Refusal as error:
        print(f"leakscan: {error}", file=sys.stderr)
        return 2
    except ScanError as error:
        report.errors.append(str(error))
    except Exception as error:  # the text of an unforeseen exception can carry a path or a value: its type only
        report.errors.append(f"internal error: {type(error).__name__}")
    for line in report.out:
        print(line)
    if args.mode in ("tree", "history") or report.out:
        print(f"leakscan: {report.matches} matches in {len(report.places)} places")
    if report.matches and args.mode in ("staged", "message"):
        print("leakscan: write the alias instead; a false match is fixed in the denylist, never bypassed",
              file=sys.stderr)
    for error in report.errors:
        print(f"leakscan: {report.mask(error)}", file=sys.stderr)
    if report.errors:
        return 2
    return 1 if report.matches else 0


if __name__ == "__main__":
    sys.exit(main())
