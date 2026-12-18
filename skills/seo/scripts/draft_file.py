"""draft_file — the one reader and checker of an article draft, docs/seo/drafts/<slug>.md.

A draft is a file in the content format of the project (frontmatter and a Markdown body with HTML blocks), so that
moving it into the project is a copy. What the skill asks of the parts: ../references/article-form.md; where the
file lives: ../references/contract.md §Layout; the rules of the check: §Draft file, and what they read from the
brief: §Brief file. A finding is (line, field, reason); line 0 is the whole file. The module prints and writes
nothing, and imports neither seo_status nor a CLI script.

The parts of an article are found by position, never by name: the project's heading names win over the form's.
The one exception is a history section that the brief does not promise, which only a name can give away.
"""
import bisect
import datetime
import html
import os
import re
import struct
import unicodedata
import urllib.parse
from collections import Counter
from pathlib import Path
from typing import BinaryIO, Dict, List, NamedTuple, Optional, Tuple

import brief_file
import map_file
import md_tables

Finding = Tuple[int, Optional[str], str]

SHINGLE = 8
REPEAT_SHARE = 0.5
HISTORY_STEMS = ("истори", "історі", "histor")
# What a history heading may say besides the stem («История вопроса», «Краткая история темы»); any other word names a topic.
HISTORY_FILLER = frozenset(("вопроса", "вопрос", "темы", "тема", "краткая", "коротко", "и", "питання", "теми", "коротка", "і",
                            "of", "the", "a", "an", "brief", "short", "question", "topic", "and"))

DEFAULT_STATIC = "public"
# Where the redirect links of a project live (nx-p: `/go/<partner>`): they leave the site and are not internal links.
# `check-draft --redirect-prefix` names another directory; ../references/contract.md §Draft file.
DEFAULT_REDIRECTS = ("/go/",)
# The words of a name a camera, a phone or a screenshot tool gives; `am` and `pm` are the 12-hour clock of macOS in English.
GENERIC_WORDS = frozenset(("img", "image", "photo", "picture", "screenshot", "screen", "shot", "dsc", "pxl", "wa", "untitled",
                           "снимок", "экрана", "фото", "at", "в", "am", "pm"))
LETTERS = re.compile(r"[^\W\d_]+")

FRONT_KEY = re.compile(r"([A-Za-z_][\w-]*):[ \t]*(.*)")
BLOCK_SCALAR = re.compile(r"[>|](?:[1-9][+-]?|[+-][1-9]?)?")  # `>-`, `|`, `>2+`: the value is the indented lines below
LIST_ITEM_KEY = re.compile(r"( *)- +([A-Za-z_][\w-]*):[ \t]*(.*)")
ITEM_KEY = re.compile(r"( *)([A-Za-z_][\w-]*):[ \t]*(.*)")
FENCE = re.compile(r"\s*(```|~~~)")
MD_HEADING = re.compile(r"(#{2,6})[ \t]+(.+?)[ \t]*")
HTML_HEADING = re.compile(r"<h([2-6])\b([^>]*)>(.*?)</h\1\s*>", re.I | re.S)
ID_ATTR = re.compile(r"""\bid\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.I)
HTML_LINK = re.compile(r"""<a\b[^>]*?\bhref\s*=\s*(?:"([^"]*)"|'([^']*)')[^>]*>(.*?)</a\s*>""", re.I | re.S)
MD_LINK = re.compile(r"""(?<!!)\[((?:[^\[\]]|\[[^\[\]]*\])*)\]\(\s*<?([^)\s>]+)>?(?:\s+(?:"[^"]*"|'[^']*'))?\s*\)""")
HTML_IMG = re.compile(r"<img\b[^>]*>", re.I)
MD_IMG = re.compile(r"""!\[([^\]]*)\]\(\s*<?([^)\s>]+)>?(?:\s+(?:"[^"]*"|'[^']*'))?\s*\)""")
LIST_ITEM = re.compile(r"<li\b([^>]*)>(.*?)</li\s*>", re.I | re.S)
NUMBERED = re.compile(r"\s*(\d+)[.)]\s+(.*)")
BARE_URL = re.compile(r"""https?://[^\s<>)"']+""")
FOOTNOTE_TEXT = re.compile(r"\[\d+\]")

MONTHS = {
    **{m: i for i, m in enumerate(("января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября",
                                   "октября", "ноября", "декабря"), 1)},
    **{m: i for i, m in enumerate(("січня", "лютого", "березня", "квітня", "травня", "червня", "липня", "серпня", "вересня",
                                   "жовтня", "листопада", "грудня"), 1)},
    **{m: i for i, m in enumerate(("january", "february", "march", "april", "may", "june", "july", "august", "september",
                                   "october", "november", "december"), 1)},
}
_MONTH = "|".join(sorted(MONTHS, key=len, reverse=True))
DATE_FORMS = (
    (re.compile(r"(\d{4})-(\d{2})-(\d{2})"), lambda g: (g[0], g[1], g[2])),
    (re.compile(r"(\d{1,2})\.(\d{1,2})\.(\d{4})"), lambda g: (g[2], g[1], g[0])),
    (re.compile(rf"(\d{{1,2}})\s+({_MONTH})\s+(\d{{4}})", re.I), lambda g: (g[2], MONTHS[g[1].lower()], g[0])),
    (re.compile(rf"({_MONTH})\s+(\d{{1,2}}),?\s+(\d{{4}})", re.I), lambda g: (g[2], MONTHS[g[0].lower()], g[1])),
)


class Heading(NamedTuple):
    level: int
    text: str
    line: int
    anchor: str


class Link(NamedTuple):
    href: str
    text: str
    line: int


class Image(NamedTuple):
    src: str
    alt: str
    line: int
    frontmatter: bool = False  # an item of a list in the frontmatter, not an image of the body


class Item(NamedTuple):
    """A bibliography item: the `id` a footnote points at (None for a numbered Markdown line), its address, its place."""
    id: Optional[str]
    line: int
    number: Optional[int]
    address: str


class Question(NamedTuple):
    text: str
    line: int
    end: int  # the line past its answer


class Paragraph(NamedTuple):
    line: int
    shingles: frozenset


class Other(NamedTuple):
    """A page to compare a draft with: another draft or a file of the project's content directory."""
    label: str
    name: str
    draft: "Draft"


def plain(text: str) -> str:
    """The text a reader sees: no tags, no inline Markdown, entities decoded, spaces collapsed."""
    text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\[((?:[^\[\]]|\[[^\[\]]*\])*)\]\([^)]*\)", r"\1", text)
    text = html.unescape(re.sub(r"<[^>]+>", "", text))
    return " ".join(re.sub(r"[*`]|~~", "", text).split())


def anchor(text: str, seen: Optional[Dict[str, int]] = None) -> str:
    """The id github-slugger gives a heading, which is how Astro ids them; `seen` carries the repeats."""
    seen = {} if seen is None else seen
    base = "".join(c for c in text.lower() if c in "-_ " or unicodedata.category(c)[0] in "LMN").replace(" ", "-")
    slug = base
    while slug in seen:
        seen[base] += 1
        slug = f"{base}-{seen[base]}"
    seen[slug] = 0
    return slug


def find_date(text: str) -> Optional[datetime.date]:
    for pattern, order in DATE_FORMS:
        for m in pattern.finditer(text):
            year, month, day = order(m.groups())
            try:
                return datetime.date(int(year), int(month), int(day))
            except ValueError:
                continue
    return None


def _attr(tag: str, name: str) -> str:
    m = re.search(rf"""\b{name}\s*=\s*(?:"([^"]*)"|'([^']*)')""", tag, re.I)
    if not m:
        return ""
    return html.unescape(m.group(1) if m.group(1) is not None else m.group(2))


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1].replace('\\"', '"') if value[0] == '"' else value[1:-1]
    return value


def _scalar(raw: str, body: List[str]) -> Optional[str]:
    """The text of a frontmatter value written as `raw` on its key line and the non-blank indented lines `body` below it.

    None for a list, a mapping and a block scalar with nothing in it: a value that cannot be read takes no part in a comparison.
    """
    if BLOCK_SCALAR.fullmatch(raw):
        return (" " if raw[0] == ">" else "\n").join(body) or None
    if not raw:
        if not body or body[0].startswith("-") or ITEM_KEY.fullmatch(body[0]):
            return None
        return " ".join(body)
    return _unquote(" ".join([raw, *body]))


def _first_address(text: str) -> str:
    found = [(m.start(), html.unescape(m.group(1) if m.group(1) is not None else m.group(2))) for m in HTML_LINK.finditer(text)]
    found += [(m.start(), m.group(2)) for m in MD_LINK.finditer(text)]
    if found:
        return min(found)[1]
    bare = BARE_URL.search(text)
    return bare.group(0) if bare else ""


class Draft:
    """The parts of a draft file. Line numbers are the file's own; the frontmatter and fenced code are blanked for the scans."""

    def __init__(self, text: str):
        self.lines = text.splitlines()
        self.frontmatter: Dict[str, str] = {}
        self.fm_where: Dict[str, int] = {}
        self.fm_end = 0
        self.headings: List[Heading] = []
        self.links: List[Link] = []
        self.images: List[Image] = []
        self.comments: List[int] = []
        self.items: List[Item] = []
        self.check_date: Optional[Tuple[int, datetime.date]] = None
        self.findings: List[Finding] = []
        self._paragraphs: Optional[List[Paragraph]] = None
        self._parse()

    def add(self, line: int, field: Optional[str], reason: str):
        self.findings.append((line, field, reason))

    @property
    def h2(self) -> List[Heading]:
        return [h for h in self.headings if h.level == 2]

    @property
    def bibliography(self) -> Optional[Heading]:
        """The last H2 when there is a section before it: a draft of one section has no bibliography."""
        h2 = self.h2
        return h2[-1] if len(h2) >= 2 else None

    def section_end(self, heading: Heading) -> int:
        """The line past the section of an H2."""
        later = [h.line for h in self.h2 if h.line > heading.line]
        return later[0] if later else len(self.lines) + 1

    @property
    def intro(self) -> str:
        h2 = self.h2
        end = h2[0].line if h2 else len(self.lines) + 1
        return "\n".join(self.masked[self.fm_end:end - 1]).strip()

    @property
    def questions(self) -> List[Question]:
        """The H3 of the first section: a question and the lines of its answer."""
        h2 = self.h2
        if not h2:
            return []
        end = self.section_end(h2[0])
        found = [h for h in self.headings if h.level == 3 and h2[0].line < h.line < end]
        return [Question(h.text, h.line, found[i + 1].line if i + 1 < len(found) else end) for i, h in enumerate(found)]

    def paragraphs(self) -> List[Paragraph]:
        """Prose blocks that can repeat another page: not headings, quotes, tables or the bibliography."""
        if self._paragraphs is None:
            self._paragraphs = self._find_paragraphs()
        return self._paragraphs

    def text(self) -> str:
        """Everything a reader sees, in one line of words: for finding a sentence that has to be there."""
        return brief_file.spaces(brief_file.fold(plain(" ".join(self.masked))))

    # ---- parsing

    def _parse(self):
        self._frontmatter()
        self.masked, nocode = [], []
        fenced = False
        for n, line in enumerate(self.lines, 1):
            if FENCE.match(line):
                fenced = not fenced
                nocode.append("")
            else:
                nocode.append("" if fenced else line)
            self.masked.append("" if n <= self.fm_end or fenced or FENCE.match(line) else line)
        body = "\n".join(self.masked)
        starts = [0] + [i + 1 for i, c in enumerate(body) if c == "\n"]

        def line_at(pos: int) -> int:
            return bisect.bisect_right(starts, pos)

        self._headings()
        links = [(m.start(), Link(html.unescape(m.group(1) if m.group(1) is not None else m.group(2)), plain(m.group(3)), line_at(m.start())))
                 for m in HTML_LINK.finditer(body)]
        links += [(m.start(), Link(m.group(2), plain(m.group(1)), line_at(m.start()))) for m in MD_LINK.finditer(body)]
        self.links = [link for _, link in sorted(links)]
        images = [(m.start(), Image(_attr(m.group(0), "src"), _attr(m.group(0), "alt"), line_at(m.start()))) for m in HTML_IMG.finditer(body)]
        images += [(m.start(), Image(m.group(2), m.group(1), line_at(m.start()))) for m in MD_IMG.finditer(body)]
        self.images += [image for _, image in sorted(images)]
        unfenced = "\n".join(nocode)
        self.comments = [unfenced.count("\n", 0, m.start()) + 1 for m in re.finditer("<!--", unfenced)]
        self._bibliography()

    def _frontmatter(self):
        if not self.lines or self.lines[0].strip() != "---":
            return
        end = next((i for i in range(1, len(self.lines)) if self.lines[i].strip() == "---"), None)
        if end is None:
            return
        i = 1
        while i < end:
            m = FRONT_KEY.fullmatch(self.lines[i].rstrip())
            if not m:
                i += 1
                continue
            below = i + 1
            while below < end and (not self.lines[below].strip() or self.lines[below][0] in " \t"):
                below += 1
            value = _scalar(m.group(2).strip(), [l.strip() for l in self.lines[i + 1:below] if l.strip()])
            if value:
                self.frontmatter[m.group(1)] = value
                self.fm_where[m.group(1)] = i + 1
            i = below
        self.fm_end = end + 1
        self._frontmatter_images(end)

    def _frontmatter_images(self, end: int):
        """The items of nested lists that carry a `src`, with the `alt` beside it: nx-p keeps the evidence of its how-it-was-made
        block in `screens:` of the frontmatter and none in the body. An item's keys share the column of its first key; a line
        left of that column closes the item."""
        item: Dict[str, Tuple[int, str]] = {}
        column = -1

        def flush():
            if item.get("src", (0, ""))[1]:
                self.images.append(Image(item["src"][1], item.get("alt", (0, ""))[1], item["src"][0], True))
            item.clear()

        for i in range(1, end):
            raw = self.lines[i].rstrip()
            start = LIST_ITEM_KEY.fullmatch(raw)
            key = ITEM_KEY.fullmatch(raw)
            if start:
                flush()
                column = start.start(2)
                item[start.group(2)] = (i + 1, _unquote(start.group(3)))
            elif key and key.start(2) == column:
                item[key.group(2)] = (i + 1, _unquote(key.group(3)))
            elif raw.strip() and not raw.lstrip().startswith("#") and len(raw) - len(raw.lstrip()) < column:
                flush()
                column = -1
        flush()

    def _headings(self):
        seen: Dict[str, int] = {}
        for n, line in enumerate(self.masked, 1):
            m = MD_HEADING.fullmatch(line.rstrip())
            found = [(len(m.group(1)), re.sub(r"[ \t]+#+$", "", m.group(2)), "")] if m else []
            if not found:
                found = [(int(h.group(1)), h.group(3), h.group(2)) for h in HTML_HEADING.finditer(line)]
            for level, raw, attrs in found:
                text = plain(raw)
                explicit = ID_ATTR.search(attrs)
                ident = (explicit.group(1) if explicit.group(1) is not None else explicit.group(2)) if explicit else anchor(text, seen)
                self.headings.append(Heading(level, text, n, ident))

    def _bibliography(self):
        last = self.bibliography
        if last is None:
            return
        first = last.line + 1
        section = "\n".join(self.masked[first - 1:])
        for m in LIST_ITEM.finditer(section):
            ident = _attr(m.group(1), "id") or None
            self.items.append(Item(ident, first + section.count("\n", 0, m.start()), None, _first_address(m.group(2))))
        for n in range(first, len(self.lines) + 1):
            m = NUMBERED.fullmatch(self.masked[n - 1])
            if m:
                self.items.append(Item(None, n, int(m.group(1)), _first_address(m.group(2))))
        self.items.sort(key=lambda i: i.line)
        top = self.items[0].line if self.items else len(self.lines) + 1
        for n in range(first, top):
            date = find_date(self.masked[n - 1])
            if date is not None:
                self.check_date = (n, date)
                break

    def _find_paragraphs(self) -> List[Paragraph]:
        bib = self.bibliography
        stop = bib.line if bib else len(self.lines) + 1
        found: List[Paragraph] = []
        current: List[str] = []
        start = 0
        quoted = tabled = False

        def flush():
            words = _words(" ".join(current))
            if len(words) >= SHINGLE:
                found.append(Paragraph(start, frozenset(tuple(words[i:i + SHINGLE]) for i in range(len(words) - SHINGLE + 1))))
            current.clear()

        for n in range(self.fm_end + 1, stop):
            line = self.masked[n - 1].strip()
            low = line.lower()
            if quoted or tabled:
                quoted = quoted and "</blockquote" not in low
                tabled = tabled and "</table" not in low
                continue
            if "<blockquote" in low or "<table" in low:
                flush()
                quoted = "<blockquote" in low and "</blockquote" not in low
                tabled = "<table" in low and "</table" not in low
                continue
            if not line:
                flush()
                continue
            if line.startswith(("#", "|", ">")) or re.match(r"<h[1-6]\b", low) or "<summary" in low:
                flush()
                continue
            if not current:
                start = n
            current.append(line)
        flush()
        return found


def _words(text: str) -> List[str]:
    text = re.sub(r"\]\([^)]*\)", " ", text)
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    return re.findall(r"[^\W_]+", brief_file.fold(text))


def parse(text: str) -> Draft:
    return Draft(text)


def summary(draft: Draft) -> Tuple[int, int]:
    """(questions, bibliography items): the first line of a check, with the internal links the caller adds."""
    return len(draft.questions), len(draft.items)


def internal_links(draft: Draft, m: map_file.MapFile, row: md_tables.Row,
                   redirects: Tuple[str, ...] = DEFAULT_REDIRECTS) -> List[Tuple[Link, str]]:
    """Links of the text, bibliography apart, that lead to another page of the map, with that page.

    A path or a host of the language's Site is internal; a `redirects` directory, an anchor and any other host are not.
    Addresses are compared as the map reconciliation does, so `www.` and a trailing slash make no second page.
    """
    lang = row.cells["lang"]
    hosts = map_file.site_hosts(m)
    pages: Dict[Tuple[str, str], str] = {}
    for r in m.valid_rows("Pages"):
        where = map_file.address(r.cells["url"], r.cells["lang"], hosts) if r.cells["lang"] == lang else None
        if where:
            pages[(where[0], map_file.path_key(where[1]))] = r.cells["page"]
    bib = draft.bibliography
    found = []
    for link in draft.links:
        if bib and link.line >= bib.line:
            continue
        key = _internal(link.href, lang, hosts, redirects)
        page = pages.get(key) if key else None
        if page and page != row.cells["page"]:
            found.append((link, page))
    return found


def _internal(href: str, lang: str, hosts, redirects: Tuple[str, ...]) -> Optional[Tuple[str, str]]:
    if not href or href.startswith(("#", *redirects)):
        return None
    parts = urllib.parse.urlsplit(href)
    if parts.scheme not in ("", "http", "https"):
        return None
    url = parts.path if not parts.netloc else f"{parts.scheme or 'https'}://{parts.netloc}{parts.path}"
    where = map_file.address(url, lang, hosts)
    return (where[0], map_file.path_key(where[1])) if where else None


def check(draft: Draft, name: str, brief: brief_file.Brief, m: map_file.MapFile, page_row: md_tables.Row,
          others: List[Other], deny: Optional[List[str]], today: datetime.date,
          root: Optional[Path] = None, static: str = DEFAULT_STATIC, content: Optional[str] = None,
          redirects: Tuple[str, ...] = DEFAULT_REDIRECTS):
    """The rules of ../references/contract.md §Draft file that read the brief, the map and the other pages; findings go to `draft.findings`.

    `name` is the file name of the draft, `others` the pages to compare with, `deny` None for a project without deny.txt.
    `root` is the project the images are looked up in, from its root and, for a site-absolute address, from `static` (a
    directory under it); None leaves the files alone and checks only what the text and the brief say. `content` is the
    content directory of the project, from its root: where a relative address is looked up as well (`_image_path`).
    `redirects` are the directories of links that leave the site.
    """
    _check_frontmatter(draft, name)
    for line in draft.comments:
        draft.add(line, "comment", "HTML-комментарий")
    if not draft.h2:
        draft.add(0, "headings", "нет ни одного раздела H2")
    else:
        _check_structure(draft, brief)
        _check_questions(draft, brief)
        _check_links(draft, brief, m, page_row, redirects)
        _check_bibliography(draft, brief, today)
        _check_interview(draft, brief)
    _check_images(draft, brief, root, static, content)
    _check_others(draft, name, others)
    text = "\n".join(draft.lines)
    addresses = [form for item in draft.items if item.address for form in (item.address, html.escape(item.address, quote=False))]
    for line, field, reason in brief_file.deny_findings(text, deny, "deny.txt") + brief_file.personal_findings(text, addresses):
        draft.add(line, field, reason)


def _check_frontmatter(draft: Draft, name: str):
    if not draft.fm_end:
        draft.add(0, "frontmatter", "нет заголовка данных")
        return
    for key in ("title", "description", "slug"):
        if key not in draft.frontmatter:
            draft.add(0, "frontmatter", f"нет {key}")
    stem = name.rsplit(".", 1)[0]
    if "slug" in draft.frontmatter and draft.frontmatter["slug"] != stem:
        draft.add(draft.fm_where["slug"], "slug", f"не равен имени файла ({name})")
    title, description = draft.frontmatter.get("title"), draft.frontmatter.get("description")
    if title and description and brief_file.spaces(brief_file.fold(title)) == brief_file.spaces(brief_file.fold(description)):
        draft.add(draft.fm_where["description"], "description", "равен title")


def _is_history_heading(text: str) -> bool:
    """Whether a heading is about history and nothing else: «История установки приложения» is the substance of a page
    that tells how to install an app, and a name is all a rule here can go by."""
    words = LETTERS.findall(brief_file.fold(text))
    stems = [w for w in words if any(w.startswith(stem) for stem in HISTORY_STEMS)]
    return bool(stems) and all(w in HISTORY_FILLER for w in words if w not in stems)


def _history_promised(brief: brief_file.Brief) -> bool:
    return any(r.cells["part"] == "history" and r.cells["present"] == "yes" for r in brief.valid_rows("Form"))


def _regions(draft: Draft, brief: brief_file.Brief):
    """(history H2 or None, the H2 of the substance, the lines (first, past last) of the substance)."""
    h2, bib = draft.h2, draft.bibliography
    history = h2[1] if _history_promised(brief) and len(h2) >= 4 else None
    first = 2 if history else 1
    substance = h2[first:-1] if bib else h2[first:]
    start = substance[0].line if substance else 0
    return history, substance, (start, bib.line if bib else len(draft.lines) + 1)


def _check_structure(draft: Draft, brief: brief_file.Brief):
    h2, bib = draft.h2, draft.bibliography
    if not draft.intro:
        draft.add(h2[0].line, "intro", "нет вступления")
    if not draft.questions:
        draft.add(h2[0].line, "questions", "в первом разделе нет вопроса")
    history, substance, _ = _regions(draft, brief)
    promised = _history_promised(brief)
    if promised and history is None:
        draft.add(0, "history", "нет раздела истории при history = yes")
    if not promised and len(h2) >= 3 and _is_history_heading(h2[1].text):
        draft.add(h2[1].line, "history", "раздел истории при history = no")
    if not substance:
        draft.add(0, "substance", "нет раздела по существу")
    previous = 1
    for h in draft.headings:
        if h.level > previous + 1:
            draft.add(h.line, "headings", f"пропуск уровня: H{previous} → H{h.level}")
        previous = h.level
    if bib is None:
        draft.add(0, "bibliography", "нет последнего раздела с библиографией")
    elif not draft.items:
        draft.add(bib.line, "bibliography", "последний раздел — не библиография: нет нумерованного списка")


def _check_questions(draft: Draft, brief: brief_file.Brief):
    """A question of the draft is one of the brief, and its answer leads by an anchor into the substance."""
    known = {brief_file.norm(r.cells["question"]) for r in brief.valid_rows("Questions")}
    _, substance, (start, stop) = _regions(draft, brief)
    anchors = {h.anchor for h in draft.headings if start and start <= h.line < stop}
    for q in draft.questions:
        if brief_file.norm(q.text) not in known:
            draft.add(q.line, "questions", "вопроса нет в Questions")
        targets = [urllib.parse.unquote(l.href[1:]) for l in draft.links
                   if q.line <= l.line < q.end and l.href.startswith("#") and not FOOTNOTE_TEXT.fullmatch(l.text)]
        if not targets:
            draft.add(q.line, "questions", "ответ без якоря на раздел «Сути»")
        elif not any(t in anchors for t in targets):
            draft.add(q.line, "questions", "якорь не на заголовок «Сути»")


def _check_links(draft: Draft, brief: brief_file.Brief, m: map_file.MapFile, row: md_tables.Row, redirects: Tuple[str, ...]):
    """Internal links and the Links of the brief agree by target and anchor."""
    page, lang = row.cells["page"], row.cells["lang"]
    wanted = {r.cells["to"]: r.cells["anchor"] for r in brief.valid_rows("Links") if r.cells["lang"] == lang}
    used: Dict[str, List[Link]] = {}
    for link, target in internal_links(draft, m, row, redirects):
        used.setdefault(target, []).append(link)
        if target not in wanted:
            draft.add(link.line, "links", f"ссылка на страницу карты {target} вне Links")
    for to, text in wanted.items():
        if to not in used:
            draft.add(0, "links", f"связь {page} → {to} без ссылки в тексте")
        elif not any(brief_file.norm(l.text) == brief_file.norm(text) for l in used[to]):
            draft.add(used[to][0].line, "links", f"анкор ссылки на {to} не «{text}»")


def _normal_address(address: str) -> str:
    return address.strip().rstrip("/")


def _check_bibliography(draft: Draft, brief: brief_file.Brief, today: datetime.date):
    """Footnotes, items, the date of the check and the legal note."""
    bib = draft.bibliography
    if bib is None:
        return
    if draft.check_date is None:
        draft.add(bib.line, "bibliography", "нет строки с датой проверки над списком")
    elif draft.check_date[1] > today:
        draft.add(draft.check_date[0], "bibliography", "дата проверки позже сегодня")
    ids = {i.id for i in draft.items if i.id}
    cited = set()
    for link in draft.links:
        if link.line >= bib.line or not link.href.startswith("#"):
            continue
        target = urllib.parse.unquote(link.href[1:])
        if target in ids:
            cited.add(target)
        elif FOOTNOTE_TEXT.fullmatch(link.text):
            draft.add(link.line, "bibliography", f"сноска на {target} без пункта")
    claims = [r.cells for r in brief.valid_rows("Claims") if r.cells["status"] == "confirmed"]
    confirmed = {_normal_address(a) for c in claims for a in (c["url"], c["archive"]) if a}
    for item in draft.items:
        label = item.id or (f"№{item.number}" if item.number else f"в строке {item.line}")
        if item.id is None:
            draft.add(item.line, "bibliography", "пункт без id: сноске некуда вести")
        elif item.id not in cited:
            draft.add(item.line, "bibliography", f"пункт {item.id} не процитирован")
        if not item.address or _normal_address(item.address) not in confirmed:
            draft.add(item.line, "bibliography", f"адрес пункта {label} не из утверждений confirmed")
    note = next((r.cells["reason"] for r in brief.valid_rows("Form") if r.cells["part"] == "legal-note"), "")
    if any(c["legal"] == "yes" for c in claims) and brief_file.spaces(brief_file.fold(note)) not in draft.text():
        draft.add(0, "legal-note", "в черновике нет текста legal-note из brief")


def _check_interview(draft: Draft, brief: brief_file.Brief):
    for r in brief.valid_rows("Interview"):
        if r.cells["required"] == "yes" and not r.cells["answer"]:
            draft.add(0, "interview", f"обязательный блок «{r.cells['block']}» без ответа")


def _image_key(address: str, static: str) -> str:
    """An image address as the draft and the Images table may both write it: no `./`, no leading slash, no static directory."""
    key = re.sub(r"^(?:\./)+", "", address.strip()).lstrip("/")
    prefix = static.strip("/") + "/"
    return key[len(prefix):] if static.strip("/") and key.startswith(prefix) else key


def _is_relative(path: str) -> bool:
    return path.startswith(".")


def _image_path(src: str, root: Path, static: str, content: Optional[str] = None) -> Optional[Path]:
    """The file an address stands for: from the project root, for a site-absolute address also from `static`, and for one
    that starts with a dot also from `content`, the directory the draft moves to by copy: an address of the project's
    format such as `../../assets/x.png` points at a file from there only.

    An address with a scheme is not a file of the project, and no path leaves the project root.
    """
    parts = urllib.parse.urlsplit(src)
    if parts.scheme or parts.netloc:
        return None
    rel = urllib.parse.unquote(parts.path)
    candidates = [rel.lstrip("/")]
    if rel.startswith("/") and static.strip("/"):
        candidates.append(f"{static.strip('/')}/{rel.lstrip('/')}")
    if content and _is_relative(rel):
        candidates.append(f"{content.strip('/')}/{rel}")
    base = Path(os.path.normpath(root))
    for candidate in candidates:
        path = Path(os.path.normpath(base / candidate))
        if base in path.parents and path.is_file():
            return path
    return None


def is_generic_name(name: str) -> bool:
    """Whether a file name says nothing about the picture: without digits, dates and signs it is only words of
    GENERIC_WORDS, or nothing (`1.png`, `2026-11-04.png`)."""
    stem = name.rsplit(".", 1)[0]
    return all(word in GENERIC_WORDS for word in LETTERS.findall(stem.casefold()))


def _check_images(draft: Draft, brief: brief_file.Brief, root: Optional[Path], static: str, content: Optional[str] = None):
    """Each image of the body and of the frontmatter against the Images table by file, the files of the project and the rules of its kind.

    An image of a frontmatter list lies above the first section, so the place rule alone would pass it anywhere: the kind
    rules in `_check_image_row` read where the image stands.
    """
    rows = {}
    for r in brief.valid_rows("Images"):
        rows.setdefault(_image_key(r.cells["file"], static), r)
    h2 = draft.h2
    for image in draft.images:
        row = rows.get(_image_key(image.src, static))
        if row is None:
            draft.add(image.line, "images", "картинки нет в Images")
        else:
            _check_image_row(draft, image, row, h2[0].line if h2 else None)
        if not image.alt.strip():
            draft.add(image.line, "alt", "пусто")
        name = urllib.parse.unquote(urllib.parse.urlsplit(image.src).path).rsplit("/", 1)[-1]
        if name and is_generic_name(name):
            draft.add(image.line, "images", f"общее имя файла: {name}")
        if root is None:
            continue
        path = _image_path(image.src, Path(root), static, content)
        if path is None:
            tried = f", ни от {content.strip('/')}/" if content and _is_relative(urllib.parse.urlsplit(image.src).path) else ""
            draft.add(image.line, "images", f"файла нет ни от корня проекта, ни от {static.strip('/')}/{tried}")
        elif has_metadata(path):
            draft.add(image.line, "images", "в файле блок метаданных EXIF: удалить до записи")


def _check_image_row(draft: Draft, image: Image, row: md_tables.Row, first_section: Optional[int]):
    """What the kind of the row asks of the image: a manual source for evidence, the layout source for a diagram, a prompt and
    a place in the intro for an illustration. A list of the frontmatter holds the author's evidence, never an illustration."""
    v = row.cells
    where = f"Images brief:{row.line}"
    if v["kind"] not in brief_file.IMAGE_KINDS:
        draft.add(image.line, "images", f"{where}: kind не evidence, diagram или illustration")
    elif v["kind"] == "evidence" and not brief_file.MANUAL_SOURCE.fullmatch(v["source"]):
        draft.add(image.line, "images", f"{where}: evidence без source вида manual YYYY-MM-DD")
    elif v["kind"] == "diagram" and v["source"] != brief_file.IMAGE_SOURCES["diagram"]:
        draft.add(image.line, "images", f"{where}: diagram без source layout")
    elif v["kind"] == "illustration":
        if not v["prompt"]:
            draft.add(image.line, "images", f"{where}: illustration без prompt")
        if image.frontmatter:
            draft.add(image.line, "images", f"{where}: illustration в списке заголовка данных — ей место во вступлении, на обложке или в превью")
        elif first_section is not None and image.line > first_section:
            draft.add(image.line, "images", f"{where}: illustration ниже первого раздела — ей место во вступлении, на обложке или в превью")


def has_metadata(path: Path) -> bool:
    """Whether a JPEG, PNG or WebP file holds an EXIF block, found by its signature; the block is not parsed.

    Any other format, a cut file and one that cannot be read have none: the check names the fact of a block, and the
    author removes it with their own tool.
    """
    try:
        with open(path, "rb") as f:
            head = f.read(12)
            if head.startswith(b"\xff\xd8\xff"):
                return _jpeg_exif(f)
            if head.startswith(b"\x89PNG\r\n\x1a\n"):
                return _png_exif(f)
            if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
                return _webp_exif(f)
    except OSError:
        pass
    return False


def _jpeg_exif(f: BinaryIO) -> bool:
    """The segments before the scan: an APP1 that starts with `Exif\\0\\0` is the block."""
    f.seek(2)
    while True:
        marker = f.read(2)
        if len(marker) < 2 or marker[0] != 0xFF:
            return False
        code = marker[1]
        if code == 0xFF:  # a fill byte
            f.seek(-1, os.SEEK_CUR)
            continue
        if code in (0xDA, 0xD9):  # the scan and the end of the image: no metadata segment comes after
            return False
        if code == 0x01 or 0xD0 <= code <= 0xD8:  # markers with no length
            continue
        size = f.read(2)
        if len(size) < 2 or struct.unpack(">H", size)[0] < 2:
            return False
        body = struct.unpack(">H", size)[0] - 2
        if code == 0xE1:
            seen = min(6, body)
            if f.read(seen) == b"Exif\x00\x00":
                return True
            f.seek(body - seen, os.SEEK_CUR)
        else:
            f.seek(body, os.SEEK_CUR)


def _png_exif(f: BinaryIO) -> bool:
    f.seek(8)
    while True:
        head = f.read(8)
        if len(head) < 8:
            return False
        length, kind = struct.unpack(">I4s", head)
        if kind == b"eXIf":
            return True
        if kind == b"IEND":
            return False
        f.seek(length + 4, os.SEEK_CUR)  # the data and its checksum


def _webp_exif(f: BinaryIO) -> bool:
    f.seek(12)
    while True:
        head = f.read(8)
        if len(head) < 8:
            return False
        kind, size = struct.unpack("<4sI", head)
        if kind == b"EXIF":
            return True
        f.seek(size + (size & 1), os.SEEK_CUR)  # chunks are padded to an even size


def _check_others(draft: Draft, name: str, others: List[Other]):
    """A copy of the text under the same name, a description another page has, a paragraph another page repeats."""
    stem = name.rsplit(".", 1)[0]
    description = draft.frontmatter.get("description")
    compared = []
    for other in others:
        if other.name.rsplit(".", 1)[0] == stem:
            draft.add(0, "name", f"вторая копия текста: {other.label}")
            continue
        compared.append(other)
        theirs = other.draft.frontmatter.get("description")
        if description and theirs and brief_file.spaces(brief_file.fold(description)) == brief_file.spaces(brief_file.fold(theirs)):
            draft.add(draft.fm_where["description"], "description", f"совпадает с описанием {other.label}")
    index: Dict[tuple, List[Tuple[int, int]]] = {}
    for oi, other in enumerate(compared):
        for pi, paragraph in enumerate(other.draft.paragraphs()):
            for shingle in paragraph.shingles:
                index.setdefault(shingle, []).append((oi, pi))
    for paragraph in draft.paragraphs():
        hits = Counter(key for shingle in paragraph.shingles for key in index.get(shingle, ()))
        best = max(hits.items(), key=lambda kv: (kv[1], [-i for i in kv[0]]), default=None)
        if best and best[1] / len(paragraph.shingles) >= REPEAT_SHARE:
            (oi, pi) = best[0]
            draft.add(paragraph.line, "paragraph", f"повторяет абзац {compared[oi].label}:{compared[oi].draft.paragraphs()[pi].line}")
