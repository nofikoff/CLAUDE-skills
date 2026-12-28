"""Paths and markdown readers shared by the /mobile-app tests; kept apart from the scripts so a test does not check
a parser with itself."""
import calendar
import datetime
import itertools
import re
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
SKILLS = SKILL.parent
LANDING = SKILLS / "landing"
REFS = SKILL / "references"
SCRIPTS = SKILL / "scripts"
SKILL_MD = SKILL / "SKILL.md"
CONTRACT = REFS / "contract.md"
CHECKLIST = REFS / "checklist.md"
SOURCES = REFS / "sources.md"
PATTERNS = REFS / "patterns.md"
STORE = REFS / "store.md"
STACK = REFS / "stack.md"
DOMAINS = REFS / "domains"
MODES_DIR = REFS / "modes"
TEMPLATE = SKILL / "templates" / "screens.html"
NOT_IMPLEMENTED = "Режим не реализован."
# The latest `checked` of the references: an earlier day would report a rechecked row as dated in the future.
TODAY = "2026-12-29"


def read(path):
    return Path(path).read_text(encoding="utf-8")


def script(name):
    """A skill script as a module, imported lazily so a missing script fails only the tests that need it."""
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    return __import__(name)


def frontmatter(text):
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    return m.group(1) if m else ""


def sections(text, level=2):
    """`## ` (or `### `) sections by heading, outside code fences."""
    mark = "#" * level + " "
    found, name, in_code = {}, None, False
    for line in text.splitlines():
        if line.startswith("```"):
            in_code = not in_code
        if not in_code and line.startswith(mark):
            name = line[len(mark):].strip()
            found[name] = []
        elif not in_code and level == 3 and line.startswith("## "):
            name = None
        elif name is not None:
            found[name].append(line)
    return {k: "\n".join(v) for k, v in found.items()}


def heading_anchors(text):
    anchors, in_code = set(), False
    for line in text.splitlines():
        if line.startswith("```"):
            in_code = not in_code
        elif not in_code and re.match(r"#{1,4} ", line):
            anchors.add(re.sub(r"[^\w\- ]", "", line.lstrip("#").strip().lower()).replace(" ", "-"))
    return anchors


def cells(line):
    s = line.strip()
    s = s[1:] if s.startswith("|") else s
    s = s[:-1] if s.endswith("|") and not s.endswith("\\|") else s
    return [c.replace("\\|", "|").strip().strip("`").strip() for c in re.split(r"(?<!\\)\|", s)]


def tables(text):
    """[(header, rows)] of every table outside code fences; header lower-cased."""
    out, lines, in_code, i = [], text.splitlines(), False, 0
    while i < len(lines):
        if lines[i].startswith("```"):
            in_code = not in_code
        if not in_code and lines[i].startswith("|"):
            block = list(itertools.takewhile(lambda l: l.startswith("|"), lines[i:]))
            out.append(([c.lower() for c in cells(block[0])], [cells(l) for l in block[2:]]))
            i += len(block)
            continue
        i += 1
    return out


def records(text):
    """Every table row as a dict keyed by its header."""
    return [dict(zip(h, r)) for h, rows in tables(text) for r in rows]


def add_months(date, months):
    """Calendar month arithmetic of contract.md §Freshness: a missing day becomes the month's last."""
    y, m = divmod(date.month - 1 + months, 12)
    year, month = date.year + y, m + 1
    return datetime.date(year, month, min(date.day, calendar.monthrange(year, month)[1]))


def domain_names():
    return sorted(p.stem for p in DOMAINS.glob("*.md"))
