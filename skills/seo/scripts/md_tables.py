"""md_tables — the one grammar of the markdown-table files under docs/seo/ (domain.md, map.md).

The grammar: ../references/contract.md §Domain file. A finding is (line, field, reason); line 0 is the whole
file. The module prints and writes nothing.
"""
import re
from typing import Dict, List, Optional, Tuple

HEADING = re.compile(r"##\s+(.+?)\s*")
SEPARATOR_CELL = re.compile(r":?-{3,}:?")
CELL_SPLIT = re.compile(r"(?<!\\)\|")

Finding = Tuple[int, Optional[str], str]
Schema = Dict[str, Tuple[str, ...]]


class Row:
    def __init__(self, line: int, cells: Dict[str, str]):
        self.line = line
        self.cells = cells
        self.valid = True


class Section:
    def __init__(self, name: str, heading_line: int):
        self.name = name
        self.heading_line = heading_line
        self.header_line: Optional[int] = None
        self.columns: List[str] = []
        self.rows: List[Row] = []


class TableFile:
    def __init__(self):
        self.sections: Dict[str, Section] = {}
        self.findings: List[Finding] = []

    def add(self, line: int, field: Optional[str], reason: str, row: Optional[Row] = None):
        self.findings.append((line, field, reason))
        if row is not None:
            row.valid = False

    def valid_rows(self, name: str) -> List[Row]:
        section = self.sections.get(name)
        return [r for r in section.rows if r.valid] if section else []


def split_cells(line: str) -> List[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    return [_clean(c) for c in CELL_SPLIT.split(s)]


def _clean(cell: str) -> str:
    c = cell.replace("\\|", "|").strip()
    if len(c) >= 2 and c.startswith("`") and c.endswith("`"):
        c = c[1:-1].strip()
    return c


def parse(text: str, schema: Schema) -> TableFile:
    table = TableFile()
    bodies: Dict[str, List[Tuple[int, str]]] = {}
    current: Optional[List[Tuple[int, str]]] = None
    for n, line in enumerate(text.splitlines(), 1):
        m = HEADING.fullmatch(line.rstrip())
        if m and not line.startswith("###"):
            name = m.group(1)
            current = None
            if name in schema:
                if name in table.sections:
                    table.add(n, f"## {name}", "повтор раздела")
                else:
                    table.sections[name] = Section(name, n)
                    current = bodies[name] = []
            continue
        if current is not None:
            current.append((n, line))
    for name in schema:
        if name not in table.sections:
            table.add(0, f"## {name}", "нет раздела")
        else:
            _read_table(table, table.sections[name], bodies[name], schema[name])
    return table


def _read_table(table: TableFile, section: Section, body: List[Tuple[int, str]], required: Tuple[str, ...]):
    block: List[Tuple[int, str]] = []
    for n, line in body:
        if line.lstrip().startswith("|"):
            block.append((n, line))
        elif block:
            break
    if len(block) < 2 or not all(SEPARATOR_CELL.fullmatch(c) for c in split_cells(block[1][1])):
        table.add(section.heading_line, f"## {section.name}", "нет таблицы")
        return
    section.header_line = block[0][0]
    section.columns = [c.lower() for c in split_cells(block[0][1])]
    missing = [c for c in required if c not in section.columns]
    for c in missing:
        table.add(section.header_line, c, "нет колонки")
    if missing:
        return
    for n, line in block[2:]:
        cells = split_cells(line)
        row = Row(n, dict(zip(section.columns, cells)))
        section.rows.append(row)
        if len(cells) != len(section.columns):
            table.add(n, None, "не та длина строки", row)
