#!/usr/bin/env python3
"""seo_map — the CLI of the /seo map mode: check a map (a draft from stdin or the written file), reconcile it with
the site's link graph.

Rules: ../references/contract.md §Map file; output formats are pinned by ../tests/test_seo_map.py.

Usage: seo_map.py check [FILE | -] [--root DIR] [--today YYYY-MM-DD]
       seo_map.py reconcile [--snapshot PATH] [--not-crawled N] [--root DIR]
Exit codes: check — 0 clean · 1 findings · 2 missing input or usage; reconcile — 0 printed · 2 missing input or usage.
"""
import argparse
import csv
import datetime
import re
import sys
from pathlib import Path
from typing import List, Optional

import core_file
import domain_file
import map_file
import site_crawl
from seo_status import find_root, iso_date

DRAFT = "черновик"
SNAPSHOT_NAME = re.compile(r"\d{4}-\d{2}-\d{2}-links\.csv")


def _inputs(root: Path, today: datetime.date):
    """(tracked languages, core) or the name of the mode to run first."""
    domain_path = root / "docs/seo/domain.md"
    if not domain_path.is_file():
        return None, None, "domain"
    try:
        domain = domain_file.parse(domain_path.read_bytes().decode("utf-8-sig"))
    except (OSError, UnicodeDecodeError):
        return None, None, "domain"
    domain_file.check(domain, root, today)
    core = core_file.read(root)
    if core.state != "rows":
        return None, None, "core"
    return domain_file.langs(domain), core, None


def check(args) -> int:
    root, _, _ = find_root(args.root.resolve() if args.root else None)
    today = args.today or datetime.date.today()
    langs, core, missing = _inputs(root, today)
    if missing:
        print(f"нет docs/seo/{'domain.md' if missing == 'domain' else 'core.csv'} — сначала режим `{missing}`", file=sys.stderr)
        return 2
    if args.file == "-":
        text, label = sys.stdin.read(), DRAFT
    else:
        path = root / args.file
        if not path.is_file():
            print(f"нет {args.file}", file=sys.stderr)
            return 2
        text, label = path.read_bytes().decode("utf-8-sig"), args.file
    m = map_file.parse(text)
    map_file.check(m, root, today, langs, core)
    pages, published, links = map_file.summary(m)
    print(f"страниц: {pages} (опубликовано: {published}), связей: {links}")
    for line, field, reason in sorted(m.findings, key=lambda f: (f[0], f[1] or "", f[2])):
        head = label + (f":{line}" if line else "") + (f" {field}" if field else "")
        print(f"{head} — {reason}")
    return 1 if m.findings else 0


def latest_snapshot(root: Path) -> Optional[Path]:
    snapshots = sorted(p for p in (root / site_crawl.SNAPSHOT_DIR).glob("*-links.csv") if SNAPSHOT_NAME.fullmatch(p.name))
    return snapshots[-1] if snapshots else None


def reconcile(args) -> int:
    root, _, _ = find_root(args.root.resolve() if args.root else None)
    path = root / map_file.REL
    if not path.is_file():
        print(f"нет {map_file.REL} — сначала запись карты", file=sys.stderr)
        return 2
    snapshot = (root / args.snapshot) if args.snapshot else latest_snapshot(root)
    if snapshot is None or not snapshot.is_file():
        print(f"нет снимка графа в {site_crawl.SNAPSHOT_DIR}/ — сначала site_crawl.py", file=sys.stderr)
        return 2
    langs, core, _ = _inputs(root, datetime.date.today())
    m = map_file.parse(path.read_bytes().decode("utf-8-sig"))
    map_file.check(m, root, datetime.date.today(), langs, core)
    with snapshot.open(encoding="utf-8", newline="") as f:
        rec = map_file.reconcile(m, list(csv.DictReader(f)))
    out = [f"Сверка с сайтом: {snapshot.relative_to(root).as_posix() if snapshot.is_relative_to(root) else snapshot}"]
    out += [f"  нет на сайте: {a} → {b} «{anchor}» ({lang})" for a, b, anchor, lang in rec.missing_links]
    out += [f"  нет подписи: {url} — нет ссылки на {expert}" for url, expert in rec.no_byline]
    out += [f"  уже на сайте: {url} — статус {st}, сайт отдаёт 200" for url, st in rec.already_live]
    out += [f"  нет на сайте: {url} — статус published, сайт: {seen}" for url, seen in rec.missing_pages]
    out += [f"  вне карты: {url}" for url in rec.outside]
    out += [f"  сирота: {url}" for url in rec.orphans]
    if args.not_crawled:
        out.append(f"  сверка неполная: не обойдено адресов: {args.not_crawled}")
    if rec.empty() and not args.not_crawled:
        out.append("  расхождений нет")
    print("\n".join(out))
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="CLI of the /seo map mode.")
    sub = ap.add_subparsers(dest="command", required=True)
    c = sub.add_parser("check", help="check a map against the contract")
    c.add_argument("file", nargs="?", default=map_file.REL, help="map path from the project root, or - for stdin")
    c.add_argument("--root", type=Path)
    c.add_argument("--today", type=iso_date)
    r = sub.add_parser("reconcile", help="reconcile the written map with a site-crawl snapshot")
    r.add_argument("--snapshot", help="snapshot path from the project root; default: the latest one")
    r.add_argument("--not-crawled", type=int, default=0, help="addresses site_crawl.py left at its limit")
    r.add_argument("--root", type=Path)
    args = ap.parse_args(argv)
    if args.root is not None and not args.root.is_dir():
        ap.error(f"--root не каталог: {args.root}")
    return check(args) if args.command == "check" else reconcile(args)


if __name__ == "__main__":
    sys.exit(main())
