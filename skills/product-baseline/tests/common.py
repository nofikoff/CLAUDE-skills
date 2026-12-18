"""Paths and readers shared by the /product-baseline tests; kept apart from the scripts so a test does not check
a parser with itself."""
import calendar
import datetime
import re
import shutil
import subprocess
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
SKILLS = SKILL.parent
MOBILE = SKILLS / "mobile-app"
LANDING = SKILLS / "landing"
REFS = SKILL / "references"
SCRIPTS = SKILL / "scripts"
FIXTURES = Path(__file__).resolve().parent / "fixtures"
FIX_REFS = FIXTURES / "refs"
SKILL_MD = SKILL / "SKILL.md"
CONTRACT = REFS / "contract.md"
CHECKLIST = REFS / "checklist.md"
SOURCES = REFS / "sources.md"
FACT_FILES = {"law": REFS / "law.md", "vendors": REFS / "vendors.md", "benchmarks": REFS / "benchmarks.md"}
MODES_DIR = REFS / "modes"
NOT_IMPLEMENTED = "Режим не реализован."
BLOCKS = ("feedback", "support", "account-data", "legal-pages", "consent", "billing", "email", "trust",
          "accessibility", "observability", "incidents", "backups", "release", "admin", "analytics")
FLAGS = ("consumers", "business", "eu", "uk", "us", "california", "paid", "subscription", "mor", "own-billing",
         "store-billing", "mobile", "landing", "accounts", "ugc", "children", "micro", "email")
TODAY = "2026-12-06"


def read(path):
    return Path(path).read_text(encoding="utf-8")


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


def split_row(line):
    body = line.strip()[1:]
    if body.endswith("|") and not body.endswith("\\|"):
        body = body[:-1]
    parts = re.split(r"(?<!\\)\|", body)
    return [p.replace("\\|", "|").strip().strip("`").strip() for p in parts]


def md_tables(text):
    """[(heading, header, [(line_no, cells)])] for tables outside code fences."""
    out, lines, in_code, heading, i = [], text.splitlines(), False, "", 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("```"):
            in_code = not in_code
        elif not in_code and line.startswith("#"):
            heading = line.lstrip("#").strip()
        elif not in_code and line.lstrip().startswith("|"):
            block = []
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                block.append((i + 1, lines[i]))
                i += 1
            if len(block) >= 2 and re.fullmatch(r"\|?\s*:?-{3,}.*", block[1][1].strip()):
                header = [c.lower() for c in split_row(block[0][1])]
                out.append((heading, header, [(n, split_row(l)) for n, l in block[2:]]))
            continue
        i += 1
    return out


def checklist_items(text=None):
    """[(block, line, row-dict)] in checklist order."""
    text = read(CHECKLIST) if text is None else text
    out = []
    for heading, header, rows in md_tables(text):
        if header[:1] == ["id"] and "applies" in header:
            out += [(heading, n, dict(zip(header, cells))) for n, cells in rows]
    return out


def profile_questions(text=None):
    text = read(CHECKLIST) if text is None else text
    for _, header, rows in md_tables(text):
        if header[:2] == ["flag", "question"]:
            return [dict(zip(header, cells)) for _, cells in rows]
    return []


def holds(applies, answers):
    """Independent three-valued evaluation of `applies`: True, False or None."""
    if applies == "all":
        return True
    results = []
    for conj in applies.split(", "):
        vals = []
        for term in conj.split("+"):
            neg = term.startswith("!")
            v = answers.get(term.lstrip("!"))
            vals.append(None if v is None else (not v if neg else v))
        results.append(False if False in vals else (None if None in vals else True))
    return True if True in results else (None if None in results else False)


def add_months(date, months):
    index = date.month - 1 + months
    year, month = date.year + index // 12, index % 12 + 1
    return datetime.date(year, month, min(date.day, calendar.monthrange(year, month)[1]))


def run(script, *args, python=None, cwd=None):
    cmd = [python or sys.executable, str(SCRIPTS / script), *map(str, args)]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=30, cwd=cwd)


def copy_tree(src, dst):
    shutil.copytree(src, dst)
    return dst
