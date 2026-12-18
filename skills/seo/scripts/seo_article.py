#!/usr/bin/env python3
"""seo_article — the CLI of the /seo article mode: the step a page is at, and the checks of its brief and draft.

Rules: ../references/contract.md §Brief file and §Draft file, ../references/article-form.md; the output formats are pinned by
../tests/test_seo_article.py. Touches no network and writes no file: a text to check is read from the project or
from stdin, and every working copy of the repository is searched for the files of a page. An image address that starts
with a dot (`../../assets/x.png`) is looked up from the --against directory, where the draft moves by copy.

Usage: seo_article.py next <page> [--lang LANG] [--root DIR] [--today YYYY-MM-DD]
       seo_article.py check-brief <page> [FILE | -] [--lang LANG] [--root DIR] [--today YYYY-MM-DD]
       seo_article.py check-draft <page> [FILE | -] [--against DIR] [--static DIR] [--redirect-prefix PATH ...] [--lang LANG] [--root DIR] [--today YYYY-MM-DD]
       seo_article.py scan [FILE | -] [--root DIR]
Exit codes: next — 0 step printed · 1 the page is held by several working copies · 2 missing input or usage;
check-brief, check-draft — 0 clean · 1 findings · 2 missing input or usage (check-draft: no brief yet is one);
scan — 0 clean · 1 findings · 2 missing input or usage (an empty text is one: a broken pipe must not read as clean).
An unexpected failure is code 2 too, with one masked line on stderr instead of a traceback.
"""
import argparse
import datetime
import os
import sys
from pathlib import Path
from typing import List, Optional, Tuple

import brief_file
import core_file
import draft_file
import map_file
import md_tables
from seo_status import BRIEF_MAX_AGE_DAYS, find_root, iso_date, path_label, run_masked, worktrees

DRAFT = "черновик"
STDIN = "stdin"
COMPARED = (".md", ".mdx")


class Stop(Exception):
    """A missing input or a usage error: the message goes to stderr and the exit code is 2."""


def _page(m: map_file.MapFile, page: str, lang: Optional[str]) -> md_tables.Row:
    rows = [r for r in m.valid_rows("Pages") if r.cells["page"] == page]
    if not rows:
        raise Stop(f"страницы {page} нет в карте {map_file.REL}")
    if lang:
        rows = [r for r in rows if r.cells["lang"] == lang]
        if not rows:
            raise Stop(f"у страницы {page} нет языка {lang}")
    if len(rows) > 1:
        raise Stop(f"у страницы {page} несколько языков ({', '.join(sorted(r.cells['lang'] for r in rows))}): укажи --lang")
    kind = rows[0].cells["kind"]
    if kind not in map_file.KB_KINDS:
        raise Stop(f"страница {page} — {kind}: режим принимает {', '.join(map_file.KB_KINDS)}")
    return rows[0]


def _load(args) -> Tuple[Path, datetime.date, map_file.MapFile, md_tables.Row]:
    root = args.project
    path = root / map_file.REL
    if not path.is_file():
        raise Stop(f"нет {map_file.REL} — сначала режим `map`")
    m = map_file.parse(_read(path, map_file.REL))
    return root, args.today or datetime.date.today(), m, _page(m, args.page, args.lang)


def _read(path: Path, label: str) -> str:
    try:
        return path.read_bytes().decode("utf-8-sig")
    except (OSError, UnicodeDecodeError) as e:
        raise Stop(f"нечитаем {label}: {'не UTF-8' if isinstance(e, UnicodeDecodeError) else e.strerror or e}")


def _finding(label: str, line: int, field: Optional[str], reason: str) -> str:
    return f"{label}:{line}" + (f" {field}" if field else "") + f" — {reason}"


def _in_copy(root: Path, found: brief_file.Found) -> Tuple[str, str]:
    """(path of the file inside its working copy, that copy: empty for the current one, else its path relative to the project when inside it)."""
    copy = "" if found.root.resolve() == root.resolve() else path_label(root, found.root)
    return found.path.relative_to(found.root).as_posix(), copy


def next_step(args) -> int:
    root, today, _, row = _load(args)
    v = row.cells
    slug = brief_file.draft_slug(v["url"])
    located = brief_file.locate(root, worktrees(root))
    held = {f"{brief_file.REL_DIR}/{v['cluster']}.md": "brief", f"{brief_file.DRAFT_DIR}/{slug}.md": "draft"}
    found = [(rel, held[rel], reason) for rel, reason in located.findings if rel in held]
    if found:
        print("\n".join(_finding(rel, 0, kind, reason) for rel, kind, reason in found))
        return 1
    briefs, drafts = located.briefs.get(v["cluster"], []), located.drafts.get(slug, []) if slug else []
    brief = brief_file.parse(_read(briefs[0].path, path_label(root, briefs[0].path))) if briefs else None
    carrying = located.status_row(row)
    s = brief_file.step(carrying, brief, bool(drafts), today, BRIEF_MAX_AGE_DAYS)
    status = carrying.cells["status"]
    draft = "нет"
    if drafts:
        path, copy = _in_copy(root, drafts[0])
        draft = path + (f" (рабочая копия: {copy})" if copy else "")
    out = [f"{v['page']} · {v['lang']} · {v['url']} — шаг {s.name}"]
    if brief is None:
        out.append(f"  brief: нет · черновик: {draft} · карта: {status}")
    else:
        path, copy = _in_copy(root, briefs[0])
        age = f"{brief.date.isoformat()} ({(today - brief.date).days} дн.)" if brief.date else "без даты"
        out.append(f"  brief: {path}, {age}" + (f" · рабочая копия: {copy}" if copy else ""))
        answered, required = brief_file.interview_progress(brief)
        out.append(f"  интервью: {answered} из {required} обязательных блоков отвечено · утверждений confirmed: "
                   f"{brief_file.summary(brief)[3]} · черновик: {draft} · карта: {status}")
    if s.stale:
        out.append(f"  brief устарел (порог {BRIEF_MAX_AGE_DAYS}): обновить Queries и Serp")
    if s.violation:
        out.append(f"  нарушение: {s.violation}")
    print("\n".join(out))
    return 0


def check_brief(args) -> int:
    root, today, m, row = _load(args)
    core = core_file.read(root)
    if core.state != "rows":
        raise Stop(f"нет {core_file.REL} — сначала режим `core`")
    cluster = row.cells["cluster"]
    if args.file == "-":
        text, label, name = sys.stdin.read(), DRAFT, None
    elif args.file:
        path = root / args.file
        if not path.is_file():
            raise Stop(f"нет {args.file}")
        text, label, name = _read(path, args.file), path_label(root, path), path.name
    else:
        located = brief_file.locate(root, worktrees(root))
        copies = located.briefs.get(cluster, [])
        if not copies:
            raise Stop(f"нет {brief_file.REL_DIR}/{cluster}.md — сначала шаг brief")
        if len(copies) > 1:
            print("\n".join(_finding(rel, 0, "brief", reason) for rel, reason in located.findings
                            if rel == f"{brief_file.REL_DIR}/{cluster}.md"))
            return 1
        path = copies[0].path
        text, label, name = _read(path, path_label(root, path)), path_label(root, path), path.name
    brief = brief_file.parse(text)
    brief_file.check(brief, row, m, core, root, today, brief_file.read_deny(root), name)
    questions, links, claims, confirmed = brief_file.summary(brief)
    print(f"вопросов: {questions}, связей: {links}, утверждений: {claims} (confirmed: {confirmed})")
    for line, field, reason in sorted(brief.findings, key=lambda f: (f[0], f[1] or "", f[2])):
        print(_finding(label, line, field, reason))
    return 1 if brief.findings else 0


def _compared_files(directory: Path) -> List[Path]:
    """The .md and .mdx files under a content directory, collections nested by language included, in a stable order."""
    found = []
    for folder, names, files in os.walk(directory):
        names.sort()
        found += [Path(folder) / f for f in sorted(files) if Path(f).suffix in COMPARED]
    return found


def _others(root: Path, located: brief_file.Located, name: str, against: Optional[str]) -> Tuple[List[draft_file.Other], List[draft_file.Finding]]:
    """The pages a draft is compared with: the drafts of the project and, when asked, the content directory.

    A page that cannot be read is a finding of the comparison, not a stop: one stray file must not hide the rest.
    """
    # techdebt: docs/techdebt/2026-11-09-seo-article-mode.md
    stem = name.rsplit(".", 1)[0]
    others: List[draft_file.Other] = []
    unreadable: List[draft_file.Finding] = []

    def add(path: Path):
        label = path_label(root, path)
        try:
            others.append(draft_file.Other(label, path.name, draft_file.parse(_read(path, label))))
        except Stop as e:
            unreadable.append((0, "compare", str(e)))

    for slug, copies in sorted(located.drafts.items()):
        if slug != stem:
            for c in copies:
                add(c.path)
    if against:
        directory = root / against
        if not directory.is_dir():
            raise Stop(f"--against не каталог: {against}")
        for path in _compared_files(directory):
            add(path)
    return others, unreadable


def check_draft(args) -> int:
    root, today, m, row = _load(args)
    if args.static is not None and not (root / args.static).is_dir():
        raise Stop(f"--static не каталог: {args.static}")
    redirects = tuple(args.redirect_prefix) if args.redirect_prefix else draft_file.DEFAULT_REDIRECTS
    v = row.cells
    slug = brief_file.draft_slug(v["url"])
    located = brief_file.locate(root, worktrees(root))
    briefs = located.briefs.get(v["cluster"], [])
    if not briefs:
        raise Stop(f"нет {brief_file.REL_DIR}/{v['cluster']}.md — сначала шаг brief")
    drafts = located.drafts.get(slug, []) if slug else []
    held = {f"{brief_file.REL_DIR}/{v['cluster']}.md": "brief"}
    if args.file is None:  # a named file or stdin makes the page's own draft file beside the point
        held[f"{brief_file.DRAFT_DIR}/{slug}.md"] = "draft"
    found = [(rel, held[rel], reason) for rel, reason in located.findings if rel in held]
    if found:
        print("\n".join(_finding(rel, 0, kind, reason) for rel, kind, reason in found))
        return 1
    brief = brief_file.parse(_read(briefs[0].path, path_label(root, briefs[0].path)))
    if args.file == "-":
        text, label, name = sys.stdin.read(), DRAFT, f"{slug}.md"
    elif args.file:
        path = root / args.file
        if not path.is_file():
            raise Stop(f"нет {args.file}")
        text, label, name = _read(path, args.file), path_label(root, path), path.name
    else:
        if not drafts:
            raise Stop(f"нет {brief_file.DRAFT_DIR}/{slug or '<slug>'}.md")
        text, label, name = _read(drafts[0].path, path_label(root, drafts[0].path)), path_label(root, drafts[0].path), drafts[0].path.name
    draft = draft_file.parse(text)
    # The images of a draft lie in the working copy the draft lives in; a named file and stdin are the root of the run.
    images = drafts[0].root if args.file is None else root
    others, unreadable = _others(root, located, name, args.against)
    draft_file.check(draft, name, brief, m, row, others, brief_file.read_deny(root), today,
                     images, args.static or draft_file.DEFAULT_STATIC, args.against, redirects)
    draft.findings.extend(unreadable)
    questions, items = draft_file.summary(draft)
    print(f"вопросов: {questions}, связей: {len(draft_file.internal_links(draft, m, row, redirects))}, источников: {items}")
    for line, field, reason in sorted(draft.findings, key=lambda f: (f[0], f[1] or "", f[2])):
        print(_finding(label, line, field, reason))
    return 1 if draft.findings else 0


def scan(args) -> int:
    """The forbidden-string, email and phone rules over any text: before a commit the procedure feeds the staged diff, the message and the branch name.

    The text has no tables, so the addresses of the claims of the project's briefs are the source addresses that may carry a query string.
    """
    # techdebt: docs/techdebt/2026-11-09-seo-article-mode.md
    root = args.project
    if args.file in (None, "-"):
        data, label = sys.stdin.buffer.read(), STDIN
    else:
        path = root / args.file
        try:
            data, label = path.read_bytes(), path_label(root, path)
        except OSError:
            raise Stop(f"нет {args.file}")
    # Replacement, not refusal: a diff may hold a file in another encoding, and a text left unread is a text left unscanned.
    text = data.decode("utf-8", errors="replace")
    if not text.strip():
        raise Stop("пустой ввод: нечего проверять — не сломался ли конвейер (git diff --cached, сообщение, ветка)?")
    addresses = brief_file.source_addresses(root, worktrees(root))
    findings = brief_file.deny_findings(text, brief_file.read_deny(root), "deny.txt") + brief_file.personal_findings(text, addresses)
    print(f"строк: {len(text.splitlines())}")
    for line, field, reason in sorted(findings, key=lambda f: (f[0], f[1] or "", f[2])):
        print(_finding(label, line, field, reason))
    return 1 if findings else 0


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="CLI of the /seo article mode.")
    sub = ap.add_subparsers(dest="command", required=True)

    def common(p: argparse.ArgumentParser):
        p.add_argument("page", help="page of the map: hub, entity or question")
        p.add_argument("--lang", help="needed only for a page that has several languages")
        p.add_argument("--root", type=Path)
        p.add_argument("--today", type=iso_date)

    common(sub.add_parser("next", help="the step the page is at, found from the files"))
    c = sub.add_parser("check-brief", help="check the brief of a page against the contract")
    common(c)
    c.add_argument("file", nargs="?", help="brief path from the project root, or - for stdin; default: the brief of the page")
    d = sub.add_parser("check-draft", help="check the draft of a page against its brief, the map and the other pages")
    common(d)
    d.add_argument("file", nargs="?", help="draft path from the project root, or - for stdin; default: the draft of the page")
    d.add_argument("--against", help="content directory of the project, from its root: its .md and .mdx files, nested folders included, are compared, "
                                     "and a relative image address is looked up from it; default: none")
    d.add_argument("--static", help=f"static directory of the project, from its root: where a site-absolute image address is looked up; default: {draft_file.DEFAULT_STATIC}")
    d.add_argument("--redirect-prefix", action="append", metavar="PATH",
                   help="directory of links that leave the site and are no internal links (repeatable, replaces the default); "
                        f"default: {' '.join(draft_file.DEFAULT_REDIRECTS)}")
    s = sub.add_parser("scan", help="forbidden strings, emails and phones in any text: the staged diff, the message and the branch name")
    s.add_argument("file", nargs="?", help="text path from the project root, or - for stdin; default: stdin")
    s.add_argument("--root", type=Path)
    args = ap.parse_args(argv)
    if args.root is not None and not args.root.is_dir():
        ap.error(f"--root не каталог: {args.root}")
    # techdebt: docs/techdebt/2026-11-09-seo-article-mode.md
    args.project = find_root(args.root.resolve() if args.root else None)[0]
    command = {"next": next_step, "check-brief": check_brief, "check-draft": check_draft, "scan": scan}[args.command]
    return run_masked(lambda: command(args), brief_file.read_deny(args.project), (Stop,))


if __name__ == "__main__":
    sys.exit(main())
