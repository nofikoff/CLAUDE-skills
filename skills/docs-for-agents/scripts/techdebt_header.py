"""techdebt_header — the one reader of a debt entry's header: which entries a file holds, and `Closes when`.

The canon (fields, living logs): ../SKILL.md §docs/ skeleton, the `docs/techdebt/` entry. `Affects` is
adr_affects.py's grammar. docs-doctor.py (section 7) and speckit-revision/scripts/revision.py import this module
rather than each keeping a reading of their own: a header one of them accepts and the other
cannot parse is a finding in neither.

Python 3.9 (ADR-012): no `X | None` annotations.
"""
import re
from dataclasses import dataclass
from typing import Optional

# A debt header is a list (`- **Label:** value`).
LABEL = re.compile(r"^- \*\*([^*]+?):\*\*\s*(.*?)\s*$")
CLOSES_KINDS = ("after", "event", "measure", "decision")
KIND = re.compile(r"^(\w+):\s*(.*)$")
AFTER = re.compile(r"^specs/(\d{3,}-[A-Za-z0-9._-]+)/?$")
WITH_COMMAND = re.compile(r"^(.+?)\s+—\s+`([^`]+)`$")
# `## Open` / `## Closed` and nothing after the word: `## Open questions` is a section of a per-item file.
LOG_SECTION = re.compile(r"^##\s+(Open|Closed|Открыт\w*|Закрыт\w*)\s*$", re.I)
OPEN_SECTION = re.compile(r"^##\s+(Open|Открыт\w*)\s*$", re.I)
HEADING = re.compile(r"^#{1,6}\s")


@dataclass
class Closes:
    kind: str
    value: str
    command: str = ""


@dataclass
class Entry:
    """The header lines of one debt entry, and where they start in the file."""
    lines: list
    first_line: int
    # Only an item of a living log has a heading of its own; a per-item file is the entry as a whole.
    heading: Optional[str] = None
    heading_line: int = 0


def problem(name, line, message):
    return {"field": name, "line": line, "message": message}


def labels(lines, first_line, pattern=LABEL):
    """Label → [(file line, value)] over the header lines."""
    out = {}
    for n, line in enumerate(lines, first_line):
        m = pattern.match(line)
        if m:
            out.setdefault(m.group(1).strip(), []).append((n, m.group(2)))
    return out


def is_living_log(lines):
    return any(LOG_SECTION.match(line) for line in lines)


def entries(lines):
    """A per-item file is one entry; a living log gives one per `###` item under `## Open`.

    Header lines run to the first `## ` of a per-item file, and to the next heading after an item.
    """
    if not is_living_log(lines):
        end = next((i for i, line in enumerate(lines) if line.startswith("## ")), len(lines))
        return [Entry(lines[:end], 1)]
    out, in_open = [], False
    for i, line in enumerate(lines):
        if line.startswith("## "):
            in_open = bool(OPEN_SECTION.match(line))
        elif in_open and line.startswith("### "):
            end = next((j for j in range(i + 1, len(lines)) if HEADING.match(lines[j])), len(lines))
            out.append(Entry(lines[i + 1:end], i + 2, line, i + 1))
    return out


def parse_closes(values):
    """(Closes or None, problems) of the `Closes when` lines; a broken line closes nothing."""
    if not values:
        return None, []
    if len(values) > 1:
        return None, [problem("Closes when", values[1][0], "second `Closes when` line; one line carries the condition")]
    line, value = values[0]
    m = KIND.match(value)
    kind, rest = (m.group(1), m.group(2).strip()) if m else ("", value)
    if kind not in CLOSES_KINDS:
        return None, [problem("Closes when", line, f"kind is none of after / event / measure / decision: '{value}'")]
    if kind == "after":
        a = AFTER.match(rest)
        if not a:
            return None, [problem("Closes when", line, f"`after:` takes a package `specs/NNN-slug`, got '{rest}'")]
        return Closes(kind, f"specs/{a.group(1)}"), []
    if kind in ("event", "measure"):
        c = WITH_COMMAND.match(rest)
        if not c:
            return None, [problem("Closes when", line, f"`{kind}:` has no command in backticks after ` — `")]
        return Closes(kind, c.group(1).strip(), c.group(2).strip()), []
    if not rest:
        return None, [problem("Closes when", line, "`decision:` does not name whose decision is awaited")]
    return Closes(kind, rest), []
