#!/usr/bin/env python3
"""device_split — the device-share shift of /landing severity, from the `ga4` export of one page. Reads, never writes.

Rule: ../references/checklist.md §Device shift. Export path: ../references/contract.md §Layout; its columns: COLUMNS.
The decision compares integer session counts, so a share that rounds to 0.5 still shifts on the side it really is.

Usage: device_split.py CSV [--lang LANG]
Exit codes: 0 result printed, a zero shift included · 2 usage error · 3 the file does not parse.
"""
import argparse
import csv
import datetime
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

COLUMNS = ("source", "fetched_at", "access", "period_start", "period_end", "lang", "page_path", "device_category",
           "sessions", "key_events")
MIN_SESSIONS = 100
PERIOD_DAYS = 28
SHARED = ("mobile", "desktop", "tablet")
NO_DATA = "нет данных по странице"


class Unparsed(Exception):
    pass


def read_rows(path: Path) -> List[Dict[str, Optional[str]]]:
    try:
        with path.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            if reader.fieldnames is None:
                raise Unparsed("пустой файл без строки заголовка")
            missing = [c for c in COLUMNS if c not in reader.fieldnames]
            if missing:
                raise Unparsed("нет колонки " + ", ".join(missing))
            return list(reader)
    except UnicodeDecodeError:
        raise Unparsed("не UTF-8")
    except csv.Error as e:
        raise Unparsed(f"не CSV: {e}")
    except OSError as e:
        raise Unparsed(f"нечитаем: {e.strerror or e}")


def period_of(rows: List[Dict[str, Optional[str]]]) -> Tuple[str, str, str]:
    """(period_start, period_end, access) shared by every row."""
    accesses = {r["access"] for r in rows}
    if len(accesses) > 1:
        raise Unparsed("в строках разные access")
    periods = {(r["period_start"], r["period_end"]) for r in rows}
    if len(periods) > 1:
        raise Unparsed("в строках разные периоды")
    start, end = next(iter(periods))
    try:
        days = (datetime.date.fromisoformat(end or "") - datetime.date.fromisoformat(start or "")).days + 1
    except ValueError:
        raise Unparsed(f"период не из дат YYYY-MM-DD: {start} … {end}")
    if days != PERIOD_DAYS:
        raise Unparsed(f"период {days} дн., а не {PERIOD_DAYS}")
    for n, r in enumerate(rows, 2):
        if not re.fullmatch(r"\d+", r["sessions"] or ""):
            raise Unparsed(f"строка {n}: sessions не целое ≥ 0: {r['sessions']}")
    return start, end, accesses.pop()


def split(rows: List[Dict[str, Optional[str]]], lang: Optional[str]) -> dict:
    start, end, access = period_of(rows) if rows else (None, None, None)
    sessions: Dict[str, int] = {}
    for r in rows:
        if lang is None or r["lang"] == lang:
            device = (r["device_category"] or "").strip().lower()
            sessions[device] = sessions.get(device, 0) + int(r["sessions"])
    total = sum(sessions.values())
    share = {d: round(sessions.get(d, 0) / total, 2) if total else 0.0 for d in SHARED}
    shift_390 = shift_1440 = 0
    if not sessions:
        reason = NO_DATA
    elif total < MIN_SESSIONS:
        reason = f"ниже {MIN_SESSIONS} сессий ({total})"
    else:
        reason = ""
        shift_390 = 1 if sessions.get("mobile", 0) * 2 > total else 0
        shift_1440 = -1 if sessions.get("desktop", 0) * 2 < total else 0
    return {"period_start": start, "period_end": end, "access": access, "sessions": total, "share": share,
            "shift_390": shift_390, "shift_1440": shift_1440, "reason": reason}


def lang_code(text: str) -> str:
    if not re.fullmatch(r"[a-z]{2}", text):
        raise argparse.ArgumentTypeError(f"не код языка [a-z]{{2}}: {text}")
    return text


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Severity shift by device share from one page's ga4 export.")
    ap.add_argument("csv", type=Path, help="docs/_local/landing/ga4/YYYY-MM-DD-<page>.csv")
    ap.add_argument("--lang", type=lang_code, help="count only this language version; default: all versions")
    args = ap.parse_args(argv)
    if not args.csv.is_file():
        ap.error(f"нет файла: {args.csv}")
    try:
        result = split(read_rows(args.csv), args.lang)
    except Unparsed as e:
        print(f"остановка: {args.csv} не разбирается — {e}", file=sys.stderr)
        return 3
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
