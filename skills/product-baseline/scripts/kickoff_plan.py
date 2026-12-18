#!/usr/bin/env python3
"""kickoff_plan — the plan of one product from its profile, merged with an existing plan; prints, never writes.

Selection and merge rules: ../references/contract.md §Profile; formats: §Knowledge files and §Script output there, pinned by
../tests/test_kickoff.py. The model writes the printed plan with Write, so the Edit/Write hooks see it.

Usage: kickoff_plan.py --profile FILE [--plan FILE] [--refs DIR] [--today YYYY-MM-DD]
Exit codes: 0 plan printed, profile problems on stderr · 2 usage error.
"""
import argparse
import datetime
import sys
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import baseline_md as md  # noqa: E402
import freshness  # noqa: E402

REFS = Path(__file__).resolve().parents[1] / "references"
STAGES = ("foundation", "launch", "growth")
CHECKLIST_REF = "~/.claude/skills/product-baseline/references/checklist.md"
FACT_PREFIXES = ("law:", "vendors:", "benchmarks:")
NEIGHBOURS = (("mobile", "/mobile-app"), ("landing", "/landing audit <page>"))


class Item(NamedTuple):
    id: str
    block: str
    check: str
    applies: str
    stage: str
    owner: str
    sources: List[str]


class Row(NamedTuple):
    id: str
    check: str
    owner: str
    status: str
    note: str
    stage: str
    line: int


class Profile(NamedTuple):
    date: Optional[datetime.date]
    answers: Dict[str, Optional[bool]]
    rows: List[Tuple[int, str, str]]  # (line, flag, raw answer)


def load_checklist(refs: Path) -> Tuple[List[str], List[Item]]:
    """(profile flags in order, items in checklist order)."""
    flags: List[str] = []
    items: List[Item] = []
    for table in md.tables(md.read(refs / "checklist.md")):
        if table.header[:2] == ["flag", "question"]:
            flags += [r["flag"] for _, r in md.records(table)]
        elif table.header[:1] == ["id"] and "applies" in table.header:
            for _, r in md.records(table):
                items.append(Item(r["id"], table.section, r["check"], r["applies"], r["stage"], r["owner"],
                                  [s.strip() for s in r["sources"].split(",") if s.strip()]))
    return flags, items


def load_profile(path: Path) -> Profile:
    text = md.read(path)
    date = None
    for line in text.splitlines():
        if line.startswith("**Date:**"):
            date = md.parse_date(line[len("**Date:**"):].strip())
            break
    answers: Dict[str, Optional[bool]] = {}
    rows: List[Tuple[int, str, str]] = []
    for table in md.tables(text):
        if table.header[:2] == ["flag", "answer"]:
            for n, r in md.records(table):
                rows.append((n, r["flag"], r["answer"]))
                answers[r["flag"]] = md.answer_value(r["answer"])
    return Profile(date, answers, rows)


def load_plan(path: Path) -> List[Row]:
    out: List[Row] = []
    for table in md.tables(md.read(path)):
        if table.header[:1] == ["id"] and "status" in table.header:
            for n, r in md.records(table):
                out.append(Row(r["id"], r.get("check", ""), r.get("owner", ""), r.get("status", ""),
                               r.get("note", ""), table.section, n))
    return out


def profile_problems(flags: List[str], profile: Profile) -> List[str]:
    known = set(flags)
    out = [f"профиль: флага «{flag}» нет в checklist §Profile questions" for _, flag, _ in profile.rows
           if flag not in known]
    out += [f"профиль: ответ «{raw}» у «{flag}» не из yes, no, unknown" for _, flag, raw in profile.rows
            if flag in known and raw not in md.ANSWERS]
    have = {flag for _, flag, _ in profile.rows}
    out += [f"профиль: нет ответа на «{flag}» — считаю unknown" for flag in flags if flag not in have]
    return out


def auto_notes(item: Item, answers: Dict[str, Optional[bool]], stale: Dict[str, freshness.Fact]) -> List[str]:
    notes = []
    parsed = md.parse_applies(item.applies) or []
    unknown = md.unknown_flags(parsed, answers)
    if unknown and md.evaluate(parsed, answers) is None:
        notes.append("условие не выяснено: " + ", ".join(unknown))
    for ref in item.sources:
        if ref.startswith(FACT_PREFIXES) and ref in stale:
            fact = stale[ref]
            notes.append(f"факт устарел: {fact.file}:{fact.id}, checked {fact.checked.isoformat()}")
    return notes


def build(items: List[Item], profile: Profile, existing: List[Row], stale: Dict[str, freshness.Fact],
          today: datetime.date) -> List[Row]:
    stamp = (profile.date or today).isoformat()
    by_id = {r.id: r for r in existing}
    out: List[Row] = []
    for item in items:
        if item.stage not in STAGES:
            continue  # retired: never selected; a plan row with its id is kept below and status names it
        parsed = md.parse_applies(item.applies)
        if parsed is None:
            continue  # grammar error: test_checklist reports it
        value = md.evaluate(parsed, profile.answers)
        old = by_id.pop(item.id, None)
        notes = auto_notes(item, profile.answers, stale)
        check = item.check
        if old is None:
            if value is False:
                continue
            out.append(Row(item.id, check, item.owner, "planned", "; ".join(notes), item.stage, 0))
            continue
        if value is False:
            gone = f"не применимо по профилю {stamp}"
            if old.status == "planned":
                out.append(old._replace(check=check, status="n/a", note=gone, stage=item.stage))
            else:
                note = old.note if gone in old.note else "; ".join(n for n in (old.note, gone) if n)
                out.append(old._replace(check=check, note=note, stage=item.stage))
            continue
        note = "; ".join(notes) if old.status == "planned" else old.note
        out.append(old._replace(check=check, note=note, stage=item.stage))
    # Rows whose id left the checklist or was retired stay where they were; status reports them.
    out += [r for r in existing if r.id in by_id]
    return out


def escape(text: str) -> str:
    return text.replace("|", "\\|")


def render(rows: List[Row], profile: Profile, today: datetime.date) -> List[str]:
    date = (profile.date or today).isoformat()
    lines = ["# Product baseline plan", "", f"**Profile:** [profile.md](profile.md) · {date}",
             f"**Checklist:** {CHECKLIST_REF}"]
    sections = list(STAGES) + sorted({r.stage for r in rows if r.stage not in STAGES})
    for stage in sections:
        part = [r for r in rows if r.stage == stage]
        if not part:
            continue
        lines += ["", f"## {stage}", "", "| id | check | owner | status | note |", "|---|---|---|---|---|"]
        lines += [f"| {r.id} | {escape(r.check)} | {escape(r.owner)} | {r.status} | {escape(r.note)} |" for r in part]
    return lines


def summary(rows: List[Row], profile: Profile) -> List[str]:
    counts = ", ".join(f"{s} {sum(1 for r in rows if r.stage == s)}" for s in STAGES)
    unresolved = sum(1 for r in rows if "условие не выяснено" in r.note)
    out = ["---", f"Пунктов: {len(rows)} ({counts}); условие не выяснено: {unresolved}"]
    named = [f"{cmd} ({flag}=yes)" for flag, cmd in NEIGHBOURS if profile.answers.get(flag) is True]
    if named:
        out.append("Соседи: " + ", ".join(named))
    return out


def iso_date(text: str) -> datetime.date:
    date = md.parse_date(text)
    if date is None:
        raise argparse.ArgumentTypeError(f"не дата YYYY-MM-DD: {text}")
    return date


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Plan of one product from its profile; prints, never writes.")
    ap.add_argument("--profile", type=Path, required=True)
    ap.add_argument("--plan", type=Path, help="existing plan to merge with")
    ap.add_argument("--refs", type=Path, default=REFS)
    ap.add_argument("--today", type=iso_date)
    args = ap.parse_args(argv)
    if not args.profile.is_file():
        ap.error(f"--profile не файл: {args.profile}")
    if args.plan is not None and not args.plan.is_file():
        ap.error(f"--plan не файл: {args.plan}")
    if not (args.refs / "checklist.md").is_file():
        ap.error(f"нет checklist.md в {args.refs}")
    today = args.today or datetime.date.today()
    flags, items = load_checklist(args.refs)
    profile = load_profile(args.profile)
    for problem in profile_problems(flags, profile):
        print(problem, file=sys.stderr)
    existing = load_plan(args.plan) if args.plan else []
    rows = build(items, profile, existing, freshness.stale_index(args.refs, today), today)
    print("\n".join(render(rows, profile, today) + [""] + summary(rows, profile)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
