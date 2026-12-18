"""domain_file — the one reader of docs/seo/domain.md: its schema and the checks status reports.

The schema: ../references/contract.md §Domain file; the table grammar lives in md_tables. A finding is
(line, field, reason); line 0 is the whole file. The module prints and writes nothing, so status and later
modes share it.
"""
import datetime
import os
import re
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

import md_tables
from md_tables import Row, split_cells  # noqa: F401 — part of this module's API since package 006

DomainFile = md_tables.TableFile

SECTIONS = {
    "Geography": ("geo", "location", "lat", "lng", "source"),
    "Languages": ("lang", "source"),
    "Offer seeds": ("seed", "lang", "service", "source"),
    "Project constraints": ("constraint", "source"),
}

GEO = re.compile(r"[a-z0-9]+(?:_[a-z0-9]+)*")
LANG = re.compile(r"[a-z]{2}")
ADR_REF = re.compile(r"ADR-(\d{1,4})")
ADR_FILE = re.compile(r"adr-(\d+)-")
DEGREES = re.compile(r"-?\d{1,3}(?:\.\d+)?")
COORDINATES = {"lat": (90.0, "не широта"), "lng": (180.0, "не долгота")}


def parse(text: str) -> DomainFile:
    return md_tables.parse(text, SECTIONS)


def langs(domain: DomainFile) -> Set[str]:
    """Tracked languages: valid `Languages` rows only."""
    return {r.cells["lang"] for r in domain.valid_rows("Languages")}


def geographies(domain: DomainFile) -> Dict[str, Tuple[float, float]]:
    """geo → (lat, lng) of valid `Geography` rows; call after check(), which invalidates bad coordinates."""
    return {r.cells["geo"]: (float(r.cells["lat"]), float(r.cells["lng"])) for r in domain.valid_rows("Geography")}


def _degrees(text: str, limit: float) -> bool:
    return bool(DEGREES.fullmatch(text)) and abs(float(text)) <= limit


def check(domain: DomainFile, root: Path, today: datetime.date):
    adrs = adr_numbers(root)
    langs = {r.cells["lang"] for r in _rows(domain, "Languages") if r.cells.get("lang")}
    for name, required in SECTIONS.items():
        seen: Set[Tuple[str, ...]] = set()
        for row in _rows(domain, name):
            v = row.cells
            for col in required:
                if not v.get(col):
                    domain.add(row.line, col, "пусто", row)
            if name == "Geography" and v.get("geo"):
                if not GEO.fullmatch(v["geo"]):
                    domain.add(row.line, "geo", "не slug географии", row)
                _unique(domain, row, seen, "geo", (v["geo"],))
            if name == "Geography":
                for col, (limit, reason) in COORDINATES.items():
                    if v.get(col) and not _degrees(v[col], limit):
                        domain.add(row.line, col, reason, row)
            if name in ("Languages", "Offer seeds") and v.get("lang") and not LANG.fullmatch(v["lang"]):
                domain.add(row.line, "lang", "не код ISO 639-1", row)
            if name == "Languages" and v.get("lang"):
                _unique(domain, row, seen, "lang", (v["lang"],))
            if name == "Offer seeds" and v.get("lang"):
                if v["lang"] not in langs:
                    domain.add(row.line, "lang", "нет в Languages", row)
                if v.get("seed"):
                    _unique(domain, row, seen, "seed", (v["seed"], v["lang"]))
            if v.get("source"):
                reason = source_problem(v["source"], root, today, adrs)
                if reason:
                    domain.add(row.line, "source", reason, row)


def _rows(domain: DomainFile, name: str) -> List[Row]:
    section = domain.sections.get(name)
    return [r for r in section.rows if r.valid] if section else []


def _unique(domain: DomainFile, row: Row, seen: Set[Tuple[str, ...]], field: str, key: Tuple[str, ...]):
    if key in seen:
        domain.add(row.line, field, "повтор", row)
    seen.add(key)


def source_problem(source: str, root: Path, today: datetime.date, adrs: Set[int]) -> Optional[str]:
    """None for a valid source; otherwise the reason, worded as status prints it."""
    if source.split()[0] == "manual":
        parts = source.split()
        date = None
        if len(parts) == 2:
            try:
                date = datetime.date.fromisoformat(parts[1])
            except ValueError:
                date = None
        if date is None:
            return "manual без валидной даты"
        return "дата в будущем" if date > today else None
    m = ADR_REF.fullmatch(source)
    if m:
        n = int(m.group(1))
        return None if n in adrs else f"ADR-{n:03d} нет в docs/adr/"
    path = source.split("#", 1)[0].strip()
    norm = os.path.normpath(path) if path else ""
    # Lexical check, not resolve(): a symlink inside the project to a shared directory is still a project path.
    if os.path.isabs(path) or norm == ".." or norm.startswith("../"):
        return f"вне проекта: {path}"
    if not path or not (root / path).exists():
        return f"нет в проекте: {path}"
    return None


def adr_numbers(root: Path) -> Set[int]:
    adr_dir = root / "docs" / "adr"
    if not adr_dir.is_dir():
        return set()
    found = set()
    for p in adr_dir.glob("adr-*.md"):
        m = ADR_FILE.match(p.name)
        if m:
            found.add(int(m.group(1)))
    return found
