#!/usr/bin/env python3
"""product_baseline_status — the `status` mode of /product-baseline: profile and plan of a product, read-only.

Layout and file grammar: ../references/contract.md. Output format: ../references/contract.md §Script output, pinned by
../tests/test_status.py.

Usage: product_baseline_status.py [--root DIR] [--refs DIR] [--today YYYY-MM-DD]
Exit codes: 0 output printed, violations included · 2 usage error.
"""
import argparse
import datetime
import subprocess
import sys
from pathlib import Path
from typing import List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
import baseline_md as md  # noqa: E402
import freshness  # noqa: E402
import kickoff_plan as kp  # noqa: E402

REFS = Path(__file__).resolve().parents[1] / "references"
DIR = "docs/product-baseline"
GIT_TIMEOUT = 10
STATUSES = ("planned", "done", "n/a")
OWNERS = ("backend", "client", "ops", "author")
NEIGHBOUR_PREFIXES = ("/mobile-app", "/landing")
FRESHNESS_CMD = "python3 ~/.claude/skills/product-baseline/scripts/freshness.py"
NO_PROFILE = (f"Профиля нет в {DIR}/. У продукта, разделённого на репо, профиль живёт в backend-репо.")


def project_root(cwd: Path) -> Path:
    try:
        out = subprocess.run(["git", "-C", str(cwd), "rev-parse", "--show-toplevel"], capture_output=True,
                             text=True, timeout=GIT_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired):
        return cwd
    return Path(out.stdout.strip()) if out.returncode == 0 and out.stdout.strip() else cwd


def valid_owner(owner: str) -> bool:
    return owner in OWNERS or any(owner == p or owner.startswith(p + " ") for p in NEIGHBOUR_PREFIXES)


def report_lines(root: Path, refs: Path, today: datetime.date) -> List[str]:
    flags, items = kp.load_checklist(refs)
    known_flags = set(flags)
    item_by_id = {i.id: i for i in items}
    profile_path, plan_path = root / DIR / "profile.md", root / DIR / "plan.md"
    out: List[str] = []
    violations: List[str] = []
    open_questions: List[str] = []

    if not profile_path.is_file():
        out.append(NO_PROFILE)
        profile = None
    else:
        profile = kp.load_profile(profile_path)
        have = set()
        for n, flag, raw in profile.rows:
            have.add(flag)
            if flag not in known_flags:
                violations.append(f"profile.md:{n} — флага «{flag}» нет в checklist §Profile questions")
            elif raw not in md.ANSWERS:
                violations.append(f"profile.md:{n} — ответ «{raw}» у «{flag}» не из yes, no, unknown")
            elif raw == "unknown":
                open_questions.append(f"profile.md:{n} — {flag}")
        violations += [f"profile.md — нет ответа на «{flag}»" for flag in flags if flag not in have]
        date = profile.date.isoformat() if profile.date else "без даты"
        out.append(f"Профиль: {DIR}/profile.md от {date} (unknown: {len(open_questions)})")

    rows = kp.load_plan(plan_path) if plan_path.is_file() else []
    retired: List[str] = []
    neighbours = {p: 0 for p in NEIGHBOUR_PREFIXES}
    if plan_path.is_file():
        out.append(f"План: {DIR}/plan.md — {len(rows)} пунктов")
        for stage in list(kp.STAGES) + sorted({r.stage for r in rows if r.stage not in kp.STAGES}):
            part = [r for r in rows if r.stage == stage]
            if part:
                counts = ", ".join(f"{s} {sum(1 for r in part if r.status == s)}" for s in STATUSES
                                   if any(r.status == s for r in part))
                out.append(f"  {stage}: {counts}" if counts else f"  {stage}: —")
        for r in rows:
            item = item_by_id.get(r.id)
            if item is None:
                violations.append(f"plan.md:{r.line} — id {r.id} нет в checklist")
            elif item.stage == "retired":
                retired.append(f"plan.md:{r.line} — {r.id} выведен: {item.check}")
            if not valid_owner(r.owner):
                violations.append(f"plan.md:{r.line} — owner «{r.owner}» не из backend, client, ops, author, "
                                  "/mobile-app …, /landing …")
            if r.status not in STATUSES:
                violations.append(f"plan.md:{r.line} — статус «{r.status}» не из planned, done, n/a")
            elif r.status == "n/a" and not r.note.strip():
                violations.append(f"plan.md:{r.line} — n/a без причины")
            for p in NEIGHBOUR_PREFIXES:
                if r.owner == p or r.owner.startswith(p + " "):
                    neighbours[p] += 1
    elif profile is not None:
        out.append(f"Плана нет: {DIR}/plan.md")

    if violations:
        out.append(f"Нарушения ({len(violations)}):")
        out += [f"  {v}" for v in violations]
    if open_questions:
        out.append(f"Открытые вопросы профиля ({len(open_questions)}):")
        out += [f"  {q}" for q in open_questions]
    if retired:
        out.append(f"Выведенные пункты в плане ({len(retired)}):")
        out += [f"  {r}" for r in retired]
    handed = [f"{p} {c}" for p, c in neighbours.items() if c]
    if handed:
        out.append("Отдано соседям: " + ", ".join(handed))
    facts, _ = freshness.scan(refs, today)
    stale = freshness.expired(facts, today)
    if stale:
        out.append(f"Устаревшие факты базы знаний: {len(stale)} — {FRESHNESS_CMD}")

    if profile is None or not plan_path.is_file():
        nxt = "/product-baseline kickoff"
    elif violations:
        nxt = "исправь нарушения в plan.md / profile.md"
    else:
        nxt = "/product-baseline audit — после его пакета; сейчас план ведётся вручную"
    out.append(f"Дальше: {nxt}")
    return out


def iso_date(text: str) -> datetime.date:
    date = md.parse_date(text)
    if date is None:
        raise argparse.ArgumentTypeError(f"не дата YYYY-MM-DD: {text}")
    return date


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Profile and plan of a product under /product-baseline, read-only.")
    ap.add_argument("--root", type=Path, help="project root; default: git top level of the current directory")
    ap.add_argument("--refs", type=Path, default=REFS)
    ap.add_argument("--today", type=iso_date)
    args = ap.parse_args(argv)
    root = args.root or project_root(Path.cwd())
    if not root.is_dir():
        ap.error(f"--root не каталог: {root}")
    if not (args.refs / "checklist.md").is_file():
        ap.error(f"нет checklist.md в {args.refs}")
    print("\n".join(report_lines(root, args.refs, args.today or datetime.date.today())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
