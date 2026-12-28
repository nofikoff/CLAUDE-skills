#!/usr/bin/env python3
"""kickoff_plan — the plan of one product from its profile, merged with an existing plan; prints, never writes.

Selection and merge rules: ../references/contract.md §Profile; formats: §Knowledge files and §Script output there, pinned by
../tests/test_kickoff.py. The model writes the printed plan with Write, so the Edit/Write hooks see it.

Usage: kickoff_plan.py --profile FILE [--plan FILE] [--off DATE IDS REASON]... [--refs DIR] [--today YYYY-MM-DD]
Exit codes: 0 plan printed, profile and plan problems on stderr · 2 usage error.
"""
import argparse
import datetime
import re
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
NOTE_SEP = "; "
GONE_NOTE = re.compile(r"не применимо по профилю \d{4}-\d{2}-\d{2}")
# Whole parts of a note that this script writes; a merge replaces them, and every other part is the author's.
OWN_NOTE = re.compile(r"условие не выяснено: [a-z-]+(?:, [a-z-]+)*"
                      r"|факт устарел: [a-z]+\.md:[^\s,]+, checked \d{4}-\d{2}-\d{2}"
                      r"|" + GONE_NOTE.pattern)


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


def plan_problems(path: Path) -> List[str]:
    """Rows load_plan cannot read: the merge would print them anew, without their status and note."""
    return [f"план: {path.name}:{n} — не та длина строки, её статус и примечание не прочитаны"
            for table in md.tables(md.read(path)) if table.header[:1] == ["id"] and "status" in table.header
            for n, row in table.rows if len(row) != len(table.header)]


def join_notes(*notes: str) -> str:
    return NOTE_SEP.join(n for n in notes if n)


def author_note(note: str) -> str:
    return NOTE_SEP.join(p for p in note.split(NOTE_SEP) if not OWN_NOTE.fullmatch(p))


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
          today: datetime.date, off: Dict[str, str]) -> List[Row]:
    """`off`: item id → reason of the author's standing decision that switches the item off."""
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
        auto = NOTE_SEP.join(auto_notes(item, profile.answers, stale))
        decision = off.get(item.id)
        if old is None:
            if value is False:
                continue
            status, note = ("n/a", decision) if decision else ("planned", auto)
            out.append(Row(item.id, item.check, item.owner, status, note, item.stage, 0))
            continue
        status, kept = old.status, author_note(old.note)
        # The first date stays, so a repeated kickoff does not touch a row that was already out.
        said = next((p for p in old.note.split(NOTE_SEP) if GONE_NOTE.fullmatch(p)), None)
        gone = f"не применимо по профилю {stamp}"
        if status == "n/a":
            note = join_notes(old.note, gone) if value is False and not said else old.note
        elif value is False:
            note = join_notes(kept, gone if status == "planned" else said or gone)
            status = "n/a" if status == "planned" else status
        elif status == "planned" and decision:
            status, note = "n/a", kept if decision in kept else join_notes(kept, decision)
        else:
            note = join_notes(auto, kept)
        out.append(old._replace(check=item.check, status=status, note=note, stage=item.stage))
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
    unresolved = sum(1 for r in rows if r.status != "n/a" and "условие не выяснено" in r.note)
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


def decisions(values: List[List[str]], items: List[Item]) -> Dict[str, str]:
    """--off values → item id: note. ValueError on a bad value: a mistyped id would leave its item open unnoticed."""
    active = {i.id for i in items if i.stage in STAGES}
    out: Dict[str, str] = {}
    for date, ids, reason in values:
        if md.parse_date(date) is None:
            raise ValueError(f"не дата YYYY-MM-DD: {date}")
        if not reason.strip():
            raise ValueError("нет причины решения")
        wanted = [i.strip() for i in ids.split(",") if i.strip()]
        unknown = [i for i in wanted if i not in active]
        if unknown or not wanted:
            raise ValueError("нет среди действующих пунктов checklist: " + (", ".join(unknown) or "пустой список"))
        out.update({i: f"решение автора {date}: {' '.join(reason.split())}" for i in wanted})
    return out


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Plan of one product from its profile; prints, never writes.")
    ap.add_argument("--profile", type=Path, required=True)
    ap.add_argument("--plan", type=Path, help="existing plan to merge with")
    ap.add_argument("--off", nargs=3, action="append", default=[], metavar=("DATE", "IDS", "REASON"),
                    help="items a standing decision of the author switches off: its date, item ids through a comma, "
                         "its reason; repeatable")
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
    try:
        off = decisions(args.off, items)
    except ValueError as e:
        ap.error(f"--off: {e}")
    profile = load_profile(args.profile)
    for problem in profile_problems(flags, profile) + (plan_problems(args.plan) if args.plan else []):
        print(problem, file=sys.stderr)
    existing = load_plan(args.plan) if args.plan else []
    rows = build(items, profile, existing, freshness.stale_index(args.refs, today), today, off)
    print("\n".join(render(rows, profile, today) + [""] + summary(rows, profile)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
