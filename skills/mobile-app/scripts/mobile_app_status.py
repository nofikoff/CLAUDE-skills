#!/usr/bin/env python3
"""mobile_app_status — the `status` mode of /mobile-app: what app work a project holds, read-only.

Layout and audit-file grammar: ../references/contract.md. Output format is pinned by ../tests/test_status.py.

Usage: mobile_app_status.py [--root DIR] [--today YYYY-MM-DD] [--refs DIR] [--next]
Exit codes: 0 output printed, violations included · 2 usage error.
"""
import argparse
import datetime
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import freshness  # noqa: E402  (sibling module of this skill, not of a neighbour)

GIT_TIMEOUT = 10
HEADER_SCAN_LINES = 10
SLUG = r"[a-z0-9]+(?:-[a-z0-9]+)*"
DATE = r"\d{4}-\d{2}-\d{2}"
AUDITS = "docs/mobile-app/audits"
RESEARCH = "docs/_local/research_notes"
REPORTS = "docs/_local/reports"
RESEARCH_DIR = re.compile(rf"({DATE})-mobile-app")
TOPIC_FILE = re.compile(rf"(canon|onboarding|complaints|stack-store|domain-{SLUG})\.md")
SCREENS_FILE = re.compile(rf"({DATE})-mobile-app-({SLUG})\.html")
AUDIT_FILE = re.compile(rf"({SLUG})\.md")
LOCAL_PROBES = ("docs/_local/research_notes/probe/probe.md", "docs/_local/reports/probe.html",
                "docs/_local/mobile-app/shots/probe.png")

SEVERITIES = ("high", "medium", "low")
OWNERS = ("app", "design", "backend", "store", "product")
PLATFORMS = ("android", "ios", "both")
SOURCE_FORMS = ("draft ", "build ", "code ")
EVIDENCE_FORMS = ("draft ", "shot ", "code ", "console ", "metrics ", "manual ")
REQUIRED_COLUMNS = ("item", "severity", "owner", "evidence", "problem", "action")
HEADER_LINES = ("Date", "Target", "Source", "Platform", "Checked")
FINDINGS_HEADING = re.compile(r"##\s+findings\b.*", re.IGNORECASE)
HEADING = re.compile(r"##\s+.+")

NO_RESULTS = "Результатов /mobile-app в проекте нет."
CHAIN_DONE = "цепочка пройдена; следующий поток — по решению автора"
# Which research topic rechecks a reference file whose facts went stale.
TOPIC_OF = {"store.md": "stack-store", "stack.md": "stack-store", "patterns.md": "onboarding"}


class Item(NamedTuple):
    id: str
    block: str
    platform: str
    domain: bool


class Audit(NamedTuple):
    target: str
    date: datetime.date
    platform: str
    checked: Set[str]
    findings: List[str]


class Report:
    def __init__(self, root: Path, today: datetime.date, in_git: bool):
        self.root = root
        self.today = today
        self.in_git = in_git
        self.notes: List[str] = []
        self.violations: List[Tuple[str, int, str]] = []

    def violation(self, rel: str, reason: str, line: int = 0, field: str = ""):
        head = rel + (f":{line}" if line else "") + (f" {field}" if field else "")
        self.violations.append((rel, line, f"{head} — {reason}"))


def git(cwd: Path, *args: str) -> Optional[subprocess.CompletedProcess]:
    # Optional locks off: even a read-only git call may otherwise refresh the project's index.
    env = dict(os.environ, GIT_OPTIONAL_LOCKS="0")
    try:
        return subprocess.run(["git", "-C", str(cwd), *args], env=env, capture_output=True, text=True, timeout=GIT_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired):
        return None


def find_root(explicit: Optional[Path]) -> Tuple[Path, bool, Optional[str]]:
    if explicit is not None:
        r = git(explicit, "rev-parse", "--show-toplevel")
        return explicit, bool(r and r.returncode == 0), None
    cwd = Path.cwd().resolve()
    r = git(cwd, "rev-parse", "--show-toplevel")
    if r and r.returncode == 0 and r.stdout.strip():
        return Path(r.stdout.strip()), True, None
    return cwd, False, "вне git — корень: текущий каталог"


def entries(directory: Path) -> List[Path]:
    """Entries of a contract directory; dotfiles are OS litter (.DS_Store), not contract entries."""
    if not directory.is_dir():
        return []
    return sorted(p for p in directory.iterdir() if not p.name.startswith("."))


def checklist_items(refs: Path) -> List[Item]:
    """Items of every `### <block>` table in file order; a block under `## Domain items` is a domain block."""
    text = (refs / "checklist.md").read_text(encoding="utf-8")
    place: Dict[int, Tuple[str, str]] = {}
    section, block = "", ""
    for n, line in enumerate(text.splitlines(), 1):
        if line.startswith("## "):
            section, block = line[3:].strip(), ""
        elif line.startswith("### "):
            block = line[4:].strip()
        place[n] = (section, block)
    items: List[Item] = []
    for table in freshness.tables(text):
        section, block = place[table.line]
        if not block or table.header[:1] != ["id"] or "platform" not in table.header:
            continue
        p = table.header.index("platform")
        items += [Item(row[0], block, row[p], section == "Domain items") for _, row in table.rows if len(row) == len(table.header)]
    return items


def split_ids(text: str) -> List[str]:
    return [p.strip() for p in text.split(",") if p.strip()]


def read_header(report: Report, rel: str, text: str) -> Dict[str, Tuple[int, str]]:
    found: Dict[str, Tuple[int, str]] = {}
    for n, line in enumerate(text.splitlines()[:HEADER_SCAN_LINES], 1):
        for label in HEADER_LINES:
            m = re.fullmatch(rf"\*\*{label}:\*\*\s*(.*)", line.strip())
            if not m:
                continue
            if label in found:
                report.violation(rel, "повтор строки, читается первая", n, label)
            else:
                found[label] = (n, m.group(1).strip())
    return found


def read_findings(report: Report, rel: str, text: str, checked: Set[str]) -> List[str]:
    lines = text.splitlines()
    headings = [n for n, l in enumerate(lines, 1) if FINDINGS_HEADING.fullmatch(l.rstrip())]
    for n in headings[1:]:
        report.violation(rel, "повтор раздела ## Findings, читается первый", n)
    if not headings:
        return []
    start = headings[0]
    end = next((n for n in range(start + 1, len(lines) + 1) if HEADING.fullmatch(lines[n - 1].rstrip())), len(lines) + 1)
    block: List[Tuple[int, str]] = []
    for n in range(start + 1, end):
        if lines[n - 1].lstrip().startswith("|"):
            block.append((n, lines[n - 1]))
        elif block:
            break
    if not block:
        return []
    if len(block) < 2 or not all(freshness.SEPARATOR_CELL.fullmatch(c) for c in freshness.cells(block[1][1])):
        report.violation(rel, "нет таблицы", start, "## Findings")
        return []
    columns = [c.lower() for c in freshness.cells(block[0][1])]
    missing = [c for c in REQUIRED_COLUMNS if c not in columns]
    for c in missing:
        report.violation(rel, "нет колонки", block[0][0], c)
    if missing:
        return []
    found = []
    for n, line in block[2:]:
        row = freshness.cells(line)
        if len(row) != len(columns):
            report.violation(rel, "не та длина строки", n)
            continue
        cell = dict(zip(columns, row))
        problems = []
        if cell["item"] not in checked:
            problems.append(("item", "нет в строке Checked"))
        if cell["severity"] not in SEVERITIES:
            problems.append(("severity", "не high, medium или low"))
        if cell["owner"] not in OWNERS:
            problems.append(("owner", "не из " + ", ".join(OWNERS)))
        parts = [p.strip() for p in cell["evidence"].split(" · ")]
        if not cell["evidence"] or not all(p.startswith(EVIDENCE_FORMS) for p in parts):
            problems.append(("evidence", "не в формах " + ", ".join(f.strip() for f in EVIDENCE_FORMS)))
        for field in ("problem", "action"):
            if not cell[field]:
                problems.append((field, "пусто"))
        for field, why in problems:
            report.violation(rel, why, n, field)
        if not problems:
            found.append(cell["severity"])
    return found


def read_audit(report: Report, rel: str, target: str, text: str, items: Dict[str, Item]) -> Optional[Audit]:
    head = read_header(report, rel, text)
    for label in HEADER_LINES:
        if label not in head:
            report.violation(rel, f"нет строки `**{label}:**`")
    if any(label not in head for label in HEADER_LINES):
        return None
    excluded = False
    n, value = head["Date"]
    date = freshness.parse_date(value)
    if date is None:
        report.violation(rel, f"не дата YYYY-MM-DD: {value}", n, "Date")
        excluded = True
    elif date > report.today:
        report.violation(rel, "позже сегодняшней даты", n, "Date")
        excluded = True
    n, value = head["Target"]
    m = re.fullmatch(rf"(screen|flow) ({SLUG})", value)
    if not m:
        report.violation(rel, "не `screen <slug>` или `flow <slug>`", n, "Target")
        excluded = True
    elif m.group(2) != target:
        report.violation(rel, f"slug не совпадает с именем файла: {m.group(2)}", n, "Target")
        excluded = True
    n, value = head["Source"]
    parts = [p.strip() for p in value.split(" · ")]
    if not value or not all(p.startswith(SOURCE_FORMS) for p in parts):
        report.violation(rel, "не в формах draft, build, code", n, "Source")
        excluded = True
    n, platform = head["Platform"]
    if platform not in PLATFORMS:
        report.violation(rel, "не android, ios или both", n, "Platform")
        excluded = True
    n, value = head["Checked"]
    checked: Set[str] = set()
    for item_id in split_ids(value):
        item = items.get(item_id)
        if item is None:
            report.violation(rel, f"нет в checklist: {item_id}", n, "Checked")
        elif platform in ("android", "ios") and item.platform not in ("both", platform):
            report.violation(rel, f"пункт платформы {item.platform}: {item_id}", n, "Checked")
        else:
            checked.add(item_id)
    if not split_ids(value):
        report.violation(rel, "пусто", n, "Checked")
        excluded = True
    if excluded or date is None:
        return None
    return Audit(target, date, platform, checked, read_findings(report, rel, text, checked))


def scan_audits(report: Report, items: Dict[str, Item]) -> Tuple[List[str], List[Audit]]:
    files, audits = [], []
    for p in entries(report.root / AUDITS):
        rel = p.relative_to(report.root).as_posix()
        files.append(rel)
        m = AUDIT_FILE.fullmatch(p.name)
        if not (m and p.is_file()):
            report.violation(rel, "имя не по шаблону <target>.md")
            continue
        try:
            text = p.read_bytes().decode("utf-8-sig")
        except (OSError, UnicodeDecodeError):
            report.violation(rel, "нечитаем")
            continue
        audit = read_audit(report, rel, m.group(1), text, items)
        if audit is not None:
            audits.append(audit)
    return files, audits


def scan_research(report: Report) -> List[Tuple[str, List[str]]]:
    found = []
    for d in entries(report.root / RESEARCH):
        if not (d.is_dir() and RESEARCH_DIR.fullmatch(d.name)):
            continue
        topics = []
        for p in entries(d):
            if TOPIC_FILE.fullmatch(p.name) and p.is_file():
                topics.append(p.stem)
            else:
                report.violation(p.relative_to(report.root).as_posix(), "имя не по шаблону <topic>.md")
        found.append((d.name, topics))
    return found


def scan_screens(report: Report) -> List[Tuple[str, datetime.date]]:
    """(flow, date) of the newest draft of every flow."""
    newest: Dict[str, datetime.date] = {}
    for p in entries(report.root / REPORTS):
        m = SCREENS_FILE.fullmatch(p.name)
        if not m:
            continue
        date = freshness.parse_date(m.group(1))
        if date is None:
            report.violation(p.relative_to(report.root).as_posix(), "дата в имени не разбирается")
            continue
        flow = m.group(2)
        if flow not in newest or date > newest[flow]:
            newest[flow] = date
    return sorted(newest.items())


def local_ignored(root: Path) -> bool:
    for probe in LOCAL_PROBES:
        r = git(root, "check-ignore", "-q", "--no-index", "--", probe)
        if not (r and r.returncode == 0):
            return False
    return True


def next_step(stale: List[freshness.Fact], audit_files: List[str], audits: List[Audit],
              screens: List[Tuple[str, datetime.date]]) -> Tuple[bool, str]:
    if stale:
        rel = stale[0].file
        topic = TOPIC_OF.get(rel) or "domain:" + Path(rel).stem
        return True, f"/mobile-app research {topic}"
    if audit_files and not audits:
        return False, f"исправить нарушения в {audit_files[0]}"
    if not screens and not audits:
        return True, "/mobile-app screens <поток>"
    audited = {a.target: a.date for a in audits}
    pending = [(date, flow) for flow, date in screens if flow not in audited or audited[flow] < date]
    if pending:
        return True, f"/mobile-app audit {min(pending)[1]}"
    return False, CHAIN_DONE


def audit_line(audit: Audit) -> str:
    counts = {s: audit.findings.count(s) for s in SEVERITIES}
    by = ", ".join(f"{s} {counts[s]}" for s in SEVERITIES)
    return (f"  {audit.target}  {audit.date.isoformat()}  {audit.platform}  оценено {len(audit.checked)}, "
            f"находок {len(audit.findings)} ({by})")


def coverage_lines(items: List[Item], audits: List[Audit]) -> List[str]:
    checked = set().union(*(a.checked for a in audits)) if audits else set()
    general = [i for i in items if not i.domain]
    covered = [i for i in general if i.id in checked]
    out = [f"Покрытие checklist: {len(covered)} из {len(general)} пунктов"]
    blocks = []
    for i in general:
        if i.block not in blocks:
            blocks.append(i.block)
    untouched = [b for b in blocks if not any(i.block == b and i.id in checked for i in general)]
    if untouched:
        out.append("  блоки без оценённых пунктов: " + ", ".join(untouched))
    domains: List[str] = []
    for i in items:
        if i.domain and i.block not in domains:
            domains.append(i.block)
    for d in domains:
        mine = [i for i in items if i.domain and i.block == d]
        k = sum(1 for i in mine if i.id in checked)
        if k:
            out.append(f"  домен {d}: {k} из {len(mine)}")
    return out


def build(report: Report, refs: Path) -> Tuple[List[str], Tuple[bool, str]]:
    items = checklist_items(refs)
    by_id = {i.id: i for i in items}
    research = scan_research(report)
    screens = scan_screens(report)
    audit_files, audits = scan_audits(report, by_id)
    facts, problems = freshness.scan(refs, report.today)
    stale = freshness.expired(facts, report.today)

    out = [f"Mobile-app-статус: {report.root}"] + report.notes
    if report.in_git and (research or screens) and not local_ignored(report.root):
        out.append("предупреждение: docs/_local/ не исключён из git — заметки и черновики попадут в историю")
    blocks: List[List[str]] = []
    if not (research or screens or audit_files):
        blocks.append([NO_RESULTS])
    if research:
        blocks.append(["Исследования:"] + [f"  {name}: " + (", ".join(t) if t else "пусто") for name, t in research])
    if screens:
        audited = {a.target: a.date for a in audits}
        lines = ["Черновики экранов:"]
        for flow, date in screens:
            state = "аудита нет" if flow not in audited else (
                "аудит старше черновика" if audited[flow] < date else "аудит есть")
            lines.append(f"  {flow}  {date.isoformat()}  {state}")
        blocks.append(lines)
    if audits:
        blocks.append(["Аудиты:"] + [audit_line(a) for a in sorted(audits, key=lambda a: (a.date, a.target))])
    if audit_files:
        blocks.append(coverage_lines(items, audits))
    if report.violations:
        blocks.append([f"Нарушения контракта ({len(report.violations)}):"] + [
            f"  {text}" for _, _, text in sorted(report.violations)])
    if stale:
        blocks.append([f"Устаревшие факты скилла (recheck_after раньше {report.today.isoformat()}): {len(stale)}"] + [
            f"  {f.file} {f.id}  recheck_after {f.recheck_after.isoformat()}" for f in stale])
    else:
        blocks.append([f"Устаревших фактов скилла нет на {report.today.isoformat()}."])
    if problems:
        blocks.append([f"Нарушения формата references ({len(problems)}):"] + [
            f"  {p.file}" + (f":{p.line}" if p.line else "") + f" — {p.text}" for p in problems])
    step = next_step(stale, audit_files, audits, screens)
    is_command, text = step
    blocks.append([f"Следующая команда: `{text}`" if is_command else f"Следующая команда: {text}"])
    for block in blocks:
        out += [""] + block
    return out, step


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Native mobile app work of a project, read-only.")
    ap.add_argument("--root", type=Path, help="project root; default: git toplevel of the cwd, else the cwd")
    ap.add_argument("--today", type=freshness.iso_date, help="date staleness is measured from; default: local today")
    ap.add_argument("--refs", type=Path, default=freshness.REFS, help="references directory; default: the skill's own")
    ap.add_argument("--next", action="store_true", help="print the next /mobile-app command as one line")
    args = ap.parse_args(argv)
    if args.root is not None and not args.root.is_dir():
        ap.error(f"--root не каталог: {args.root}")
    root, in_git, note = find_root(args.root.resolve() if args.root else None)
    report = Report(root, args.today or datetime.date.today(), in_git)
    if note:
        report.notes.append(note)
    lines, (is_command, text) = build(report, args.refs)
    if args.next:
        print(text if is_command else f"/mobile-app: {text}")
    else:
        print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
