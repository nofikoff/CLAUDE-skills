"""brief_file — the one reader of docs/seo/briefs/<cluster>.md: its schema, the forbidden strings every article file
is scanned for, and where the briefs and drafts of a project live across its working copies.

The schema: ../references/contract.md §Brief file; the table grammar lives in md_tables. A finding is
(line, field, reason); line 0 is the whole file. The module prints and writes nothing, and imports neither
seo_status nor a CLI script: both import from here, so the list of working copies and the staleness
threshold arrive as arguments.
"""
import datetime
import re
import unicodedata
import urllib.parse
from pathlib import Path
from typing import Dict, Iterable, List, NamedTuple, Optional, Set, Tuple

import audit_measures
import core_file
import map_file
import md_tables
import serp_file

REL_DIR = "docs/seo/briefs"
DRAFT_DIR = "docs/seo/drafts"
DENY_REL = "docs/_local/seo/deny.txt"
DENY_COMMENT = re.compile(r"\s#.*")
BRIEF_DATE_SCAN_LINES = 10

# `volume_range` is optional: it rides along only when the core has the column.
SECTIONS = {
    "Queries": ("query", "geo", "volume", "volume_source"),
    "Serp": ("snapshot", "geo", "top_promises"),
    "Questions": ("question", "source", "answer_in"),
    "Links": ("to", "anchor", "lang"),
    "Genre": ("requirement", "source"),
    "Form": ("part", "present", "reason"),
    "Interview": ("id", "block", "required", "question", "answer", "source"),
    "Claims": ("id", "claim", "quote", "url", "archive", "status", "checked", "via", "legal"),
    "Images": ("id", "kind", "section", "shows", "source", "file", "alt", "caption", "prompt"),
}

TITLE = re.compile(r"#\s+Brief:\s*(\S+)\s*")
DATE_LINE = re.compile(r"\*\*Date:\*\*\s+(\S.*?)\s*")
PAGE_LINE = re.compile(r"\*\*Page:\*\*\s+(\S.*?)\s*")
ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
# A date inside a longer chain of digits and dashes is no date: `8-4012-12-34-56` is a number whose group looks like one.
DATE_MASK = re.compile(r"(?<!\d)(?<!\d-)\d{4}-\d{2}-\d{2}(?!\d)(?!-\d)")
TIMESTAMP =re.compile(r"(?<!\d)(?:19|20)\d\d(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])(?:[01]\d|2[0-3])[0-5]\d[0-5]\d(?!\d)")
DIGIT_RUN = re.compile(r"(?<!\w)\+?\d{10,15}(?!\w)")
# Digits joined by single dots, slashes, dashes or spaces, which audit_measures.PHONE does not read (`01.23.45.67.89`, `0171/1234567`).
NUMBER_CHAIN = re.compile(r"\+?\d(?:[ .\-/]?\d)*")
# The two dotted forms that are not phones: a date and an IPv4 address, cut out whole (no digit or `digit.` before, none or `.digit` after)
# before the chain is read. A phone in four dotted groups with every number up to 255 (`201.202.203.4`) is not told from an address.
_OCTET = r"(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)"
DOT_DATE = re.compile(r"(?<!\d)(?<!\d\.)(?:0?[1-9]|[12]\d|3[01])\.(?:0?[1-9]|1[0-2])\.(?:19|20)\d\d(?!\d)(?!\.\d)")
IPV4 = re.compile(rf"(?<!\d)(?<!\d\.)(?:{_OCTET}\.){{3}}{_OCTET}(?!\d)(?!\.\d)")
# An act number (`2022/350`, `833/2014`): a year on one side, up to four digits on the other, standing as a token of its own.
ACT_NUMBER = re.compile(r"(?<![^\s(\[«\"'“„№,;])(?:(?:19|20)\d\d/\d{1,4}|\d{1,4}/(?:19|20)\d\d)(?![\w/-]|\.\w)")
GIT_INDEX = re.compile(r"index [0-9a-f]{4,64}\.\.[0-9a-f]{4,64}(?: \d{6})?")
SLUG_MD = re.compile(r"([a-z0-9]+(?:-[a-z0-9]+)*)\.md")
AUTHOR_SOURCE = re.compile(r"author (\d{4}-\d{2}-\d{2})")
MANUAL_SOURCE = re.compile(r"manual (\d{4}-\d{2}-\d{2})")
HTTP_URL = re.compile(r"https?://\S+")
CLAIM_STATUSES = ("confirmed", "differs", "unreachable", "snippet-only")
# techdebt: docs/techdebt/2026-11-09-seo-article-mode.md
VIA = ("webfetch", "curl", "websearch", "archive")
IMAGE_KINDS = ("evidence", "diagram", "illustration")
IMAGE_SOURCES = {"diagram": "layout", "illustration": "generated"}  # evidence takes MANUAL_SOURCE
ILLUSTRATION_SECTIONS = ("intro", "cover", "social")
SOURCE_FORMS = "не paa:<снимок>, suggestion:<снимок>, core, interview:<id>, author YYYY-MM-DD"

Finding = Tuple[int, Optional[str], str]
Page = Tuple[str, str, str]  # (page, lang, url) of the `**Page:**` line


class Brief(md_tables.TableFile):
    """The tables of md_tables plus the three header lines and the text, kept by line for the scans."""

    def __init__(self, lines: List[str]):
        super().__init__()
        self.lines = lines
        self.cluster: Optional[str] = None
        self.cluster_line = 0
        self.date: Optional[datetime.date] = None
        self.date_line = 0
        self.page: Optional[Page] = None
        self.page_line = 0


def parse(text: str) -> Brief:
    brief = Brief(text.splitlines())
    table = md_tables.parse(text, SECTIONS)
    brief.sections, brief.findings = table.sections, table.findings
    _header(brief)
    return brief


def _scan(lines: List[str], pattern) -> Optional[Tuple[int, str]]:
    """(line, group 1) of the first of the first BRIEF_DATE_SCAN_LINES lines the pattern fits whole."""
    for n, line in enumerate(lines[:BRIEF_DATE_SCAN_LINES], 1):
        m = pattern.fullmatch(line.strip())
        if m:
            return n, m.group(1)
    return None


def _header(brief: Brief):
    title = _scan(brief.lines, TITLE)
    if title:
        brief.cluster_line, brief.cluster = title
    else:
        brief.add(0, "# Brief", "нет заголовка `# Brief: <cluster>`")
    date = _scan(brief.lines, DATE_LINE)
    if date is None:
        brief.add(0, "**Date:**", "нет строки `**Date:** YYYY-MM-DD`")
    else:
        brief.date_line, brief.date = date[0], _date(date[1])
        if brief.date is None:
            brief.add(date[0], "**Date:**", "не дата YYYY-MM-DD")
    page = _scan(brief.lines, PAGE_LINE)
    if page is None:
        brief.add(0, "**Page:**", "нет строки `**Page:** <page> · <lang> · <url>`")
        return
    brief.page_line = page[0]
    parts = [p.strip() for p in page[1].split(" · ")]
    if len(parts) == 3 and all(parts):
        brief.page = (parts[0], parts[1], parts[2])
    else:
        brief.add(page[0], "**Page:**", "не вида `<page> · <lang> · <url>`")


def _date(text: str) -> Optional[datetime.date]:
    if not ISO_DATE.fullmatch(text):
        return None
    try:
        return datetime.date.fromisoformat(text)
    except ValueError:
        return None


def fold(text: str) -> str:
    """The way a forbidden string is compared: one Unicode form (`й` and `ё` typed as a letter with a combining mark equal
    the precomposed ones), case-free, `ё` = `е`."""
    # techdebt: docs/techdebt/2026-11-09-seo-article-mode.md
    return unicodedata.normalize("NFC", text).casefold().replace("ё", "е")


def read_deny(root: Path) -> Optional[List[str]]:
    """The entries of docs/_local/seo/deny.txt, comments cut off; None without the file, [] for a file with no entry.

    A line opens a comment with `#` at its start or after whitespace (../references/contract.md §Layout).
    """
    try:
        text = (Path(root) / DENY_REL).read_bytes().decode("utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return None
    lines = [l.strip() for l in text.splitlines()]
    entries = [DENY_COMMENT.sub("", l).strip() for l in lines if not l.startswith("#")]
    return [e for e in entries if e]


def deny_findings(text: str, deny: Optional[List[str]], label: str) -> List[Finding]:
    """A finding per line holding an entry as a substring; `label` is the field the finding carries.

    A finding never repeats the entry: the output of every check reaches the session log, where a real name would leak
    just as it would in a file. No `deny.txt` is itself a finding: a guard nobody configured is not an empty list.
    """
    if deny is None:
        return [(0, label, "нет файла запретных строк")]
    needles = [n for n in map(fold, deny) if n]
    found = []
    for n, line in enumerate(text.splitlines(), 1):
        folded = fold(line)
        if any(needle in folded for needle in needles):
            found.append((n, label, "строка из deny.txt: …"))
    return found


def mask_deny(text: str, deny: Optional[List[str]]) -> str:
    """`text` with every place an entry matches, as deny_findings matches it, replaced by `…`.

    A check echoes values of the files it reads (an id, an anchor, a file name) next to its reason; the CLI passes its whole
    output through here, so an entry reaches the session log by no route.
    """
    needles = [n for n in map(fold, deny or []) if n]
    if not needles:
        return text
    text = unicodedata.normalize("NFC", text)
    folded, owner = "", []  # owner[k]: the character of `text` the k-th character of `folded` came from
    for i, char in enumerate(text):
        piece = char.casefold().replace("ё", "е")
        folded += piece
        owner += [i] * len(piece)
    hidden = [False] * len(text)
    for needle in needles:
        start = folded.find(needle)
        while start != -1:
            for k in range(start, start + len(needle)):
                hidden[owner[k]] = True
            start = folded.find(needle, start + 1)
    out: List[str] = []
    for char, gone in zip(text, hidden):
        if not gone:
            out.append(char)
        elif not out or out[-1] != "…":
            out.append("…")
    return "".join(out)


def _split_number(text: str) -> bool:
    """Whether the text holds 10–15 digits written as one token with dots, slashes, dashes or spaces between them.

    The token stands alone: a letter, a `_` or a `/` on either side makes it part of a word or a path (`/p/1234567890123456`,
    `arxiv.org/abs/2311.09735`), and a chain of 16 digits or more is an identifier, not a number. A date `04.11.2026` and an
    IPv4 address are cut out first: a number after the date (`04.11.2026 10 сервисов`, `04.11.2026 10:30`) would join its chain.
    """
    # techdebt: docs/techdebt/2026-11-09-seo-article-mode.md
    text = IPV4.sub(" ", DOT_DATE.sub(" ", text))
    for m in NUMBER_CHAIN.finditer(text):
        before = text[m.start() - 1] if m.start() else " "
        after = text[m.end()] if m.end() < len(text) else " "
        if before.isalnum() or before in "_/" or after.isalnum() or after in "_/":
            continue
        if 10 <= sum(c.isdigit() for c in m.group()) <= 15:
            return True
    return False


def _personal(text: str, query_strings: bool) -> bool:
    """The rule of audit_measures.personal plus two: a run of 10–15 digits that stands alone, and the same digits split by
    dots, slashes or dashes. Its PATH_TOKEN cuts a whole token from the first `/`, so the number in `wa.me/79991234567`,
    `seo/article-79991234567` or `0171/1234567` passes it, and its PHONE reads no dot (`01.23.45.67.89`).

    A date is masked first: nine digits and dashes read as a phone number to the rule, and every date cell of a brief and
    every snapshot name would be a finding. So is a calendar timestamp, the 14 digits of a Wayback copy. So is an act number:
    PATH_TOKEN cuts it from the `/` and joins the numbers left of it, so `2022/350, 2022/879, 2022/2474` becomes
    `2022  2022  2022`, which reads as a phone number.
    """
    masked = ACT_NUMBER.sub(" ", TIMESTAMP.sub(" ", DATE_MASK.sub(" ", text)))
    return audit_measures.personal(masked, query_strings) or bool(DIGIT_RUN.search(masked)) or _split_number(masked)


def personal_findings(text: str, addresses: Iterable[str] = ()) -> List[Finding]:
    """A finding per line with an email, a phone number or a query string: the rule of audit_measures.personal.

    `addresses` are the addresses of sources. Wherever a line holds one whole, that address is judged by
    the rule without the query string, because `?uri=CELEX:…` is part of the address of a primary source, and the rest of
    the line by the whole rule: the same query string on any other address stays a finding.

    The `index <old>..<new> <mode>` header of a git diff is skipped: the digits ending the hash and the mode read as a
    phone number in about a quarter of real diffs (`scan`).
    """
    sources = sorted({a for a in addresses if a}, key=len, reverse=True)  # a longer address first: an archive copy holds the original's
    found = []
    for n, line in enumerate(text.splitlines(), 1):
        if GIT_INDEX.fullmatch(line):
            continue
        rest, hit = line, False
        for address in sources:
            if address in rest:
                hit = hit or _personal(address, False)
                rest = rest.replace(address, " ")
        if hit or _personal(rest, True):
            found.append((n, "personal", "email, телефон или query-строка со значением: …"))
    return found


def claim_addresses(brief: Brief) -> List[str]:
    """The `url` and `archive` of the valid Claims rows that are addresses: the sources of a brief."""
    return [a for r in brief.valid_rows("Claims") for a in (r.cells["url"], r.cells["archive"]) if HTTP_URL.fullmatch(a)]


def summary(brief: Brief) -> Tuple[int, int, int, int]:
    """(questions, links, claims, confirmed claims) over valid rows: the first line of a check."""
    claims = brief.valid_rows("Claims")
    return (len(brief.valid_rows("Questions")), len(brief.valid_rows("Links")), len(claims),
            sum(1 for r in claims if r.cells["status"] == "confirmed"))


def check(brief: Brief, page_row: Optional[md_tables.Row], m: map_file.MapFile, core: Optional[core_file.Core],
          root: Path, today: datetime.date, deny: Optional[List[str]], name: Optional[str] = None):
    """The rules that need more than the file: the map row of the page, the core, the snapshots, today, deny.txt.

    `page_row` is None for a page the map does not hold, `deny` None for a project without deny.txt, `name` None for a
    text that is not a file yet (a draft from stdin). Findings are appended to `brief.findings`; a section whose table
    did not parse is left to the finding parse already made.
    """
    snapshots = _Snapshots(root)
    _check_header(brief, page_row, today, name)
    if page_row is not None:
        _check_queries(brief, page_row, core)
        _check_links(brief, page_row, m)
    _check_serp(brief, snapshots)
    _check_questions(brief, page_row, core, snapshots, today)
    _check_genre(brief)
    _check_form(brief)
    _check_interview(brief, today)
    _check_claims(brief, today)
    _check_images(brief, today)
    text = "\n".join(brief.lines)
    for line, field, reason in deny_findings(text, deny, "deny.txt") + personal_findings(text, claim_addresses(brief)):
        brief.add(line, field, reason)


def _table(brief: Brief, name: str) -> bool:
    section = brief.sections.get(name)
    return bool(section and section.header_line is not None and all(c in section.columns for c in SECTIONS[name]))


def _header_line(brief: Brief, name: str) -> int:
    return brief.sections[name].header_line or 0


def spaces(text: str) -> str:
    return " ".join(text.split())


def norm(text: str) -> str:
    """A question as the sources spell it up to case, `ё` and punctuation."""
    return spaces(re.sub(r"[^\w\s]|_", " ", fold(text)))


def _check_header(brief: Brief, row: Optional[md_tables.Row], today: datetime.date, name: Optional[str]):
    if brief.date is not None and brief.date > today:
        brief.add(brief.date_line, "**Date:**", "позже сегодня")
    if row is None:
        brief.add(brief.page_line, "**Page:**", "страницы нет в карте")
        return
    v = row.cells
    if brief.cluster is not None:
        if brief.cluster != v["cluster"]:
            brief.add(brief.cluster_line, "# Brief", f"не равен кластеру страницы ({v['cluster']})")
        elif name is not None and brief.cluster != Path(name).stem:
            brief.add(brief.cluster_line, "# Brief", f"не равен имени файла ({name})")
    if v["kind"] not in map_file.KB_KINDS:
        brief.add(brief.page_line, "kind", "не hub, entity или question")
    if brief.page is not None and brief.page != (v["page"], v["lang"], v["url"]):
        brief.add(brief.page_line, "**Page:**", f"расходится со строкой карты: {v['page']} · {v['lang']} · {v['url']}")


def _check_queries(brief: Brief, row: md_tables.Row, core: Optional[core_file.Core]):
    """The rows of the core for (cluster, lang), repeated whole; the range only where the core keeps one."""
    if not _table(brief, "Queries") or core is None or core.state != "rows":
        return
    expected = {(rec["query"], rec["geo"]): rec for _, rec in core.records
                if rec["cluster"] == row.cells["cluster"] and rec["lang"] == row.cells["lang"]}
    columns = ("volume", "volume_source") + (("volume_range",) if "volume_range" in core.optional else ())
    seen = set()
    for r in brief.valid_rows("Queries"):
        v = r.cells
        record = expected.get((v["query"], v["geo"]))
        if record is None:
            brief.add(r.line, "query", "нет в ядре кластера")
            continue
        seen.add((v["query"], v["geo"]))
        for column in columns:
            if v.get(column, "") != record[column]:
                brief.add(r.line, column, f"в ядре: {record[column] or 'пусто'}")
        if "volume_range" not in core.optional and v.get("volume_range", ""):
            brief.add(r.line, "volume_range", "в ядре нет колонки volume_range")
    for key in expected:
        if key not in seen:
            brief.add(_header_line(brief, "Queries"), "Queries", f"нет строки ядра: {key[0]}")


def _check_links(brief: Brief, row: md_tables.Row, m: map_file.MapFile):
    """The links of the map from this page, repeated with their anchors."""
    if not _table(brief, "Links"):
        return
    page, lang = row.cells["page"], row.cells["lang"]
    mapped = {(r.cells["to"], r.cells["lang"]): r.cells["anchor"]
              for r in m.valid_rows("Links") if r.cells["from"] == page and r.cells["lang"] == lang}
    seen = set()
    for r in brief.valid_rows("Links"):
        key = (r.cells["to"], r.cells["lang"])
        if key not in mapped:
            brief.add(r.line, "to", f"нет связи в карте от {page}")
            continue
        seen.add(key)
        if spaces(r.cells["anchor"]) != spaces(mapped[key]):
            brief.add(r.line, "anchor", f"в карте: {mapped[key]}")
    for to, _ in mapped:
        if (to, lang) not in seen:
            brief.add(_header_line(brief, "Links"), "Links", f"нет связи карты {page} → {to}")


def _snapshot(root: Path, name: str) -> Tuple[Optional[serp_file.Snapshot], Optional[str]]:
    """(snapshot, None) for a clean file of docs/_local/seo/serp, else (None, why not)."""
    if not name:
        return None, "пусто"
    if Path(name).name != name:
        return None, "не имя файла"
    path = Path(root) / serp_file.SNAPSHOT_DIR / name
    if not path.is_file():
        return None, "нет такого снимка"
    snap = serp_file.read(path)
    if snap.data is None or snap.findings:
        return None, "снимок с нарушениями"
    return snap, None


class _Snapshots:
    """The snapshots one check reads, each read and validated once however many rows name it."""

    def __init__(self, root: Path):
        self.root = root
        self._found: Dict[str, Tuple[Optional[serp_file.Snapshot], Optional[str]]] = {}
        self._texts: Dict[Tuple[str, str], Set[str]] = {}

    def get(self, name: str) -> Tuple[Optional[serp_file.Snapshot], Optional[str]]:
        if name not in self._found:
            self._found[name] = _snapshot(self.root, name)
        return self._found[name]

    def texts(self, name: str, field: str) -> Set[str]:
        """The `norm` of every text under `field` (paa, suggestions) of a clean snapshot."""
        if (name, field) not in self._texts:
            snap, _ = self.get(name)
            self._texts[(name, field)] = {norm(q) for q in (snap.data.get(field) or [])} if snap is not None else set()
        return self._texts[(name, field)]


def _check_serp(brief: Brief, snapshots: _Snapshots):
    for r in brief.valid_rows("Serp"):
        v = r.cells
        snap, problem = snapshots.get(v["snapshot"])
        if problem:
            brief.add(r.line, "snapshot", problem)
        if not v["geo"]:
            brief.add(r.line, "geo", "пусто")
        elif snap is not None and snap.data["geo"] != v["geo"]:
            brief.add(r.line, "geo", f"не совпадает со снимком ({snap.data['geo']})")
        if not v["top_promises"]:
            brief.add(r.line, "top_promises", "пусто")


def _check_questions(brief: Brief, row: Optional[md_tables.Row], core: Optional[core_file.Core], snapshots: _Snapshots,
                     today: datetime.date):
    """Every question names where it came from, and what it names holds it."""
    interviews = {r.cells["id"] for r in brief.valid_rows("Interview")}
    queries = None
    if row is not None and core is not None and core.state == "rows":
        queries = {norm(rec["query"]) for _, rec in core.records
                   if rec["cluster"] == row.cells["cluster"] and rec["lang"] == row.cells["lang"]}
    for r in brief.valid_rows("Questions"):
        v = r.cells
        for column in ("question", "answer_in"):
            if not v[column]:
                brief.add(r.line, column, "пусто")
        problem = _source_problem(v["source"], v["question"], interviews, queries, snapshots, today)
        if problem:
            brief.add(r.line, "source", problem)


def _source_problem(source: str, question: str, interviews, queries, snapshots: _Snapshots, today: datetime.date) -> Optional[str]:
    if not source:
        return "пусто"
    if source == "core":
        return None if queries is None or norm(question) in queries else "вопроса нет среди запросов ядра кластера"
    kind, _, rest = source.partition(":")
    if kind in ("paa", "suggestion") and rest:
        snap, problem = snapshots.get(rest)
        if snap is None:
            return problem
        field = "paa" if kind == "paa" else "suggestions"
        return None if norm(question) in snapshots.texts(rest, field) else f"вопроса нет в {field} снимка"
    if kind == "interview" and rest:
        return None if rest in interviews else f"нет строки Interview {rest}"
    m = AUTHOR_SOURCE.fullmatch(source)
    date = _date(m.group(1)) if m else None
    if date is None:
        return SOURCE_FORMS
    return "дата позже сегодня" if date > today else None


def _check_genre(brief: Brief):
    for r in brief.valid_rows("Genre"):
        for column in ("requirement", "source"):
            if not r.cells[column]:
                brief.add(r.line, column, "пусто")


def _check_form(brief: Brief):
    """History and description rows exist and say why; the legal-note row is the claims' business."""
    if not _table(brief, "Form"):
        return
    rows: Dict[str, md_tables.Row] = {}
    for r in brief.valid_rows("Form"):
        rows.setdefault(r.cells["part"], r)
        if r.cells["present"] not in ("yes", "no"):
            brief.add(r.line, "present", "не yes и не no")
    for part in ("history", "description"):
        if part not in rows:
            brief.add(_header_line(brief, "Form"), "Form", f"нет строки {part}")
    history, description = rows.get("history"), rows.get("description")
    if history and history.cells["present"] == "no" and not history.cells["reason"].startswith("хронологии нет:"):
        brief.add(history.line, "reason", "при no причина начинается с «хронологии нет:»")
    if description and not description.cells["reason"]:
        brief.add(description.line, "reason", "пусто: сверка описания с выдачей")


def _check_ids(brief: Brief, rows: List[md_tables.Row]):
    seen = set()
    for r in rows:
        if not r.cells["id"]:
            brief.add(r.line, "id", "пусто")
        elif r.cells["id"] in seen:
            brief.add(r.line, "id", "повтор")
        seen.add(r.cells["id"])


def _check_interview(brief: Brief, today: datetime.date):
    """A required block without an answer is the step of the page, not a finding of the file."""
    requirements = {spaces(fold(r.cells["requirement"])) for r in brief.valid_rows("Genre")}
    rows = brief.valid_rows("Interview")
    _check_ids(brief, rows)
    for r in rows:
        v = r.cells
        if v["required"] not in ("yes", "no"):
            brief.add(r.line, "required", "не yes и не no")
        elif v["required"] == "yes" and spaces(fold(v["block"])) not in requirements:
            brief.add(r.line, "block", "нет среди Genre.requirement")
        if v["answer"]:
            problem = _manual_problem(v["source"], today)
            if problem:
                brief.add(r.line, "source", problem)


def _manual_problem(source: str, today: datetime.date) -> Optional[str]:
    """Why `source` is not `manual YYYY-MM-DD` with a date not later than today; None when it is."""
    m = MANUAL_SOURCE.fullmatch(source)
    date = _date(m.group(1)) if m else None
    if date is None:
        return "нужен manual YYYY-MM-DD"
    return "дата позже сегодня" if date > today else None


def _check_claims(brief: Brief, today: datetime.date):
    """What a claim holds depends on its status; only `confirmed` reaches the draft."""
    note = next((r for r in brief.valid_rows("Form") if r.cells["part"] == "legal-note"), None)
    rows = brief.valid_rows("Claims")
    _check_ids(brief, rows)
    for r in rows:
        v = r.cells
        status = v["status"]
        if not v["claim"]:
            brief.add(r.line, "claim", "пусто")
        if status not in CLAIM_STATUSES:
            brief.add(r.line, "status", "не " + ", ".join(CLAIM_STATUSES[:-1]) + " или " + CLAIM_STATUSES[-1])
        checked = _date(v["checked"])
        if checked is None:
            brief.add(r.line, "checked", "не дата YYYY-MM-DD")
        elif checked > today:
            brief.add(r.line, "checked", "позже сегодня")
        if status in ("confirmed", "differs"):
            for column in ("quote", "via"):
                if not v[column]:
                    brief.add(r.line, column, f"пусто при {status}")
        if v["via"] and v["via"] not in VIA:
            brief.add(r.line, "via", "не " + ", ".join(VIA[:-1]) + " или " + VIA[-1])
        if not HTTP_URL.fullmatch(v["url"]):
            brief.add(r.line, "url", "не http(s)://")
        if v["archive"] and not HTTP_URL.fullmatch(v["archive"]):
            brief.add(r.line, "archive", "не пуст и не http(s)://")
        if v["legal"] not in ("yes", "no"):
            brief.add(r.line, "legal", "не yes и не no")
        elif v["legal"] == "yes" and not (note and note.cells["reason"]):
            brief.add(r.line, "legal", "нет строки legal-note с текстом в Form")


def _check_images(brief: Brief, today: datetime.date):
    """The plan of the pictures, judged by what the kind asks of it.

    `file`, `alt` and `caption` are not read, and an empty `source` of evidence is no finding: the plan is made at the first
    «да», before the author sends the files, and `check-draft` asks for them when a picture stands in the draft. An
    illustration of the cover or the preview is never in the body, so its prompt and place are checked here or not at all.
    """
    rows = brief.valid_rows("Images")
    _check_ids(brief, rows)
    for r in rows:
        v = r.cells
        kind = v["kind"]
        if kind not in IMAGE_KINDS:
            brief.add(r.line, "kind", "не " + ", ".join(IMAGE_KINDS[:-1]) + " или " + IMAGE_KINDS[-1])
        for column in ("section", "shows"):
            if not v[column]:
                brief.add(r.line, column, "пусто")
        problem = _image_source_problem(kind, v["source"], today)
        if problem:
            brief.add(r.line, "source", problem)
        if kind == "illustration":
            if not v["prompt"]:
                brief.add(r.line, "prompt", "пусто у illustration")
            if v["section"] and v["section"] not in ILLUSTRATION_SECTIONS:
                brief.add(r.line, "section", "не " + ", ".join(ILLUSTRATION_SECTIONS[:-1]) + " или " + ILLUSTRATION_SECTIONS[-1])


def _image_source_problem(kind: str, source: str, today: datetime.date) -> Optional[str]:
    if kind == "evidence":
        return _manual_problem(source, today) if source else None
    expected = IMAGE_SOURCES.get(kind)
    return None if expected is None or source == expected else f"нужен {expected}"


class Step(NamedTuple):
    name: str  # brief · interview · claims · draft · integrate · done
    stale: bool  # the brief is older than the caller's threshold: Queries and Serp are due, the step stays
    violation: Optional[str]


PUBLISHED_DRAFT = "черновик опубликованной страницы (вторая копия текста)"


def step(page_row: md_tables.Row, brief: Optional[Brief], draft_exists: bool, today: datetime.date, max_age: int) -> Step:
    """Where a page is, from its files and the status in the map alone; the one function for CLI and status.

    `page_row` is the row of the page in the map that carries the work, which Located.status_row finds.
    """
    status = page_row.cells["status"]
    stale = bool(brief and brief.date and (today - brief.date).days > max_age)
    if draft_exists:
        published = status == "published"
        return Step("done" if published else "integrate", stale, PUBLISHED_DRAFT if published else None)
    if status in ("draft", "published"):
        return Step("done", stale, None)
    if brief is None:
        return Step("brief", False, None)
    answered, required = interview_progress(brief)
    if answered < required:
        return Step("interview", stale, None)
    if not any(r.cells["status"] == "confirmed" for r in brief.valid_rows("Claims")):
        return Step("claims", stale, None)
    return Step("draft", stale, None)


def interview_progress(brief: Brief) -> Tuple[int, int]:
    """(required blocks answered, required blocks)."""
    required = [r for r in brief.valid_rows("Interview") if r.cells["required"] == "yes"]
    return sum(1 for r in required if r.cells["answer"]), len(required)


def started_page(m: map_file.MapFile, located: "Located") -> Optional[str]:
    """The first page of the map, in its order, that has a brief in any working copy and is still planned there: work in
    progress goes before a new page."""
    for r in m.valid_rows("Pages"):
        v = r.cells
        if v["kind"] in map_file.KB_KINDS and located.briefs.get(v["cluster"]) and located.status_row(r).cells["status"] == "planned":
            return v["page"]
    return None


def draft_slug(url: str) -> str:
    """The name of a draft file: the last segment of the page address; empty for a root."""
    return urllib.parse.urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]


def worktree_roots(stdout: str) -> List[Path]:
    """Working copies named by `git worktree list --porcelain`, in its order (the main one first); a bare entry has no files."""
    roots: List[Path] = []
    current: Optional[Path] = None
    bare = False
    for line in stdout.splitlines() + [""]:
        if line.startswith("worktree "):
            current, bare = Path(line[len("worktree "):]), False
        elif line == "bare":
            bare = True
        elif line == "" and current is not None:
            if not bare:
                roots.append(current)
            current = None
    return roots


class Found(NamedTuple):
    root: Path  # the working copy the file lives in
    path: Path


class Located:
    """Briefs by cluster and drafts by file stem across the working copies, the current one first."""

    def __init__(self, root: Optional[Path] = None):
        self.root = root
        self.briefs: Dict[str, List[Found]] = {}
        self.drafts: Dict[str, List[Found]] = {}
        self._maps: Dict[Path, Optional[map_file.MapFile]] = {}

    def status_row(self, row: md_tables.Row) -> md_tables.Row:
        """The row of the page in the map of the working copy that carries its work: the copy of its brief, else of its draft.

        The procedure sets the status `draft` in the copy it works in, so the current root, which merged nothing yet, still
        says `planned`; read there, a page waiting for the deploy would be named a step it passed. The row `row` itself
        stands where the work is in the current root, in no copy, or where the map of the copy cannot be read.
        """
        v = row.cells
        if v["kind"] not in map_file.KB_KINDS:
            return row
        copies = self.briefs.get(v["cluster"]) or self.drafts.get(draft_slug(v["url"]), [])
        if not copies:
            return row
        copy = copies[0].root
        if self.root is not None and Path(copy).resolve() == Path(self.root).resolve():
            return row
        m = self._map(copy)
        theirs = next((r for r in m.valid_rows("Pages") if (r.cells["page"], r.cells["lang"]) == (v["page"], v["lang"])), None) if m else None
        return theirs or row

    def _map(self, copy: Path) -> Optional[map_file.MapFile]:
        if copy not in self._maps:
            try:
                self._maps[copy] = map_file.parse((Path(copy) / map_file.REL).read_bytes().decode("utf-8-sig"))
            except (OSError, UnicodeDecodeError):
                self._maps[copy] = None
        return self._maps[copy]

    @property
    def findings(self) -> List[Tuple[str, str]]:
        """(file, reason) for each page held by more than one working copy: where to continue is then the author's word."""
        found = []
        for directory, pages in ((REL_DIR, self.briefs), (DRAFT_DIR, self.drafts)):
            for name in sorted(pages):
                copies = pages[name]
                if len(copies) > 1:
                    found.append((f"{directory}/{name}.md", f"в {len(copies)} рабочих копиях: " + ", ".join(str(c.root) for c in copies)))
        return found


def locate(root: Path, worktrees: List[Path]) -> Located:
    """Every brief and draft of the project; `worktrees` is what the caller read from git, an empty list means `root` only."""
    located = Located(Path(root))
    seen = set()
    for copy in [Path(root), *map(Path, worktrees)]:
        key = copy.resolve()
        if key in seen or not copy.is_dir():
            continue
        seen.add(key)
        for directory, pages in ((REL_DIR, located.briefs), (DRAFT_DIR, located.drafts)):
            folder = copy / directory
            try:
                names = sorted(folder.iterdir()) if folder.is_dir() else []
            except OSError:  # a folder nobody may list holds no page for this run
                continue
            for path in names:
                m = SLUG_MD.fullmatch(path.name)
                if m and path.is_file():
                    pages.setdefault(m.group(1), []).append(Found(copy, path))
    return located


def source_addresses(root: Path, worktrees: List[Path]) -> List[str]:
    """The source addresses of every brief of the project, in every working copy.

    The scan of a staged diff sees lines, not tables, so the addresses of the claims come from the briefs themselves;
    a brief that cannot be read has none, and its lines are scanned by the whole rule.
    """
    found: List[str] = []
    for copies in locate(root, worktrees).briefs.values():
        for copy in copies:
            try:
                found += claim_addresses(parse(copy.path.read_bytes().decode("utf-8-sig")))
            except (OSError, UnicodeDecodeError):
                continue
    return found
