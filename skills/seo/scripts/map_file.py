"""map_file — the one reader of docs/seo/map.md: its schema, the graph rules, and what status and the map mode ask of it.

The schema: ../references/contract.md §Map file; the table grammar lives in md_tables. A finding is
(line, field, reason); line 0 is the whole file. The module prints and writes nothing.
"""
import datetime
import re
import urllib.parse
from pathlib import Path
from typing import Callable, Dict, List, Optional, Set, Tuple

import core_file
import domain_file
import md_tables
from md_tables import Row

MapFile = md_tables.TableFile

REL = "docs/seo/map.md"
SECTIONS = {
    "Site": ("lang", "base_url", "kb_prefix", "source"),
    "Pages": ("page", "kind", "parent", "cluster", "lang", "url", "status"),
    "Links": ("from", "to", "anchor", "lang", "reason"),
}
KINDS = ("hub", "entity", "question", "service", "expert")
KB_KINDS = ("hub", "entity", "question")
CHILD_KINDS = ("entity", "question")
PARENT_KINDS = ("hub", "entity")
STATUSES = ("planned", "draft", "published")

SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
LANG = re.compile(r"[a-z]{2}")
BASE_URL = re.compile(r"https?://[A-Za-z0-9.-]+(?::\d+)?/?")
PAGE_URL = re.compile(r"https?://[A-Za-z0-9.-]+(?::\d+)?(?:/[^\s?#]*)?")
KB_PREFIX = re.compile(r"/(?:[^\s?#]*/)?")

Key = Tuple[str, str]  # (page, lang)
Address = Tuple[str, str]  # (host key, path)
# lang → its hosts in table order, each with its kb_prefix list; the first host is where a bare path lives.
Hosts = Dict[str, List[Tuple[str, List[str]]]]


def host_key(netloc: str) -> str:
    """Host with port, without a leading `www.`: the bare domain and www are one host."""
    host = netloc.lower()
    return host[4:] if host.startswith("www.") else host


def prefixes(cell: str) -> List[str]:
    return cell.split()


def site_hosts(m: MapFile) -> Hosts:
    hosts: Hosts = {}
    for r in m.valid_rows("Site"):
        hosts.setdefault(r.cells["lang"], []).append(
            (host_key(urllib.parse.urlsplit(r.cells["base_url"]).netloc), prefixes(r.cells.get("kb_prefix", ""))))
    return hosts


def address(url: str, lang: str, hosts: Hosts) -> Optional[Address]:
    """(host, path) of a page url: a path lives on the first host of its language, a full address on a host of it."""
    langs = hosts.get(lang)
    if not langs:
        return None
    if url.startswith("/"):
        return langs[0][0], url
    if not PAGE_URL.fullmatch(url):
        return None
    parts = urllib.parse.urlsplit(url)
    host = host_key(parts.netloc)
    return (host, parts.path or "/") if any(h == host for h, _ in langs) else None


def site_address(url: str) -> Address:
    """(host, path key) of a snapshot address."""
    return host_key(urllib.parse.urlsplit(url).netloc), path_key(url)


def parse(text: str) -> MapFile:
    return md_tables.parse(text, SECTIONS)


def check(m: MapFile, root: Path, today: datetime.date, langs: Optional[Set[str]], core: Optional[core_file.Core]):
    """`langs` / `core` None: domain.md / core.csv absent or unreadable, so the rules that need them are skipped."""
    site = _check_site(m, root, today, langs)
    _check_pages(m, site, core)
    _check_parents(m)
    _check_links(m)
    _check_graph(m)


def _required(m: MapFile, row: Row, columns: Tuple[str, ...]):
    for col in columns:
        if not row.cells.get(col):
            m.add(row.line, col, "пусто", row)


def _lang(m: MapFile, row: Row):
    lang = row.cells.get("lang")
    if lang and not LANG.fullmatch(lang):
        m.add(row.line, "lang", "не код ISO 639-1", row)


def _unique(m: MapFile, row: Row, seen: Set[Tuple[str, ...]], field: str, key: Tuple[str, ...]):
    if key in seen:
        m.add(row.line, field, "повтор", row)
    seen.add(key)


def _check_site(m: MapFile, root: Path, today: datetime.date, langs: Optional[Set[str]]) -> Hosts:
    """A row per host of a language; `kb_prefix` is empty on a host without a knowledge base."""
    adrs = domain_file.adr_numbers(root)
    seen: Set[Tuple[str, ...]] = set()
    for row in m.valid_rows("Site"):
        v = row.cells
        _required(m, row, ("lang", "base_url", "source"))
        _lang(m, row)
        if v.get("lang") and langs is not None and v["lang"] not in langs:
            m.add(row.line, "lang", "нет в Languages", row)
        if v.get("base_url") and not BASE_URL.fullmatch(v["base_url"]):
            m.add(row.line, "base_url", "не адрес сайта", row)
        elif v.get("base_url") and v.get("lang"):
            _unique(m, row, seen, "base_url", (v["lang"], host_key(urllib.parse.urlsplit(v["base_url"]).netloc)))
        if any(not KB_PREFIX.fullmatch(p) for p in prefixes(v.get("kb_prefix", ""))):
            m.add(row.line, "kb_prefix", "не путь раздела", row)
        if v.get("source"):
            reason = domain_file.source_problem(v["source"], root, today, adrs)
            if reason:
                m.add(row.line, "source", reason, row)
    return site_hosts(m)


def _check_pages(m: MapFile, site: Hosts, core: Optional[core_file.Core]):
    pages: Set[Tuple[str, ...]] = set()
    urls: Set[Tuple[str, ...]] = set()
    clusters: Dict[Key, str] = {}
    for row in m.valid_rows("Pages"):
        v = row.cells
        kind = v.get("kind", "")
        _required(m, row, ("page", "kind", "lang", "url", "status"))
        _lang(m, row)
        if v.get("page") and not SLUG.fullmatch(v["page"]):
            m.add(row.line, "page", "не slug", row)
        if kind and kind not in KINDS:
            m.add(row.line, "kind", "не из словаря kind", row)
        if v.get("status") and v["status"] not in STATUSES:
            m.add(row.line, "status", "не из словаря status", row)
        if kind == "service" and v.get("status") and v["status"] != "published":
            m.add(row.line, "status", "у service только published", row)
        if kind in CHILD_KINDS:
            _required(m, row, ("parent", "cluster"))
        elif v.get("parent"):
            m.add(row.line, "parent", "должен быть пуст", row)
        if kind == "expert" and v.get("cluster"):
            m.add(row.line, "cluster", "должен быть пуст", row)
        lang = v.get("lang", "")
        if lang and LANG.fullmatch(lang) and lang not in site:
            m.add(row.line, "lang", "нет в Site", row)
        url = v.get("url", "")
        where = address(url, lang, site) if url else None
        if url and not url.startswith("/") and not PAGE_URL.fullmatch(url):
            m.add(row.line, "url", "не путь от корня", row)
        elif url and lang in site and where is None:
            m.add(row.line, "url", "хост не в Site языка", row)
        elif where and kind in KB_KINDS and not any(where[1].startswith(p) for p in dict(site[lang])[where[0]]):
            m.add(row.line, "url", "вне kb_prefix", row)
        cluster = v.get("cluster", "")
        if cluster and kind != "expert":
            if core is not None and (cluster, lang) not in core.pairs:
                m.add(row.line, "cluster", "нет в core.csv", row)
            owner = clusters.get((cluster, lang))
            if owner is not None:
                m.add(row.line, "cluster", f"кластер уже у страницы {owner}", row)
            else:
                clusters[(cluster, lang)] = v.get("page", "")
        if v.get("page") and lang:
            _unique(m, row, pages, "page", (v["page"], lang))
        if url and lang:
            _unique(m, row, urls, "url", (*where, lang) if where else ("", url, lang))


def _check_parents(m: MapFile):
    kinds = {_key(r): r.cells["kind"] for r in m.valid_rows("Pages")}
    for row in m.valid_rows("Pages"):
        parent = row.cells.get("parent")
        if not parent or row.cells["kind"] not in CHILD_KINDS:
            continue
        kind = kinds.get((parent, row.cells["lang"]))
        if kind is None:
            m.add(row.line, "parent", "нет такой страницы", row)
        elif kind not in PARENT_KINDS:
            m.add(row.line, "parent", "родитель не hub и не entity", row)


def _check_links(m: MapFile):
    pages = {_key(r) for r in m.valid_rows("Pages")}
    seen: Set[Tuple[str, ...]] = set()
    for row in m.valid_rows("Links"):
        v = row.cells
        _required(m, row, SECTIONS["Links"])
        _lang(m, row)
        lang = v.get("lang", "")
        for field in ("from", "to"):
            if v.get(field) and lang and (v[field], lang) not in pages:
                m.add(row.line, field, "нет такой страницы", row)
        if v.get("from") and v.get("from") == v.get("to"):
            m.add(row.line, "to", "ссылка на себя", row)
        if v.get("from") and v.get("to") and lang:
            _unique(m, row, seen, "to", (v["from"], v["to"], lang))


def _check_graph(m: MapFile):
    pages = m.valid_rows("Pages")
    edges = {(r.cells["from"], r.cells["to"], r.cells["lang"]) for r in m.valid_rows("Links")}
    kinds = {_key(r): r.cells["kind"] for r in pages}
    header = m.sections["Pages"].header_line if "Pages" in m.sections else 0
    kb_langs = sorted({r.cells["lang"] for r in pages if r.cells["kind"] in KB_KINDS})
    for lang in kb_langs:
        experts = [r for r in pages if r.cells["kind"] == "expert" and r.cells["lang"] == lang]
        if not experts:
            m.add(header or 0, "kind", f"нет страницы expert для языка {lang}")
        for extra in experts[1:]:
            m.add(extra.line, "kind", f"вторая страница expert для языка {lang}", extra)
    for row in pages:
        v = row.cells
        if v["kind"] not in KB_KINDS:
            continue
        page, lang = v["page"], v["lang"]
        out = {t for f, t, l in edges if f == page and l == lang}
        if not any(kinds.get((t, lang)) == "service" for t in out):
            m.add(row.line, "page", "нет связи на service", row)
        if v["kind"] in CHILD_KINDS:
            if (page, v["parent"], lang) not in edges:
                m.add(row.line, "parent", "нет связи на родителя", row)
            if (v["parent"], page, lang) not in edges:
                m.add(row.line, "parent", "нет связи от родителя", row)
        if not any(t == page and l == lang and f != page for f, t, l in edges):
            m.add(row.line, "page", "нет входящих связей", row)


def _key(row: Row) -> Key:
    return row.cells["page"], row.cells["lang"]


def summary(m: MapFile) -> Tuple[int, int, int]:
    """(pages, published pages, links) over valid rows."""
    pages = m.valid_rows("Pages")
    return len(pages), sum(1 for r in pages if r.cells["status"] == "published"), len(m.valid_rows("Links"))


def has_kb_page(m: MapFile) -> bool:
    return any(r.cells["kind"] in KB_KINDS for r in m.valid_rows("Pages"))


def experts_ready(m: MapFile) -> bool:
    experts = [r for r in m.valid_rows("Pages") if r.cells["kind"] == "expert"]
    return bool(experts) and all(r.cells["status"] != "planned" for r in experts)


class Reconciliation:
    def __init__(self):
        self.missing_links: List[Tuple[str, str, str, str]] = []  # from, to, anchor, lang
        self.no_byline: List[Tuple[str, str]] = []  # page url, expert url
        self.already_live: List[Tuple[str, str]] = []  # url, map status
        self.missing_pages: List[Tuple[str, str]] = []  # url, what the snapshot shows
        self.outside: List[str] = []
        self.orphans: List[str] = []

    def empty(self) -> bool:
        return not any((self.missing_links, self.no_byline, self.already_live, self.missing_pages, self.outside, self.orphans))


def path_key(url: str) -> str:
    """Path of an address, compared up to the trailing slash a server redirect usually adds."""
    path = urllib.parse.urlsplit(url).path or "/"
    return path.rstrip("/") or "/"


def reconcile(m: MapFile, snapshot: List[Dict[str, str]]) -> Reconciliation:
    """The map against a site-crawl snapshot, page by (host, path); rows with findings take no part."""
    rec = Reconciliation()
    hosts = site_hosts(m)
    status: Dict[Address, str] = {}
    links: Set[Tuple[Address, Address]] = set()
    for row in snapshot:
        src = site_address(row.get("from_url", ""))
        # A 3xx row is an edge, not a page: `/x` → `/x/` shares the path key of the page it leads to.
        if not row.get("http_status", "").startswith("3"):
            status.setdefault(src, row.get("http_status", ""))
        if row.get("to_url"):
            dst = site_address(row["to_url"])
            if dst != src:
                links.add((src, dst))
    incoming = {dst for _, dst in links}
    pages = {_key(r): r.cells for r in m.valid_rows("Pages")}
    where: Dict[Key, Address] = {}
    for k, v in pages.items():
        a = address(v["url"], v["lang"], hosts)
        if a is not None:
            where[k] = (a[0], path_key(a[1]))
    # Same rule for the byline: owed to a published expert page only.
    experts = {v["lang"]: k for k, v in pages.items() if v["kind"] == "expert" and v["status"] == "published"}
    for row in m.valid_rows("Links"):
        v = row.cells
        a, b = (v["from"], v["lang"]), (v["to"], v["lang"])
        # Owed only between two published pages: a link to an unpublished target would be a dead link.
        live = pages[a]["status"] == "published" and pages[b]["status"] == "published"
        if live and a in where and b in where and (where[a], where[b]) not in links:
            rec.missing_links.append((v["from"], v["to"], v["anchor"], v["lang"]))
    for k, v in pages.items():
        if k not in where:
            continue
        key = where[k]
        seen = status.get(key)
        if v["status"] == "published":
            if seen != "200":
                rec.missing_pages.append((v["url"], seen or "нет в снимке"))
            elif v["kind"] in KB_KINDS:
                expert = experts.get(v["lang"])
                if expert in where and (key, where[expert]) not in links:
                    rec.no_byline.append((v["url"], pages[expert]["url"]))
                if key not in incoming:
                    rec.orphans.append(v["url"])
        elif seen == "200":
            rec.already_live.append((v["url"], v["status"]))
    mapped = set(where.values())
    # A path is shown as the map writes it: bare on the first host of the language, full on any other.
    sections = [(host, p, i == 0) for rows in hosts.values() for i, (host, ps) in enumerate(rows) for p in ps]
    for row in snapshot:
        url = row.get("from_url", "")
        parts = urllib.parse.urlsplit(url)
        path, host = parts.path or "/", host_key(parts.netloc)
        if row.get("http_status") != "200" or (host, path_key(path)) in mapped:
            continue
        match = next((first for h, p, first in sections if h == host and path.startswith(p)), None)
        shown = path if match else f"{parts.scheme}://{parts.netloc}{path}"
        if match is not None and shown not in rec.outside:
            rec.outside.append(shown)
    return rec


def next_article(m: MapFile, status_of: Optional[Callable[[Row], str]] = None) -> Optional[str]:
    """First planned knowledge-base page in table order whose parent is no longer planned: children link up.

    `status_of` gives the status of a row where this map is not the one that knows it: a page worked on in another
    working copy is `draft` there while the map of the current one still says `planned`.
    """
    pages = m.valid_rows("Pages")
    now = status_of or (lambda r: r.cells["status"])
    status = {_key(r): now(r) for r in pages}
    for r in pages:
        v = r.cells
        if v["kind"] not in KB_KINDS or now(r) != "planned":
            continue
        if not v["parent"] or status.get((v["parent"], v["lang"])) != "planned":
            return v["page"]
    return None
