"""audit_file — the one reader and renderer of /seo audit files, docs/seo/audits/YYYY-MM-DD-<group>.md.

The schema: ../references/contract.md §Audit file; the table grammar lives in md_tables. A finding is
(line, field, reason); line 0 is the whole file. The module prints and writes nothing.
"""
import datetime
import re
from typing import Dict, List, Optional

import audit_measures
import md_tables

DIR = "docs/seo/audits"
NAME = re.compile(r"(\d{4}-\d{2}-\d{2})-([a-z0-9]+(?:-[a-z0-9]+)*)\.md")
NAME_RULE = "имя не по шаблону YYYY-MM-DD-<group>.md"
TITLE = re.compile(r"#\s+Audit:\s+(\S+)\s*")
DATE_LINE = re.compile(r"\*\*Date:\*\*\s+(\d{4}-\d{2}-\d{2})\s*")
DATE_SCAN_LINES = 10

SECTIONS = {
    "Scope": ("source", "snapshot", "date", "note"),
    "Findings": ("id", "rule", "severity", "evidence", "page", "detail", "measured", "action_type", "action", "sources",
                 "remeasure", "status"),
    "PageRank": ("page", "before", "after", "delta", "note"),
    "Skipped": ("rule", "reason"),
    "Sources": ("id", "title", "url", "read", "class"),
}
SCOPE_SOURCES = ("site-crawl", "site-crawl-pages", "gsc", "core", "map")
SEVERITIES = ("high", "medium", "low")
CLASSES = audit_measures.CLASSES
SOURCE_CLASSES = audit_measures.SOURCE_CLASSES
ACTION_TYPES = ("code", "content", "external")
SERVICE_LOSES = "service теряет вес"
OPEN = "open"
APPLIED = re.compile(r"applied (\d{4}-\d{2}-\d{2})")
REJECTED = re.compile(r"rejected: \S.*")
DELTA = re.compile(r"[+-]\d+%")
WEIGHT = re.compile(r"\d+(?:\.\d+)?")
SITE_PAGE = re.compile(r"https?://[a-z0-9.-]+(?::\d+)?/\S*")

AuditFile = md_tables.TableFile


class Audit:
    def __init__(self, table: AuditFile, group: Optional[str], date: Optional[str]):
        self.table, self.group, self.date = table, group, date
        self.findings = table.findings

    def valid_rows(self, name: str) -> List[md_tables.Row]:
        return self.table.valid_rows(name)

    def add(self, line: int, field: Optional[str], reason: str, row: Optional[md_tables.Row] = None):
        self.table.add(line, field, reason, row)


def parse(text: str) -> Audit:
    lines = text.splitlines()
    group = next((m.group(1) for m in (TITLE.fullmatch(l.rstrip()) for l in lines[:DATE_SCAN_LINES]) if m), None)
    date = next((m.group(1) for m in (DATE_LINE.fullmatch(l.strip()) for l in lines[:DATE_SCAN_LINES]) if m), None)
    return Audit(md_tables.parse(text, SECTIONS), group, date)


def check(a: Audit, name: str, today: datetime.date, groups: List[str]):
    m = NAME.fullmatch(name)
    name_date = _date(m.group(1)) if m else None
    if name_date is None:
        a.add(0, None, NAME_RULE)
    else:
        if m.group(2) not in groups:
            a.add(0, None, f"группа {m.group(2)} не из каталога")
    if a.group is None:
        a.add(0, "# Audit", "нет заголовка")
    elif m and a.group != m.group(2):
        a.add(0, "# Audit", "группа заголовка не совпадает с именем")
    if a.date is None:
        a.add(0, "**Date:**", "нет строки **Date:**")
    elif name_date is not None and a.date != m.group(1):
        a.add(0, "**Date:**", "дата не совпадает с именем")
    _check_scope(a)
    listed = _check_sources(a)
    _check_findings(a, a.group or (m.group(2) if m else ""), today, listed)
    _check_pagerank(a)
    for row in a.valid_rows("Skipped"):
        _required(a, row, ("rule", "reason"))


def _required(a: Audit, row: md_tables.Row, columns):
    for col in columns:
        if not row.cells.get(col):
            a.add(row.line, col, "пусто", row)


def _check_scope(a: Audit):
    for row in a.valid_rows("Scope"):
        _required(a, row, ("source", "snapshot", "date"))
        if row.cells.get("source") and row.cells["source"] not in SCOPE_SOURCES:
            a.add(row.line, "source", "не из словаря source", row)
        if row.cells.get("date") and _date(row.cells["date"]) is None:
            a.add(row.line, "date", "не дата", row)


def _check_sources(a: Audit) -> set:
    listed = set()
    for row in a.valid_rows("Sources"):
        v = row.cells
        _required(a, row, SECTIONS["Sources"])
        if v.get("url") and not v["url"].startswith("https://"):
            a.add(row.line, "url", "не адрес https", row)
        if v.get("class") and v["class"] not in SOURCE_CLASSES:
            a.add(row.line, "class", "не класс A–D", row)
        if v.get("read") and _date(v["read"]) is None:
            a.add(row.line, "read", "не дата", row)
        listed.add(v.get("id", ""))
    return listed


def _check_findings(a: Audit, group: str, today: datetime.date, listed: set):
    seen = set()
    rule_id = re.compile(rf"{re.escape(group)}\.[1-9]\d*")
    for n, row in enumerate(a.valid_rows("Findings"), 1):
        v = row.cells
        _required(a, row, ("id", "rule", "severity", "evidence", "page", "measured", "action_type", "action", "status"))
        if v.get("id") and v["id"] != str(n):
            a.add(row.line, "id", "id не подряд", row)
        if v.get("rule") and not rule_id.fullmatch(v["rule"]):
            a.add(row.line, "rule", "не правило группы файла", row)
        if v.get("severity") and v["severity"] not in SEVERITIES:
            a.add(row.line, "severity", "не из словаря severity", row)
        if v.get("evidence") and v["evidence"] not in CLASSES:
            a.add(row.line, "evidence", "не класс A–E", row)
        # A page on another host of the site is keyed by its full address (audit_measures.page_key).
        if v.get("page") and not v["page"].startswith("/") and not SITE_PAGE.fullmatch(v["page"]):
            a.add(row.line, "page", "не путь от корня", row)
        if v.get("action_type") and v["action_type"] not in ACTION_TYPES:
            a.add(row.line, "action_type", "не из словаря action_type", row)
        reason = status_problem(v.get("status", ""), today)
        if v.get("status") and reason:
            a.add(row.line, "status", reason, row)
        for sid in split_sources(v.get("sources", "")):
            if sid not in listed:
                a.add(row.line, "sources", f"нет в ## Sources: {sid}", row)
        for field in ("page", "detail", "measured", "action"):
            if audit_measures.personal(v.get(field, "")):
                a.add(row.line, field, f"персональные данные или query в {field}", row)
        key = (v.get("rule"), v.get("page"), v.get("detail", ""))
        if key in seen:
            a.add(row.line, "detail", "повтор правила, страницы и detail", row)
        seen.add(key)


def _check_pagerank(a: Audit):
    for row in a.valid_rows("PageRank"):
        v = row.cells
        _required(a, row, ("page", "before", "after", "delta"))
        for col in ("before", "after"):
            if v.get(col) and not WEIGHT.fullmatch(v[col]):
                a.add(row.line, col, "не число", row)
        if v.get("delta") and not DELTA.fullmatch(v["delta"]):
            a.add(row.line, "delta", "не процент со знаком", row)
        if v.get("note") and v["note"] != SERVICE_LOSES:
            a.add(row.line, "note", f"не «{SERVICE_LOSES}»", row)


def status_problem(status: str, today: datetime.date) -> Optional[str]:
    if status == OPEN or REJECTED.fullmatch(status):
        return None
    m = APPLIED.fullmatch(status)
    if m:
        date = _date(m.group(1))
        if date is None:
            return "не дата в applied"
        return "applied позже сегодня" if date > today else None
    return "не open, applied YYYY-MM-DD или rejected: <причина>"


def split_sources(cell: str) -> List[str]:
    return [s.strip() for s in cell.split(",") if s.strip()]


def render(data: Dict) -> str:
    out = [f"# Audit: {data['group']}", "", f"**Date:** {data['date']}", ""]
    out += _table("Scope", [[s["source"], s["snapshot"], s["date"], s.get("note", "")] for s in data["scope"]])
    out += _table("Findings", [[str(n), f["rule"], f["severity"], f["evidence"], f["page"], f.get("detail", ""),
                                f["measured"], f["action_type"], f["action"], ", ".join(f["sources"]),
                                f.get("remeasure", ""), f["status"]] for n, f in enumerate(data["findings"], 1)])
    out += _table("PageRank", [[p["page"], f"{p['before']:.4f}", f"{p['after']:.4f}", f"{p['delta']:+d}%",
                                SERVICE_LOSES if p.get("service_loses") else ""] for p in data["pagerank"]])
    out += _table("Skipped", [[s["rule"], s["reason"]] for s in data["skipped"]])
    out += _table("Sources", [[s["id"], s["title"], s["url"], s["read"], s["class"]] for s in data["sources"]])
    return "\n".join(out).rstrip("\n") + "\n"


def _table(name: str, rows: List[List[str]]) -> List[str]:
    cols = SECTIONS[name]
    lines = [f"## {name}", "", "| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    lines += ["| " + " | ".join(_cell(c) for c in r) + " |" for r in rows]
    return lines + [""]


def _cell(value: str) -> str:
    return " ".join(str(value).split()).replace("|", "\\|")


def _date(text: str) -> Optional[datetime.date]:
    try:
        return datetime.date.fromisoformat(text)
    except (TypeError, ValueError):
        return None
