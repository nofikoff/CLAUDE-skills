#!/usr/bin/env python3
"""freshness — facts of the /mobile-app references whose `recheck_after` has passed, read-only.

Rule and offsets: ../references/contract.md §Freshness. Output format is pinned by ../tests/test_freshness.py.

Usage: freshness.py [--refs DIR] [--today YYYY-MM-DD]
Exit codes: 0 output printed, format problems included · 2 usage error.
"""
import argparse
import datetime
import re
import sys
from pathlib import Path
from typing import List, NamedTuple, Optional, Tuple

REFS = Path(__file__).resolve().parents[1] / "references"
# Every table of these files carries both dates; elsewhere only the benchmark tables do.
REQUIRED = ("store.md", "stack.md")
OPTIONAL = ("patterns.md",)
DOMAINS = "domains"
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
CELL_SPLIT = re.compile(r"(?<!\\)\|")
SEPARATOR_CELL = re.compile(r":?-{3,}:?")


class Fact(NamedTuple):
    file: str
    line: int
    id: str
    checked: datetime.date
    recheck_after: datetime.date


class Problem(NamedTuple):
    file: str
    line: int
    text: str


class Table(NamedTuple):
    line: int
    header: List[str]
    rows: List[Tuple[int, List[str]]]


def parse_date(text: str) -> Optional[datetime.date]:
    if not DATE.fullmatch(text):
        return None
    try:
        return datetime.date.fromisoformat(text)
    except ValueError:
        return None


def cells(line: str) -> List[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    out = []
    for c in CELL_SPLIT.split(s):
        c = c.replace("\\|", "|").strip()
        if len(c) >= 2 and c.startswith("`") and c.endswith("`"):
            c = c[1:-1].strip()
        out.append(c)
    return out


def tables(text: str) -> List[Table]:
    """Markdown tables outside code fences, with the line number of every row."""
    found: List[Table] = []
    lines = text.splitlines()
    in_code = False
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("```"):
            in_code = not in_code
            i += 1
            continue
        if in_code or not line.lstrip().startswith("|"):
            i += 1
            continue
        block = []
        while i < len(lines) and lines[i].lstrip().startswith("|"):
            block.append((i + 1, lines[i]))
            i += 1
        if len(block) >= 2 and all(SEPARATOR_CELL.fullmatch(c) for c in cells(block[1][1])):
            found.append(Table(block[0][0], [c.lower() for c in cells(block[0][1])],
                               [(n, cells(l)) for n, l in block[2:]]))
    return found


def scanned_files(refs: Path) -> List[Tuple[str, bool]]:
    """(path relative to refs, whether every table must carry the dates)."""
    files = [(name, True) for name in REQUIRED] + [(name, False) for name in OPTIONAL]
    domains = refs / DOMAINS
    if domains.is_dir():
        files += [(f"{DOMAINS}/{p.name}", False) for p in sorted(domains.glob("*.md"))]
    return files


def scan(refs: Path, today: datetime.date) -> Tuple[List[Fact], List[Problem]]:
    facts: List[Fact] = []
    problems: List[Problem] = []
    for rel, required in scanned_files(refs):
        path = refs / rel
        if not path.is_file():
            if required:
                problems.append(Problem(rel, 0, "файла нет"))
            continue
        for table in tables(path.read_text(encoding="utf-8")):
            dated = "checked" in table.header and "recheck_after" in table.header
            if not dated:
                if required:
                    problems.append(Problem(rel, table.line, "таблица без колонок checked и recheck_after"))
                continue
            c_idx, r_idx = table.header.index("checked"), table.header.index("recheck_after")
            id_idx = table.header.index("id") if "id" in table.header else 0
            for n, row in table.rows:
                if len(row) != len(table.header):
                    problems.append(Problem(rel, n, "не та длина строки"))
                    continue
                checked, recheck = parse_date(row[c_idx]), parse_date(row[r_idx])
                if checked is None:
                    problems.append(Problem(rel, n, f"checked не дата YYYY-MM-DD: {row[c_idx] or 'пусто'}"))
                if recheck is None:
                    problems.append(Problem(rel, n, f"recheck_after не дата YYYY-MM-DD: {row[r_idx] or 'пусто'}"))
                if checked is None or recheck is None:
                    continue
                if checked > today:
                    problems.append(Problem(rel, n, "checked позже сегодняшней даты"))
                if recheck <= checked:
                    problems.append(Problem(rel, n, "recheck_after не позже checked"))
                facts.append(Fact(rel, n, row[id_idx], checked, recheck))
    return facts, problems


def expired(facts: List[Fact], today: datetime.date) -> List[Fact]:
    return sorted((f for f in facts if f.recheck_after < today), key=lambda f: (f.recheck_after, f.file, f.line))


def report_lines(refs: Path, today: datetime.date) -> List[str]:
    facts, problems = scan(refs, today)
    stale = expired(facts, today)
    if stale:
        out = [f"Устаревшие факты (recheck_after раньше {today.isoformat()}): {len(stale)}"]
        out += [f"  {f.file} {f.id}  recheck_after {f.recheck_after.isoformat()}, checked {f.checked.isoformat()}"
                for f in stale]
    else:
        out = [f"Устаревших фактов нет на {today.isoformat()}."]
    if problems:
        out.append(f"Нарушения формата ({len(problems)}):")
        out += [f"  {p.file}" + (f":{p.line}" if p.line else "") + f" — {p.text}" for p in problems]
    return out


def iso_date(text: str) -> datetime.date:
    date = parse_date(text)
    if date is None:
        raise argparse.ArgumentTypeError(f"не дата YYYY-MM-DD: {text}")
    return date


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Facts of /mobile-app references past their recheck_after, read-only.")
    ap.add_argument("--refs", type=Path, default=REFS, help="references directory; default: the skill's own")
    ap.add_argument("--today", type=iso_date, help="date staleness is measured from; default: local today")
    args = ap.parse_args(argv)
    if not args.refs.is_dir():
        ap.error(f"--refs не каталог: {args.refs}")
    print("\n".join(report_lines(args.refs, args.today or datetime.date.today())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
