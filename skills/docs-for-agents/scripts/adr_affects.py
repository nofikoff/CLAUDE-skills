#!/usr/bin/env python3
"""adr_affects — the ADR header parser, and selection of ADRs by their `Affects` globs.

The `Affects` line and its meaning: ../SKILL.md §ADR contract. This module is the one parser of
the ADR header and of the `Affects` grammar wherever else it appears (a debt entry:
parse_header_affects); docs-doctor.py and speckit-revision import it rather than keeping a second one.

Usage (paths relative to --repo, default the current directory):
  adr_affects.py match   [--repo DIR] [--adr-dir docs/adr] (PATH... | --paths-from FILE | --paths-in FILE | -)
  adr_affects.py lint    [--repo DIR] [--adr-dir docs/adr]
  adr_affects.py suggest [--repo DIR] [--adr-dir docs/adr] [--limit N]

Exit codes: 0 ok · 1 lint findings · 2 usage error or unreadable input · 3 Python older than 3.13.
"""
import argparse
import bisect
import json
import os
import posixpath
import re
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Optional

EXIT_FINDINGS = 1
EXIT_USAGE = 2
# Its own code: callers skip ADR selection on an old interpreter but must not skip a broken call.
EXIT_OLD_PYTHON = 3

ADR_DIR = "docs/adr"
ADR_FILE = re.compile(r"adr-(\d{1,4})")
TEMPLATE_FILE = re.compile(r"adr-(?:\d{1,4}-)?template\.md")
# The header docs-doctor has always read for supersession; kept so its output does not move.
HEAD_LINES = 14

# `Superseded by:` grammar of the reference parser (work-backend AdrFileParser): items
# `ADR-NNN` or `[ADR-NNN](adr-NNN-slug.md)`, each optionally ` (partial)`, joined by ` · `;
# a following ` · **Label:**` ends the value.
SUPERSEDED_BY = re.compile(r"\*\*Superseded by:\*\*\s*(.*)", re.I)
SUCCESSOR = re.compile(r"\s*\[?ADR[-\s]?(\d{1,4})\]?(?:\([^)]*\))?( \(partial\))?", re.I)
SUPERSEDES = re.compile(r"\*\*Supersedes:\*\*\s*(.+)")
LEGACY_STATUS = re.compile(r"\*\*Status:\*\*\s*([^\n·|]*)")
LEGACY_HEIR = re.compile(r"(?:superseded\s+by|заменён|заменен)\s+ADR[-\s]?(\d{1,4})", re.I)
# `superseded`, not `supersed`: "Accepted, supersedes ADR-3" is a live ADR replacing another.
DEAD_STATUS = re.compile(r"superseded|deprecat|отменён|отменен|устарел", re.I)
STATUS_SECTION = re.compile(r"^##+\s*Status\b[^\n]*\n+([^\n#][^\n]*)", re.M)
AFFECTS = re.compile(r"^- \*\*Affects:\*\*(.*)$")
SEPARATOR = " · "
WILDCARD = re.compile(r"[*?\[]")
# A path-like token: no `:` (ends `file.php:42`, splits URLs), no whitespace or quotes.
PATH_TOKEN = re.compile(r"[\w.@*/~-]+")


@dataclass
class AdrRecord:
    id: str
    number: int
    key: str
    file: str
    title: str = ""
    head: str = ""
    affects: list = field(default_factory=list)
    # Optional, not `int | None`: docs-doctor imports this module on interpreters older than 3.10,
    # and `from __future__ import annotations` breaks dataclasses for review_run, which loads the
    # module without registering it in sys.modules.
    affects_line: Optional[int] = None
    has_superseded_by: bool = False
    superseded_by: list = field(default_factory=list)
    legacy_status: str = ""
    legacy_heirs: set = field(default_factory=set)
    fully_superseded: bool = False
    decision: str = ""
    errors: list = field(default_factory=list)


def read(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def successors(value):
    """(number, partial) per item of a `Superseded by:` value."""
    value = re.split(r" · \*\*", value, maxsplit=1)[0]
    out = []
    for item in re.split(r" · (?=\[?ADR[-\s]?\d)", value):
        m = SUCCESSOR.match(item)
        if m:
            out.append((m.group(1), bool(m.group(2))))
    return out


def supersedes_numbers(text):
    """ADR numbers a document revokes in its own header."""
    head = "\n".join(text.split("\n")[:12])
    m = SUPERSEDES.search(head)
    return {n.lstrip("0") or "0" for n in re.findall(r"ADR[-\s]?(\d{1,4})", m.group(1))} if m else set()


def parse_affects(rec, lines):
    """Labels live between the title and the first `## `; a label further down is prose."""
    for lineno, line in enumerate(lines, 1):
        if line.startswith("## "):
            return
        m = AFFECTS.match(line)
        if not m:
            continue
        if rec.affects_line is not None:
            rec.errors.append(error(rec, lineno, "second `Affects` line; one line carries the whole list"))
            continue
        rec.affects_line = lineno
        items = [i.strip() for i in m.group(1).strip().split(SEPARATOR)]
        for item in items:
            if not item:
                rec.errors.append(error(rec, lineno, "empty item between ` · ` separators"))
            elif item.startswith("/"):
                rec.errors.append(error(rec, lineno, f"'{item}' starts with `/`; globs are relative to the repo root"))
            elif ".." in item.split("/"):
                rec.errors.append(error(rec, lineno, f"'{item}' has a `..` segment"))
        rec.affects = [i for i in items if i]


def parse_header_affects(file, lines, first_line=1):
    """(globs, line, errors) of the `Affects` line in a header that is not an ADR's — a debt entry.

    The file name is not read for an ADR number (new_record would fail on it), and `none` — debt
    bound to no path — is an empty list rather than a glob. `none` next to a glob is an error and
    is dropped from the globs: it is neither of the two meanings. `first_line` is the file line of
    `lines[0]` when the caller hands over a slice, as a living-log item does.
    """
    rec = AdrRecord(id="", number=0, key="", file=file)
    parse_affects(rec, lines)
    globs = [g for g in rec.affects if g.lower() != "none"]
    if len(globs) < len(rec.affects) > 1:
        rec.errors.append(error(rec, rec.affects_line, "`none` stands alone: it means no path, so it takes no glob beside it"))
    shift = first_line - 1
    errors = [dict(e, line=e["line"] + shift) for e in rec.errors]
    line = None if rec.affects_line is None else rec.affects_line + shift
    return globs, line, errors


def error(rec, line, message):
    return {"file": rec.file, "line": line, "message": message}


def parse_decision(text):
    m = re.search(r"^##\s+Decision\b[^\n]*\n(.*?)(?=^#|\Z)", text, re.M | re.S)
    if not m:
        return ""
    para = m.group(1).strip().split("\n\n", 1)[0]
    return " ".join(l.strip() for l in para.splitlines() if l.strip())


def new_record(rel):
    m = ADR_FILE.match(os.path.basename(rel))
    return AdrRecord(id=f"ADR-{m.group(1)}", number=int(m.group(1)), key=m.group(1).lstrip("0") or "0", file=rel)


def parse_adr(path, rel):
    text = read(path)
    lines = text.split("\n")
    rec = new_record(rel)
    title = next((l for l in lines if l.startswith("# ")), "")
    rec.title = title[2:].strip()
    rec.head = "\n".join(lines[:HEAD_LINES])
    canon = SUPERSEDED_BY.search(rec.head)
    rec.has_superseded_by = canon is not None
    rec.superseded_by = successors(canon.group(1)) if canon else []
    legacy = LEGACY_STATUS.search(rec.head)
    rec.legacy_status = (legacy.group(1) if legacy else "").strip()
    heir = LEGACY_HEIR.search(rec.legacy_status)
    rec.legacy_heirs = {heir.group(1).lstrip("0") or "0"} if heir else set()
    section = STATUS_SECTION.search(text)
    if any(not partial for _, partial in rec.superseded_by):
        rec.fully_superseded = True
    elif not canon:
        rec.fully_superseded = bool(DEAD_STATUS.search(rec.legacy_status)
                                    or (section and DEAD_STATUS.search(section.group(1))))
    parse_affects(rec, lines)
    rec.decision = parse_decision(text)
    return rec


def load_corpus(repo=".", adr_dir=ADR_DIR):
    """Every `adr-NNN*.md` of the ADR directory but the template, sorted by file name.

    An unreadable entry (a directory, a dangling symlink) becomes a record carrying the error: it
    drops out of selection and shows in the errors, and the rest of the corpus is still read.
    """
    root = os.path.join(str(repo), adr_dir)
    if not os.path.isdir(root):
        return []
    out = []
    for f in sorted(os.listdir(root)):
        if not f.endswith(".md") or not ADR_FILE.match(f) or TEMPLATE_FILE.fullmatch(f):
            continue
        rel = os.path.join(adr_dir, f)
        try:
            out.append(parse_adr(os.path.join(root, f), rel))
        except OSError as e:
            rec = new_record(rel)
            rec.errors.append(error(rec, 1, f"cannot read: {e.strerror or e}"))
            out.append(rec)
    return out


# ---------------------------------------------------------------- matching

class OldPython(Exception):
    pass


def require_full_match():
    # PurePath.full_match arrived in 3.13; fnmatch lets `*` cross `/` and cannot express `**`.
    if sys.version_info < (3, 13):
        raise OldPython(f"Python 3.13+ required for glob matching, found {sys.version_info[0]}.{sys.version_info[1]}")


def literal_prefix(glob):
    """Segments before the first one carrying a wildcard — the glob's fixed directory part."""
    out = []
    for seg in glob.split("/"):
        if WILDCARD.search(seg):
            break
        out.append(seg)
    return "/".join(out)


def glob_matches(glob, path):
    if path.endswith("/"):
        # A directory names files not listed yet: it matches when it and the glob's fixed part nest.
        d, p = path.rstrip("/"), literal_prefix(glob)
        return not p or p == d or p.startswith(d + "/") or d.startswith(p + "/")
    return PurePosixPath(path).full_match(glob)


def live(rec):
    return not rec.fully_superseded and not rec.errors


class PathIndex:
    """Sorted paths; a glob is tested only against the files under its fixed prefix.

    A real corpus asks ~1500 globs against ~5000 tracked files — full_match on every pair took
    close to a minute on work-backend.
    """

    def __init__(self, paths):
        self.paths = sorted(paths)

    def under(self, prefix):
        if not prefix:
            return self.paths
        out = []
        for p in self.paths[bisect.bisect_left(self.paths, prefix):]:
            if not p.startswith(prefix):
                break
            if p == prefix or p.startswith(prefix + "/"):
                out.append(p)
        return out

    def matching(self, glob):
        return [p for p in self.under(literal_prefix(glob)) if glob_matches(glob, p)]


def match(corpus, paths, adr_dir=ADR_DIR):
    require_full_match()
    files = PathIndex({p for p in paths if not p.endswith("/")})
    # A directory nests with a glob in either direction, which a prefix lookup cannot express.
    dirs = sorted({p for p in paths if p.endswith("/")})
    matched = []
    for rec in corpus:
        if not live(rec) or not rec.affects:
            continue
        globs, hit = set(), set()
        for g in rec.affects:
            got = set(files.matching(g)) | {d for d in dirs if glob_matches(g, d)}
            if got:
                globs.add(g)
                hit |= got
        if hit:
            spec = max(len(literal_prefix(g)) for g in globs)
            matched.append(((-spec, -len(hit), -rec.number), {
                "id": rec.id, "file": rec.file, "title": rec.title, "globs": sorted(globs),
                "paths": sorted(hit), "rank": 0, "decision": rec.decision,
            }))
    matched.sort(key=lambda kv: kv[0])
    out = [m for _, m in matched]
    for i, m in enumerate(out, 1):
        m["rank"] = i
    return {
        "adr_dir": adr_dir,
        "matched": out,
        "unmarked": sum(1 for r in corpus if live(r) and not r.affects),
        "superseded_skipped": sum(1 for r in corpus if r.fully_superseded),
        "errors": sorted((e for r in corpus for e in r.errors), key=lambda e: (e["file"], e["line"])),
    }


def dead_by_diff(corpus, paths, tracked):
    """Globs that covered a path the diff removed and now cover no file of `tracked`.

    `tracked` is the file set after the diff (`tracked_files` for the scope's side). A path absent
    from it is a deletion or a rename's old side; a glob dead before the diff matches no such path,
    so it stays lint's business, not this branch's.
    """
    require_full_match()
    gone = sorted({p for p in paths if p not in tracked and not p.endswith("/")})
    index = PathIndex(tracked)
    out = []
    for rec in corpus:
        if not live(rec):
            continue
        for g in sorted(set(rec.affects)):
            was = [p for p in gone if glob_matches(g, p)]
            if was and not index.matching(g):
                out.append({"id": rec.id, "file": rec.file, "line": rec.affects_line, "glob": g, "was": was})
    return out


def git_listing(repo, *args, check=True):
    """A NUL-separated git listing: `-z` keeps non-ASCII names as they are instead of C-quoting them."""
    proc = subprocess.run(["git", *args], cwd=str(repo), capture_output=True)
    if proc.returncode != 0:
        if not check:
            return []
        raise OSError(f"git {args[0]} failed in {repo}: {proc.stderr.decode(errors='replace').strip()}")
    return [n for n in proc.stdout.decode("utf-8", errors="surrogateescape").split("\0") if n]


def git_names(repo, *args):
    return set(git_listing(repo, *args))


GIT_ESCAPES = {b"a": 7, b"b": 8, b"t": 9, b"n": 10, b"v": 11, b"f": 12, b"r": 13, b'"': 34, b"\\": 92}


def unquote_git_path(line):
    """git C-quotes a name holding `"`, `\\` or a control byte even under `core.quotePath=false`."""
    if len(line) < 2 or line[0] != '"' or line[-1] != '"':
        return line

    def one(m):
        return bytes([int(m.group(1), 8) if m.group(1) else GIT_ESCAPES.get(m.group(2), m.group(2)[0])])

    raw = re.sub(rb"\\(?:([0-7]{3})|(.))", one, line[1:-1].encode("utf-8", "surrogateescape"), flags=re.S)
    return raw.decode("utf-8", "surrogateescape")


def path_list(text):
    """One path per line as `git diff --name-only` prints it; a name keeps its own edge spaces."""
    return [unquote_git_path(l.rstrip("\r")) for l in text.split("\n") if l.strip()]


def tracked_files(repo, state="worktree"):
    """The files that exist in one state of the repo: `worktree`, `index`, or `commit` at HEAD.

    The working tree is the index plus untracked-not-ignored files, minus the ones deleted without
    `git rm` — the index alone still lists a file removed by a plain `rm`.
    """
    if state == "commit":
        return git_names(repo, "ls-tree", "-r", "-z", "--name-only", "HEAD")
    if state == "index":
        return git_names(repo, "ls-files", "-z", "--cached")
    return (git_names(repo, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
            - git_names(repo, "ls-files", "-z", "--deleted"))


def lint(repo=".", adr_dir=ADR_DIR):
    """`file:line: message` per broken `Affects` line and per glob covering no tracked file."""
    require_full_match()
    corpus = load_corpus(repo, adr_dir)
    if not corpus:
        return []
    index = PathIndex(tracked_files(repo))
    found = [(e["file"], e["line"], e["message"]) for r in corpus for e in r.errors]
    for rec in corpus:
        if live(rec):
            found += [(rec.file, rec.affects_line, f"dead glob '{g}' matches no tracked file")
                      for g in rec.affects if not index.matching(g)]
    return [f"{f}:{line}: {msg}" for f, line, msg in sorted(found)]


# ---------------------------------------------------------------- suggest (backfill)

SOURCES = ("commit", "adr-text", "related-spec")  # strongest first
BACKTICKED = re.compile(r"`([^`\n]+)`")
RELATED = re.compile(r"^- \*\*Related:\*\*(.*)$", re.M)
MD_TARGET = re.compile(r"\]\(([^)\s]+\.md)\)|([A-Za-z0-9_./-]+\.md)")
# Trees whose files describe decisions rather than carry them.
DOC_TREES = ("docs/", "specs/")


def git_out(repo, *args):
    proc = subprocess.run(["git", *args], cwd=str(repo), capture_output=True, text=True)
    return proc.stdout if proc.returncode == 0 else ""


def candidate_glob(path):
    d = posixpath.dirname(path)
    return f"{d}/**" if d else path


def backticked_paths(text):
    return [p for m in BACKTICKED.finditer(text) for p in extract_paths(m.group(1))]


def related_specs(repo, rec, text):
    m = RELATED.search("\n".join(text.split("\n")[:HEAD_LINES]))
    if not m:
        return []
    out = []
    adr_dir = posixpath.dirname(rec.file)
    for t in MD_TARGET.finditer(m.group(1)):
        target = t.group(1) or t.group(2)
        for rel in (os.path.normpath(os.path.join(adr_dir, target)), target):
            if os.path.isfile(os.path.join(str(repo), rel)):
                out.append(rel)
                break
    return out


def adding_commit_files(repo, rec):
    shas = git_out(repo, "log", "--diff-filter=A", "--format=%H", "--", rec.file).split()
    if not shas:
        return []
    files = git_listing(repo, "show", "--name-only", "-z", "--format=", shas[-1], check=False)
    return [f for f in files if not f.startswith(DOC_TREES)]


def suggest(repo=".", adr_dir=ADR_DIR, limit=None):
    """Backfill candidates per unmarked live ADR; the author picks, the agent writes (SKILL.md mode `affects`)."""
    require_full_match()
    corpus = [r for r in load_corpus(repo, adr_dir) if live(r) and not r.affects]
    if not corpus:
        return []
    tracked = PathIndex(tracked_files(repo))
    churn = Counter(git_listing(repo, "log", "--since=90.days", "--name-only", "-z", "--format=", check=False))
    out = []
    for rec in corpus:
        text = read(os.path.join(str(repo), rec.file))
        found, named = {}, set()
        for source, paths in (
            ("commit", adding_commit_files(repo, rec)),
            ("adr-text", backticked_paths(text)),
            ("related-spec", [p for s in related_specs(repo, rec, text)
                              for p in backticked_paths(read(os.path.join(str(repo), s)))]),
        ):
            for p in paths:
                if p.startswith(DOC_TREES):
                    continue
                found.setdefault(candidate_glob(p.rstrip("/")), source)
                named.add(p)
        # A glob that covers nothing today would be a dead line the moment it is written.
        candidates = sorted(
            (c for c in ({"glob": g, "source": s, "matches_now": len(tracked.matching(g))}
                         for g, s in found.items()) if c["matches_now"]),
            key=lambda c: (SOURCES.index(c["source"]), c["glob"]))
        # Churn of the named files, not of the widened globs: one `app/**` would rank every ADR alike.
        score = sum(churn[p] for p in named)
        out.append(((-score, -rec.number), {"id": rec.id, "file": rec.file, "title": rec.title,
                                            "decision": rec.decision, "churn_90d": score,
                                            "candidates": candidates}))
    out.sort(key=lambda kv: kv[0])
    result = [s for _, s in out]
    return result[:limit] if limit else result


def extract_paths(text):
    """Every repo-relative path-like token of a document, existing or not, sorted and unique."""
    out = set()
    for m in PATH_TOKEN.finditer(text):
        tok = m.group(0).rstrip(".")
        if "/" not in tok or tok.startswith(("/", "~")) or "//" in tok:
            continue
        rel = tok[2:] if tok.startswith("./") else tok
        if rel:
            out.add(rel)
    return sorted(out)


# ---------------------------------------------------------------- CLI

def collect_paths(a):
    paths = []
    for p in a.paths:
        paths += path_list(sys.stdin.read()) if p == "-" else [p]
    for f in a.paths_from or []:
        paths += path_list(read(f))
    for f in a.paths_in or []:
        paths += extract_paths(read(f))
    return paths


def emit(data):
    print(json.dumps(data, ensure_ascii=False, indent=1))


def cmd_match(a):
    emit(match(load_corpus(a.repo, a.adr_dir), collect_paths(a), a.adr_dir))
    return 0


def cmd_suggest(a):
    emit(suggest(a.repo, a.adr_dir, a.limit))
    return 0


def cmd_lint(a):
    found = lint(a.repo, a.adr_dir)
    for line in found:
        print(line)
    return EXIT_FINDINGS if found else 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="adr_affects.py")
    sub = p.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("match")
    m.add_argument("paths", nargs="*")
    m.add_argument("--paths-from", action="append")
    m.add_argument("--paths-in", action="append")
    sg = sub.add_parser("suggest")
    sg.add_argument("--limit", type=int)
    lt = sub.add_parser("lint")
    for s in (m, sg, lt):
        s.add_argument("--repo", default=".")
        s.add_argument("--adr-dir", default=ADR_DIR)
    try:
        # Positional paths may follow options (`--paths-from F -`); argparse leaves those as extras.
        a, extra = p.parse_known_args(argv)
        stray = [x for x in extra if x.startswith("-") and x != "-"]
        if stray or (extra and a.cmd != "match"):
            p.error(f"unrecognized arguments: {' '.join(stray or extra)}")
    except SystemExit as e:
        return EXIT_USAGE if e.code else 0
    if a.cmd == "match":
        a.paths += extra
    try:
        return {"match": cmd_match, "suggest": cmd_suggest, "lint": cmd_lint}[a.cmd](a)
    except OldPython as e:
        print(str(e), file=sys.stderr)
        return EXIT_OLD_PYTHON
    except OSError as e:
        print(f"cannot read: {e}", file=sys.stderr)
        return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
