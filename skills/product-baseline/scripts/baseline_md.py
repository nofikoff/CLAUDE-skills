"""baseline_md — markdown tables and the `applies` grammar of /product-baseline, shared by its scripts.

Grammar: ../references/contract.md §Profile and ../references/checklist.md §Items. Kept inside this skill:
/mobile-app has an equivalent reader, and importing a neighbour's code is what ADR-017 rules out.
"""
import datetime
import re
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Tuple

DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
CELL_SPLIT = re.compile(r"(?<!\\)\|")
SEPARATOR_CELL = re.compile(r":?-{3,}:?")
FLAG = re.compile(r"[a-z]+(?:-[a-z]+)*")
ANSWERS = ("yes", "no", "unknown")
UNKNOWN = None  # third truth value


class Table(NamedTuple):
    line: int
    header: List[str]
    rows: List[Tuple[int, List[str]]]
    section: str  # nearest heading above the table, without the leading #s


def parse_date(text: str) -> Optional[datetime.date]:
    if not DATE.fullmatch(text):
        return None
    try:
        return datetime.date.fromisoformat(text)
    except ValueError:
        return None


def add_months(date: datetime.date, months: int) -> datetime.date:
    """Calendar months; a day the target month lacks becomes its last day."""
    index = date.month - 1 + months
    year, month = date.year + index // 12, index % 12 + 1
    next_first = datetime.date(year + month // 12, month % 12 + 1, 1)
    last = (next_first - datetime.timedelta(days=1)).day
    return datetime.date(year, month, min(date.day, last))


def cells(line: str) -> List[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    out = []
    for c in CELL_SPLIT.split(s):
        c = c.replace("\\|", "|").strip()
        if len(c) >= 2 and c.startswith("`") and c.endswith("`") and c.count("`") == 2:
            c = c[1:-1].strip()
        out.append(c)
    return out


def tables(text: str) -> List[Table]:
    """Markdown tables outside code fences, with the line number of every row and the heading above."""
    found: List[Table] = []
    lines = text.splitlines()
    in_code, heading, i = False, "", 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("```"):
            in_code = not in_code
            i += 1
            continue
        if not in_code and line.startswith("#"):
            heading = line.lstrip("#").strip()
        if in_code or not line.lstrip().startswith("|"):
            i += 1
            continue
        block = []
        while i < len(lines) and lines[i].lstrip().startswith("|"):
            block.append((i + 1, lines[i]))
            i += 1
        if len(block) >= 2 and all(SEPARATOR_CELL.fullmatch(c) for c in cells(block[1][1])):
            found.append(Table(block[0][0], [c.lower() for c in cells(block[0][1])],
                               [(n, cells(l)) for n, l in block[2:]], heading))
    return found


def records(table: Table) -> List[Tuple[int, Dict[str, str]]]:
    """Rows as dicts keyed by header; a row of the wrong length is skipped (grammar tests report it)."""
    return [(n, dict(zip(table.header, row))) for n, row in table.rows if len(row) == len(table.header)]


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


# --- applies grammar: `all` | conj (", " conj)*, conj = term ("+" term)*, term = "!"? flag ---

def parse_applies(text: str) -> Optional[List[List[Tuple[bool, str]]]]:
    """Disjunction of conjunctions of (negated, flag); [] for `all`; None when the text is not in the grammar."""
    text = text.strip()
    if text == "all":
        return []
    if not text:
        return None
    disjunction = []
    for part in text.split(", "):
        conj = []
        for term in part.split("+"):
            negated = term.startswith("!")
            flag = term[1:] if negated else term
            if not FLAG.fullmatch(flag) or flag == "all":
                return None
            conj.append((negated, flag))
        disjunction.append(conj)
    return disjunction


def applies_flags(parsed: List[List[Tuple[bool, str]]]) -> List[str]:
    return sorted({flag for conj in parsed for _, flag in conj})


def evaluate(parsed: List[List[Tuple[bool, str]]], answers: Dict[str, Optional[bool]]) -> Optional[bool]:
    """Three-valued: True, False or None (unknown). A flag missing from answers counts as unknown."""
    if not parsed:
        return True
    any_unknown = False
    for conj in parsed:
        value: Optional[bool] = True
        for negated, flag in conj:
            v = answers.get(flag)
            if v is not None and negated:
                v = not v
            if v is False:
                value = False
                break
            if v is None:
                value = None
        if value is True:
            return True
        if value is None:
            any_unknown = True
    return None if any_unknown else False


def unknown_flags(parsed: List[List[Tuple[bool, str]]], answers: Dict[str, Optional[bool]]) -> List[str]:
    return [f for f in applies_flags(parsed) if answers.get(f) is None]


def answer_value(text: str) -> Optional[bool]:
    return {"yes": True, "no": False}.get(text)
