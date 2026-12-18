"""catalog — the one reader of the /seo rule catalog (references/checklist.md) and source registry (references/sources.md).

Their form is stated in ../references/checklist.md and ../references/sources.md themselves; the table grammar lives in
md_tables. A finding is (file, line, id, field, reason); line 0 is the whole file. The module prints nothing.
"""
import datetime
import re
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

import audit_measures
import md_tables

CHECKLIST = "references/checklist.md"
SOURCES = "references/sources.md"
CHECKLIST_SECTIONS = {
    "Rules": ("id", "group", "check", "measure", "threshold", "impact", "evidence", "sources", "action", "remeasure"),
    "Anchor stop-list": ("lang", "anchor", "source"),
}
SOURCE_SECTIONS = {"Sources": ("id", "author", "title", "published", "url", "read", "class", "supports", "note")}

GROUPS = ("internal-links", "link-preview")
IMPACTS = ("low", "medium", "high")
CLASSES = audit_measures.CLASSES
SOURCE_CLASSES = audit_measures.SOURCE_CLASSES
CEILING = {"A": "high", "B": "high", "C": "medium", "D": "low", "E": "low"}
NEEDS_REMEASURE = "CDE"
NO_THRESHOLD = ("—", "Anchor stop-list")
SKILL_SOURCE = "skill"

RULE_ID = re.compile(r"([a-z0-9]+(?:-[a-z0-9]+)*)\.([1-9]\d*)")
SOURCE_ID = re.compile(r"[A-Z0-9]+(?:-[A-Z0-9]+)*")
LANG = re.compile(r"[a-z]{2}")
PUBLISHED = re.compile(r"\d{4}-\d{2}-\d{2}|\d{4}-\d{2}|unknown")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")

Finding = Tuple[str, int, str, Optional[str], str]


class Rule:
    def __init__(self, cells: Dict[str, str]):
        self.cells = cells

    def source_refs(self) -> List[Tuple[str, bool]]:
        """(source id, contradicts) per entry of `sources`."""
        refs = []
        for token in (self.cells.get("sources") or "").split(","):
            token = token.strip()
            if token:
                refs.append((token.lstrip("!").strip(), token.startswith("!")))
        return refs


class Catalog:
    def __init__(self, root: Path):
        self.root = root
        self.findings: List[Finding] = []
        self.checklist: Optional[md_tables.TableFile] = None
        self.registry: Optional[md_tables.TableFile] = None
        self.sources: Dict[str, Dict[str, str]] = {}

    def add(self, rel: str, line: int, ident: str, field: Optional[str], reason: str):
        self.findings.append((rel, line, ident, field, reason))


def load(skill: Path) -> Catalog:
    cat = Catalog(skill / "references")
    cat.checklist = _parse(cat, CHECKLIST, CHECKLIST_SECTIONS, skill)
    cat.registry = _parse(cat, SOURCES, SOURCE_SECTIONS, skill)
    if cat.registry is not None:
        for row in cat.registry.valid_rows("Sources"):
            cat.sources.setdefault(row.cells.get("id", ""), row.cells)
    return cat


def _parse(cat: Catalog, rel: str, schema, skill: Path) -> Optional[md_tables.TableFile]:
    try:
        text = (skill / rel).read_text(encoding="utf-8")
    except OSError as e:
        cat.add(rel, 0, "", None, f"нечитаем: {e.strerror or e}")
        return None
    table = md_tables.parse(text, schema)
    for line, field, reason in table.findings:
        cat.add(rel, line, "", field, reason)
    return table


def check(cat: Catalog, today: datetime.date):
    if cat.registry is not None:
        _check_sources(cat, today)
    if cat.checklist is not None:
        _check_rules(cat)
        _check_stop_list(cat)


def _check_sources(cat: Catalog, today: datetime.date):
    seen: Set[str] = set()
    for row in cat.registry.valid_rows("Sources"):
        v, ident = row.cells, row.cells.get("id", "")
        add = lambda field, reason: cat.add(SOURCES, row.line, ident, field, reason)  # noqa: E731
        for col in SOURCE_SECTIONS["Sources"]:
            if not v.get(col):
                add(col, "пусто")
        if ident and not SOURCE_ID.fullmatch(ident):
            add("id", "не id источника")
        if ident in seen:
            add("id", "повтор")
        seen.add(ident)
        if v.get("published") and not PUBLISHED.fullmatch(v["published"]):
            add("published", "не дата публикации")
        if v.get("url") and not v["url"].startswith("https://"):
            add("url", "не адрес https")
        if v.get("read"):
            read = _date(v["read"])
            if read is None:
                add("read", "не дата")
            elif read > today:
                add("read", "дата чтения в будущем")
        if v.get("class") and v["class"] not in SOURCE_CLASSES:
            add("class", "не класс A–D")
        if v.get("note") and not (cat.root / v["note"]).is_file():
            add("note", f"нет заметки {v['note']}")


def _check_rules(cat: Catalog):
    seen: Set[str] = set()
    numbers: Dict[str, List[Tuple[int, md_tables.Row]]] = {}
    for row in cat.checklist.valid_rows("Rules"):
        v, ident = row.cells, row.cells.get("id", "")
        add = lambda field, reason: cat.add(CHECKLIST, row.line, ident, field, reason)  # noqa: E731
        for col in ("id", "group", "check", "measure", "threshold", "impact", "evidence", "action"):
            if not v.get(col):
                add(col, "пусто")
        m = RULE_ID.fullmatch(ident)
        if ident and not m:
            add("id", "не id правила")
        if ident in seen:
            add("id", "повтор")
        elif m:
            numbers.setdefault(m.group(1), []).append((int(m.group(2)), row))
        seen.add(ident)
        group = v.get("group", "")
        if group and group not in GROUPS:
            add("group", "не из словаря групп")
        if m and group and m.group(1) != group:
            add("id", "id не из группы")
        if v.get("measure") and v["measure"] not in audit_measures.MEASURES:
            add("measure", f"нет функции замера {v['measure']}")
        threshold = v.get("threshold", "")
        if threshold and threshold not in NO_THRESHOLD and threshold not in audit_measures.THRESHOLDS:
            add("threshold", f"нет константы {threshold}")
        if v.get("impact") and v["impact"] not in IMPACTS:
            add("impact", "не из словаря impact")
        evidence = v.get("evidence", "")
        if evidence and evidence not in CLASSES:
            add("evidence", "не класс A–E")
        rule = Rule(v)
        for sid, _ in rule.source_refs():
            if sid not in cat.sources:
                add("sources", f"нет источника {sid}")
        if evidence in CLASSES:
            expected = strongest(rule, cat.sources)
            if expected == "E" and evidence != "E":
                add("sources", "нет поддерживающего источника")
            elif expected != evidence:
                add("evidence", f"класс {evidence}, источники дают {expected}")
            if evidence in NEEDS_REMEASURE and not v.get("remeasure"):
                add("remeasure", f"нет remeasure у класса {evidence}")
    for entries in numbers.values():
        for rank, (number, row) in enumerate(sorted(entries, key=lambda e: e[0]), 1):
            if number != rank:
                cat.add(CHECKLIST, row.line, row.cells["id"], "id", "номер не подряд")
                break


def _check_stop_list(cat: Catalog):
    seen: Set[Tuple[str, str]] = set()
    for row in cat.checklist.valid_rows("Anchor stop-list"):
        v = row.cells
        lang, anchor = v.get("lang", ""), audit_measures.normalize_anchor(v.get("anchor", ""))
        ident = f"{lang} «{anchor}»"
        add = lambda field, reason: cat.add(CHECKLIST, row.line, ident, field, reason)  # noqa: E731
        for col in CHECKLIST_SECTIONS["Anchor stop-list"]:
            if not v.get(col):
                add(col, "пусто")
        if lang and not LANG.fullmatch(lang):
            add("lang", "не код ISO 639-1")
        source = v.get("source", "")
        if source and source != SKILL_SOURCE and source not in cat.sources:
            add("source", f"нет источника {source}")
        if (lang, anchor) in seen:
            add("anchor", "повтор")
        seen.add((lang, anchor))


def strongest(rule: Rule, sources: Dict[str, Dict[str, str]]) -> str:
    """Class of the strongest supporting source; E when nothing supports the rule."""
    found = [sources[sid].get("class", "") for sid, contra in rule.source_refs() if not contra and sid in sources]
    found = [c for c in found if c in SOURCE_CLASSES]
    return min(found, key=CLASSES.index) if found else "E"


def ceiling(rule: Rule, sources: Dict[str, Dict[str, str]]) -> str:
    top = CEILING.get(rule.cells.get("evidence", ""), "low")
    if any(contra and sources.get(sid, {}).get("class") == "A" for sid, contra in rule.source_refs()):
        top = "low"
    return top


def severity(rule: Rule, sources: Dict[str, Dict[str, str]]) -> str:
    impact = rule.cells.get("impact", "low")
    return min(impact, ceiling(rule, sources), key=IMPACTS.index)


def groups(cat: Catalog) -> List[str]:
    if cat.checklist is None:
        return []
    return sorted({r.cells.get("group", "") for r in cat.checklist.valid_rows("Rules")} & set(GROUPS))


def rules(cat: Catalog, group: str) -> List[Rule]:
    if cat.checklist is None:
        return []
    found = [Rule(r.cells) for r in cat.checklist.valid_rows("Rules") if r.cells.get("group") == group]
    return sorted(found, key=lambda r: _number(r.cells.get("id", "")))


def stop_list(cat: Catalog) -> Dict[str, Set[str]]:
    lists: Dict[str, Set[str]] = {}
    if cat.checklist is not None:
        for row in cat.checklist.valid_rows("Anchor stop-list"):
            anchor = audit_measures.normalize_anchor(row.cells.get("anchor", ""))
            if row.cells.get("lang") and anchor:
                lists.setdefault(row.cells["lang"], set()).add(anchor)
    return lists


def format_finding(f: Finding) -> str:
    rel, line, ident, field, reason = f
    head = rel + (f":{line}" if line else "") + "".join(f" {p}" for p in (ident, field) if p)
    return f"{head} — {reason}"


def _number(ident: str) -> int:
    m = RULE_ID.fullmatch(ident)
    return int(m.group(2)) if m else 0


def _date(text: str) -> Optional[datetime.date]:
    if not DATE.fullmatch(text):
        return None
    try:
        return datetime.date.fromisoformat(text)
    except ValueError:
        return None
