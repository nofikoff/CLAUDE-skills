#!/usr/bin/env python3
"""seo_audit — the `audit` mode of /seo: rules of the catalog measured on the project's snapshots, and the audit file.

The procedure that calls it: ../references/modes/audit.md; the rules: ../references/checklist.md; the file it writes:
../references/contract.md §Audit file. The model supplies only `action_type` and `action` per finding key —
`render` measures again, so severity, evidence, sources and the numbers cannot drift from the catalog.

Usage: seo_audit.py check-catalog
       seo_audit.py groups
       seo_audit.py freshness --group G [--root DIR] [--today YYYY-MM-DD]
       seo_audit.py run --group G [--root DIR] [--today YYYY-MM-DD] [--no-gsc]
       seo_audit.py render --group G --actions PATH|- [--root DIR] [--today YYYY-MM-DD] [--no-gsc]
Exit codes: 0 done · 1 catalog findings, or actions / file schema refused · 2 usage error · 3 cannot measure.
"""
import argparse
import csv
import datetime
import io
import json
import os
import re
import sys
import tempfile
import urllib.parse
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import audit_file
import audit_measures as am
import catalog
import core_file
import domain_file
import gsc_file
import map_file
import pages_file
from seo_status import find_root, git, iso_date

SKILL = Path(__file__).resolve().parent.parent
CRAWL_DIR = "docs/_local/seo/site"
CRAWL_NAME = re.compile(r"(\d{4}-\d{2}-\d{2})-links\.csv")
DOMAIN = "docs/seo/domain.md"
STRIKING_RULE_MEASURE = "striking"


class CannotMeasure(Exception):
    """Exit 3: the audit has nothing to stand on; the message says what the author has to do."""


class Refused(Exception):
    """Exit 1: the catalog, the actions or the rendered file do not hold."""


class UsageError(Exception):
    """Exit 2: the call names something the catalog does not have."""


def load_catalog(today: datetime.date) -> catalog.Catalog:
    cat = catalog.load(SKILL)
    catalog.check(cat, today)
    return cat


def _catalog_lines(cat: catalog.Catalog) -> str:
    return "\n".join(["каталог правил с нарушениями — seo_audit.py check-catalog:"] +
                     [f"  {catalog.format_finding(f)}" for f in cat.findings])


def _parse_date(text: str) -> Optional[datetime.date]:
    try:
        return datetime.date.fromisoformat(text)
    except ValueError:
        return None


def _latest(directory: Path, name: re.Pattern, today: datetime.date,
            site: Optional[str] = None) -> Tuple[Optional[Path], Optional[datetime.date]]:
    """Newest snapshot dated no later than the audit: an audit dated in the past reads that day's data."""
    found = []
    if directory.is_dir():
        for p in directory.iterdir():
            m = name.fullmatch(p.name)
            date = _parse_date(m.group(1)) if m else None
            if date and date <= today and p.is_file() and (site is None or m.group(2) == site):
                found.append((date, p))
    if not found:
        return None, None
    date, path = max(found)
    return path, date


def latest_crawl(root: Path, today: datetime.date) -> Tuple[Optional[Path], Optional[datetime.date]]:
    return _latest(root / CRAWL_DIR, CRAWL_NAME, today)


def read_text(path: Path, root: Path) -> str:
    try:
        return path.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError:
        raise CannotMeasure(f"{rel(root, path)} нечитаем: не UTF-8")
    except OSError as e:
        raise CannotMeasure(f"{rel(root, path)} нечитаем: {e.strerror or e}")


def read_crawl(path: Path, root: Path) -> List[Dict[str, str]]:
    try:
        return list(csv.DictReader(io.StringIO(read_text(path, root), newline="")))
    except csv.Error as e:
        raise CannotMeasure(f"{rel(root, path)} нечитаем: {e}")


def crawl_host(rows: List[Dict[str, str]]) -> str:
    for r in rows:
        url = r.get("from_url", "")
        if url:
            return am.host_key(urllib.parse.urlsplit(url).netloc)
    return ""


def latest_gsc(root: Path, host: str, today: datetime.date) -> Tuple[Optional[Path], Optional[datetime.date]]:
    """The crawled host's Search Console property only."""
    return _latest(root / gsc_file.SNAPSHOT_DIR, gsc_file.NAME, today, gsc_file.site_slug(host) if host else None)


def needs_pages(cat: catalog.Catalog, group: str) -> bool:
    """Whether a rule of the group reads the crawl's page facts; only then is the file an input of the audit."""
    return any(r.cells.get("measure") in am.PAGES_MEASURES for r in catalog.rules(cat, group))


def crawl_pages(root: Path, crawl_date: datetime.date) -> Optional[Path]:
    """The page facts written in the same pass as the links snapshot of that date (ADR-061); another date is another crawl."""
    path = root / pages_file.rel_name(crawl_date)
    return path if path.is_file() else None


def fresh(date: Optional[datetime.date], today: datetime.date, limit: int) -> bool:
    return date is not None and 0 <= (today - date).days <= limit


def rel(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def file_date(root: Path, relpath: str) -> str:
    r = git(root, "log", "-1", "--format=%cs", "--", relpath)
    if r and r.returncode == 0 and r.stdout.strip():
        return r.stdout.strip()
    return datetime.date.fromtimestamp((root / relpath).stat().st_mtime).isoformat()


def cmd_check_catalog(args) -> int:
    cat = load_catalog(datetime.date.today())
    for f in cat.findings:
        print(catalog.format_finding(f))
    return 1 if cat.findings else 0


def cmd_groups(args) -> int:
    cat = load_catalog(datetime.date.today())
    if cat.findings:
        print(_catalog_lines(cat), file=sys.stderr)
        return 1
    for group in catalog.groups(cat):
        print(group)
    return 0


def cmd_freshness(args) -> int:
    root, today = _root(args), args.today or datetime.date.today()
    crawl, crawl_date = latest_crawl(root, today)
    host = crawl_host(read_crawl(crawl, root)) if crawl else ""
    gsc, gsc_date = latest_gsc(root, host, today)
    # A snapshot that breaks its schema is not usable, so step 4 of the procedure fetches a new one.
    broken = len(gsc_file.read(gsc).findings) if gsc else 0
    out = {
        "crawl": {"path": rel(root, crawl) if crawl else None, "date": crawl_date.isoformat() if crawl_date else None,
                  "fresh": fresh(crawl_date, today, am.CRAWL_MAX_AGE_DAYS)},
        "gsc": {"path": rel(root, gsc) if gsc else None, "date": gsc_date.isoformat() if gsc_date else None,
                "fresh": fresh(gsc_date, today, am.GSC_MAX_AGE_DAYS) and not broken, "violations": broken},
    }
    cat = load_catalog(datetime.date.today())
    if not cat.findings and needs_pages(cat, args.group):
        # A links snapshot from before page facts existed is fresh by date and useless to this group: step 4 of the
        # procedure crawls again instead of letting the audit skip every rule.
        pages = crawl_pages(root, crawl_date) if crawl_date else None
        pages_broken = len(pages_file.read(pages).findings) if pages else 0
        out["crawl"]["pages"] = rel(root, pages) if pages else None
        out["crawl"]["fresh"] = out["crawl"]["fresh"] and pages is not None and not pages_broken
    print(json.dumps(out, ensure_ascii=False))
    return 0


def measure(root: Path, today: datetime.date, group: str, no_gsc: bool) -> Tuple[Dict, catalog.Catalog]:
    """The JSON of `run`: every rule of the group over the newest snapshots."""
    # The catalog is the skill's, judged by the real date; `today` dates the audit and its snapshots.
    cat = load_catalog(datetime.date.today())
    if cat.findings:
        raise Refused(_catalog_lines(cat))
    if group not in catalog.groups(cat):
        raise UsageError(f"неизвестная группа: {group}; группы: {', '.join(catalog.groups(cat))}")
    domain_path = root / DOMAIN
    if not domain_path.is_file():
        raise CannotMeasure(f"нет {DOMAIN} — сначала /seo domain")
    domain = domain_file.parse(read_text(domain_path, root))
    crawl, crawl_date = latest_crawl(root, today)
    if not fresh(crawl_date, today, am.CRAWL_MAX_AGE_DAYS):
        seen = f" (последний: {crawl_date.isoformat()})" if crawl_date else ""
        raise CannotMeasure(f"нет свежего снимка обхода{seen}, порог {am.CRAWL_MAX_AGE_DAYS} дн. — запусти site_crawl.py")
    graph = am.Graph(read_crawl(crawl, root))
    notes = [f"страниц: {len(graph.pages)}; адресов без строки: {graph.missing}"]
    scope = []
    gsc_rows, gsc_scope = None, None
    if not no_gsc:
        gsc_path, gsc_date = latest_gsc(root, graph.host, today)
        if fresh(gsc_date, today, am.GSC_MAX_AGE_DAYS):
            snap = gsc_file.read(gsc_path)
            if snap.findings:
                note = f"отброшен: нарушений схемы {len(snap.findings)} — правила Search Console пропущены"
            else:
                gsc_rows = snap.rows
                window = (min((r["start_date"] for r in snap.rows), default=""),
                          max((r["end_date"] for r in snap.rows), default=""))
                note = f"окно {window[0]} — {window[1]}" if window[0] else "строк нет"
            gsc_scope = {"source": "gsc", "snapshot": rel(root, gsc_path), "date": gsc_date.isoformat(), "note": note}
    core = core_file.read(root)
    core_rows = None
    if core.state in ("rows", "header_only"):
        bad = {line for line, _, _ in core.findings}
        core_rows = [v for line, v in core.records if line not in bad]
    services = None
    map_path = root / map_file.REL
    if map_path.is_file():
        m = map_file.parse(read_text(map_path, root))
        hosts = map_file.site_hosts(m)
        wanted = set()
        for r in m.valid_rows("Pages"):
            where = map_file.address(r.cells.get("url", ""), r.cells.get("lang", ""), hosts)
            if r.cells.get("kind") == "service" and where:
                # map.md and the site may disagree on the trailing slash; the map's own reconcile treats both as one page.
                wanted.add((where[0], map_file.path_key(where[1])))
        services = {k for k in graph.pages if map_file.site_address(graph.urls[k]) in wanted}
    else:
        notes.append("нет map.md: страницы услуг не отмечены")
    scope.append({"source": "site-crawl", "snapshot": rel(root, crawl), "date": crawl_date.isoformat(),
                  "note": "; ".join(notes)})
    pages_rows = None
    pages_path = crawl_pages(root, crawl_date) if needs_pages(cat, group) else None
    if pages_path:
        snap = pages_file.read(pages_path)
        if snap.findings:
            note = f"отброшен: нарушений схемы {len(snap.findings)} — правила файла страниц пропущены"
        else:
            pages_rows, note = snap.rows, f"страниц: {len(snap.rows)}"
        scope.append({"source": "site-crawl-pages", "snapshot": rel(root, pages_path), "date": crawl_date.isoformat(),
                      "note": note})
    if gsc_scope:
        scope.append(gsc_scope)
    if core_rows is not None:
        scope.append({"source": "core", "snapshot": core_file.REL, "date": file_date(root, core_file.REL), "note": ""})
    if services is not None:
        scope.append({"source": "map", "snapshot": map_file.REL, "date": file_date(root, map_file.REL), "note": ""})
    inp = am.Inputs(graph, gsc=gsc_rows, core=core_rows, services=services, stop_list=catalog.stop_list(cat),
                    langs=domain_file.langs(domain), pages=pages_rows)
    findings, skipped, extra = [], [], []
    for rule in catalog.rules(cat, group):
        v = rule.cells
        found, reasons = am.MEASURES[v["measure"]](inp)
        skipped += [{"rule": v["id"], "reason": r} for r in reasons]
        for f in found:
            findings.append({
                "key": f"{v['id']}|{f.page}|{f.detail}", "rule": v["id"], "severity": catalog.severity(rule, cat.sources),
                "evidence": v["evidence"], "page": f.page, "detail": f.detail, "measured": f.measured,
                "sources": [sid for sid, contra in rule.source_refs() if not contra],
                "remeasure": v.get("remeasure", ""), "facts": f.facts})
            if v["measure"] == STRIKING_RULE_MEASURE:
                extra += [(donor, f.page) for donor, _ in f.facts["donors"]]
    data = {"group": group, "date": today.isoformat(), "scope": scope, "findings": findings,
            "pagerank": am.pagerank_table(inp, extra), "skipped": skipped}
    return data, cat


def cmd_run(args) -> int:
    root, today = _root(args), args.today or datetime.date.today()
    data, _ = measure(root, today, args.group, args.no_gsc)
    print(json.dumps(data, ensure_ascii=False, indent=1))
    return 0


def read_actions(source: str) -> List[Dict]:
    try:
        text = sys.stdin.read() if source == "-" else Path(source).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise Refused(f"действия нечитаемы: {e}")
    try:
        actions = json.loads(text)
    except ValueError as e:
        raise Refused(f"действия — не JSON: {e}")
    if not isinstance(actions, list) or not all(isinstance(a, dict) for a in actions):
        raise Refused("действия — не список объектов {key, action_type, action}")
    return actions


def merge_actions(findings: List[Dict], actions: List[Dict]) -> List[str]:
    """Problems with the model's actions; on success every finding carries action_type and action."""
    by_key: Dict[str, Dict] = {}
    problems = []
    for a in actions:
        key = a.get("key")
        if not isinstance(key, str):
            problems.append("действие без key")
            continue
        by_key[key] = a
    keys = {f["key"] for f in findings}
    problems += [f"нет такой находки: {k}" for k in sorted(set(by_key) - keys)]
    for f in findings:
        a = by_key.get(f["key"])
        if a is None:
            problems.append(f"нет действия для находки {f['key']}")
            continue
        action_type, action = a.get("action_type", ""), " ".join(str(a.get("action", "")).split())
        if action_type not in audit_file.ACTION_TYPES:
            problems.append(f"{f['key']}: action_type не из {', '.join(audit_file.ACTION_TYPES)}")
        if not action:
            problems.append(f"{f['key']}: пустое action")
        f["action_type"], f["action"] = action_type, action
    return problems


def carry_statuses(root: Path, path: Path, findings: List[Dict]) -> List[Dict]:
    """Statuses other than `open` of the same-date file; rows whose finding is gone are returned to be kept."""
    for f in findings:
        f["status"] = audit_file.OPEN
    if not path.is_file():
        return []
    old = audit_file.parse(read_text(path, root))
    section = old.table.sections.get("Findings")
    broken = [r.line for r in section.rows if not r.valid] if section else []
    if broken:
        # Such a row drops out of valid_rows, and its status would come back as `open` without a word.
        raise Refused(f"{audit_file.DIR}/{path.name}: строки {', '.join(map(str, broken))} в ## Findings не читаются "
                      f"(не та длина строки, например `|` без `\\` в причине) — исправь файл и повтори")
    by_key = {(f["rule"], f["page"], f["detail"]): f for f in findings}
    kept = []
    for row in old.valid_rows("Findings"):
        v = row.cells
        status = v.get("status", "")
        if status == audit_file.OPEN or not status:
            continue
        key = (v.get("rule", ""), v.get("page", ""), v.get("detail", ""))
        if key in by_key:
            by_key[key]["status"] = status
        else:
            kept.append({"rule": key[0], "severity": v.get("severity", ""), "evidence": v.get("evidence", ""),
                         "page": key[1], "detail": key[2], "measured": v.get("measured", ""),
                         "action_type": v.get("action_type", ""), "action": v.get("action", ""),
                         "sources": audit_file.split_sources(v.get("sources", "")),
                         "remeasure": v.get("remeasure", ""), "status": status})
    old_sources = {r.cells.get("id", ""): r.cells for r in old.valid_rows("Sources")}
    for k in kept:
        k["_old_sources"] = old_sources
    return kept


def source_rows(findings: List[Dict], registry: Dict[str, Dict[str, str]]) -> List[Dict]:
    ids = sorted({sid for f in findings for sid in f["sources"]})
    old = {}
    for f in findings:
        old.update(f.get("_old_sources", {}))
    rows = []
    for sid in ids:
        r = registry.get(sid) or old.get(sid)
        if r is None:
            continue
        rows.append({"id": sid, "title": r.get("title", ""), "url": r.get("url", ""), "read": r.get("read", ""),
                     "class": r.get("class", "")})
    return rows


def cmd_render(args) -> int:
    root, today = _root(args), args.today or datetime.date.today()
    actions = read_actions(args.actions)
    data, cat = measure(root, today, args.group, args.no_gsc)
    problems = merge_actions(data["findings"], actions)
    if problems:
        raise Refused("\n".join(["действия не сходятся с замером:"] + [f"  {p}" for p in problems]))
    name = f"{today.isoformat()}-{args.group}.md"
    path = root / audit_file.DIR / name
    kept = carry_statuses(root, path, data["findings"])
    findings = data["findings"] + kept
    data = dict(data, findings=findings, sources=source_rows(findings, cat.sources))
    text = audit_file.render(data)
    audit = audit_file.parse(text)
    audit_file.check(audit, name, today, catalog.groups(cat))
    if audit.findings:
        raise Refused("\n".join(["файл аудита не прошёл проверку схемы, не записан:"] +
                                [f"  {audit_file.DIR}/{name}:{line or ''} {field or ''} — {reason}"
                                 for line, field, reason in audit.findings]))
    _write(path, text)
    print(rel(root, path))
    return 0


def _write(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=".md")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _root(args) -> Path:
    root, _, _ = find_root(args.root.resolve() if args.root else None)
    return root


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Catalog-driven SEO audit of a project's site.")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("check-catalog", help="check the rule catalog and the source registry").set_defaults(fn=cmd_check_catalog)
    sub.add_parser("groups", help="print the rule groups of the catalog").set_defaults(fn=cmd_groups)
    for name, fn, help_text in (("freshness", cmd_freshness, "age of the newest snapshots"),
                                ("run", cmd_run, "measure the rules of a group, JSON on stdout"),
                                ("render", cmd_render, "measure again and write the audit file with the model's actions")):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("--group", required=True)
        p.add_argument("--root", type=Path, help="project root; default: git toplevel of the cwd, else the cwd")
        p.add_argument("--today", type=iso_date, help="audit date; default: local today")
        if name != "freshness":
            p.add_argument("--no-gsc", action="store_true", help="measure without Search Console")
        if name == "render":
            p.add_argument("--actions", required=True, help="JSON list of {key, action_type, action}; - for stdin")
        p.set_defaults(fn=fn)
    args = ap.parse_args(argv)
    if getattr(args, "root", None) is not None and not args.root.is_dir():
        ap.error(f"--root не каталог: {args.root}")
    try:
        return args.fn(args)
    except UsageError as e:
        ap.error(str(e))
    except Refused as e:
        print(e, file=sys.stderr)
        return 1
    except CannotMeasure as e:
        print(f"остановка: {e}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
