#!/usr/bin/env python3
"""freshness — facts of the /product-baseline references whose `recheck_after` has passed, read-only.

Rule and offsets: ../references/contract.md §Freshness. Output format: ../references/contract.md §Script output, pinned by
../tests/test_freshness.py.

Usage: freshness.py [--refs DIR] [--today YYYY-MM-DD]
Exit codes: 0 output printed, format problems included · 2 usage error.
"""
import argparse
import datetime
import sys
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import baseline_md as md  # noqa: E402  (sibling module of this skill)

REFS = Path(__file__).resolve().parents[1] / "references"
# Months after `checked` a fact of each file may be stated without a recheck.
LIMITS = {"law.md": 6, "vendors.md": 3, "benchmarks.md": 12}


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


def scan(refs: Path, today: datetime.date) -> Tuple[List[Fact], List[Problem]]:
    facts: List[Fact] = []
    problems: List[Problem] = []
    for name, months in LIMITS.items():
        path = refs / name
        if not path.is_file():
            problems.append(Problem(name, 0, "файла нет"))
            continue
        for table in md.tables(md.read(path)):
            header = table.header
            if "checked" not in header or "recheck_after" not in header or "id" not in header:
                problems.append(Problem(name, table.line, "таблица без колонок id, checked и recheck_after"))
                continue
            c_idx, r_idx, id_idx = header.index("checked"), header.index("recheck_after"), header.index("id")
            for n, row in table.rows:
                if len(row) != len(header):
                    problems.append(Problem(name, n, "не та длина строки"))
                    continue
                checked, recheck = md.parse_date(row[c_idx]), md.parse_date(row[r_idx])
                if checked is None:
                    problems.append(Problem(name, n, f"checked не дата YYYY-MM-DD: {row[c_idx] or 'пусто'}"))
                if recheck is None:
                    problems.append(Problem(name, n, f"recheck_after не дата YYYY-MM-DD: {row[r_idx] or 'пусто'}"))
                if checked is None or recheck is None:
                    continue
                if checked > today:
                    problems.append(Problem(name, n, "checked позже сегодняшней даты"))
                if recheck <= checked:
                    problems.append(Problem(name, n, "recheck_after не позже checked"))
                elif recheck > md.add_months(checked, months):
                    problems.append(Problem(name, n, f"recheck_after позже checked + {months} мес."))
                facts.append(Fact(name, n, row[id_idx], checked, recheck))
    return facts, problems


def expired(facts: List[Fact], today: datetime.date) -> List[Fact]:
    return sorted((f for f in facts if f.recheck_after < today), key=lambda f: (f.recheck_after, f.file, f.line))


def stale_index(refs: Path, today: datetime.date) -> Dict[str, Fact]:
    """`law:<id>`-style reference → stale fact, for the scripts that mark plan rows."""
    facts, _ = scan(refs, today)
    return {f"{f.file[:-3]}:{f.id}": f for f in expired(facts, today)}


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
    date = md.parse_date(text)
    if date is None:
        raise argparse.ArgumentTypeError(f"не дата YYYY-MM-DD: {text}")
    return date


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Facts of /product-baseline references past their recheck_after.")
    ap.add_argument("--refs", type=Path, default=REFS, help="references directory; default: the skill's own")
    ap.add_argument("--today", type=iso_date, help="date staleness is measured from; default: local today")
    args = ap.parse_args(argv)
    if not args.refs.is_dir():
        ap.error(f"--refs не каталог: {args.refs}")
    print("\n".join(report_lines(args.refs, args.today or datetime.date.today())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
