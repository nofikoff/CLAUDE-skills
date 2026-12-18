"""core_file — the one reader of docs/seo/core.csv: its columns, value rules and what later modes read from it.

The schema: ../references/contract.md §Core CSV. A finding is (line, field, reason); line 0 is the whole file.
The module prints and writes nothing.
"""
import csv
import datetime
import io
import re
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

REL = "docs/seo/core.csv"
COLUMNS = ("query", "lang", "geo", "cluster", "intent", "volume", "volume_source", "volume_date", "target_url")
# Read when the header has them, never required: Keyword Planner gives a range where the volume is `unknown`.
OPTIONAL = ("volume_range",)
REQUIRED_VALUES = ("query", "lang", "geo", "cluster")
INTENTS = ("informational", "commercial", "transactional", "navigational")
COMMERCIAL = ("commercial", "transactional")

DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
GEO = re.compile(r"[a-z0-9]+(?:_[a-z0-9]+)*")
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
LANG = re.compile(r"[a-z]{2}")

Finding = Tuple[int, Optional[str], str]
Pair = Tuple[str, str]


class Core:
    def __init__(self):
        self.state = "absent"  # absent · unreadable · no_column · header_only · rows
        self.rows = 0
        self.clusters: List[str] = []
        self.findings: List[Finding] = []
        # From rows without findings only: (cluster, lang) → summed numeric volume, None when every volume is unknown.
        self.pairs: Dict[Pair, Optional[int]] = {}
        self.intents: Dict[Pair, Set[str]] = {}
        # Every data row as (line, stripped COLUMNS values), findings or not: the draft check and diff key on them.
        # The OPTIONAL columns of the header ride along; a column the header lacks has no key.
        self.records: List[Tuple[int, Dict[str, str]]] = []
        self.optional: List[str] = []

    def add(self, line: int, field: Optional[str], reason: str):
        self.findings.append((line, field, reason))


def read(root: Path) -> Core:
    path = root / REL
    if not path.is_file():
        return Core()
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except (UnicodeDecodeError, OSError) as e:
        core = Core()
        reason = "не UTF-8" if isinstance(e, UnicodeDecodeError) else (e.strerror or str(e))
        core.add(0, None, f"нечитаем: {reason}")
        core.state = "unreadable"
        return core
    return parse(text)


def parse(text: str) -> Core:
    """The rules of read() over a text — a draft from stdin before anything is written."""
    core = Core()
    if text.startswith("﻿"):
        text = text[1:]
    try:
        reader = csv.DictReader(io.StringIO(text, newline=""))
        if not reader.fieldnames:
            core.add(0, None, "нет заголовка")
            core.state = "no_column"
            return core
        reader.fieldnames = [f.strip() for f in reader.fieldnames]
        missing = [c for c in COLUMNS if c not in reader.fieldnames]
        if missing:
            for c in missing:
                core.add(0, c, "нет колонки")
            core.state = "no_column"
            return core
        core.optional = [c for c in OPTIONAL if c in reader.fieldnames]
        for row in reader:
            core.rows += 1
            _check_row(core, reader.line_num, row)
    except csv.Error as e:
        core.add(0, None, f"нечитаем: {e}")
        core.state = "unreadable"
        return core
    core.state = "rows" if core.rows else "header_only"
    return core


def _check_row(core: Core, line: int, row: Dict[str, Optional[str]]):
    before = len(core.findings)
    v = {c: (row.get(c) or "").strip() for c in COLUMNS}
    core.records.append((line, {**v, **{c: (row.get(c) or "").strip() for c in core.optional}}))
    for c in REQUIRED_VALUES:
        if not v[c]:
            core.add(line, c, "пусто")
    if v["lang"] and not LANG.fullmatch(v["lang"]):
        core.add(line, "lang", "не код ISO 639-1")
    if v["geo"] and not GEO.fullmatch(v["geo"]):
        core.add(line, "geo", "не slug географии")
    if v["cluster"]:
        if SLUG.fullmatch(v["cluster"]):
            if v["cluster"] not in core.clusters:
                core.clusters.append(v["cluster"])
        else:
            core.add(line, "cluster", "не slug")
    if v["intent"] and v["intent"] not in INTENTS:
        core.add(line, "intent", "не из словаря intent")
    volume = _volume(core, line, v)
    if len(core.findings) > before:
        return
    pair = (v["cluster"], v["lang"])
    if pair not in core.pairs:
        core.pairs[pair] = None
    if volume is not None:
        core.pairs[pair] = (core.pairs[pair] or 0) + volume
    core.intents.setdefault(pair, set()).add(v["intent"])


def _volume(core: Core, line: int, v: Dict[str, str]) -> Optional[int]:
    volume = v["volume"]
    if volume == "unknown":
        return None
    if not re.fullmatch(r"\d+", volume):
        core.add(line, "volume", "не число и не unknown")
        return None
    if not v["volume_source"]:
        core.add(line, "volume_source", "нет источника у числа")
    if not (DATE.fullmatch(v["volume_date"]) and _date(v["volume_date"])):
        core.add(line, "volume_date", "нет даты у числа")
    return int(volume)


def _date(text: str) -> Optional[datetime.date]:
    try:
        return datetime.date.fromisoformat(text)
    except ValueError:
        return None
