"""audit_measures — the measure functions of /seo audit: pure functions over the crawl graph, the crawl's page facts,
Search Console rows and core.csv.

What each measure finds and how strong its evidence is: ../references/checklist.md, which also says where the
thresholds come from. The module reads and writes no files.
"""
import re
import urllib.parse
from typing import Callable, Dict, Iterable, List, Optional, Set, Tuple

CRAWL_MAX_AGE_DAYS = 1
GSC_MAX_AGE_DAYS = 7
STRIKING_POSITION = (8.0, 15.0)
STRIKING_MIN_IMPRESSIONS = 100
STRIKING_MAX_DONORS = 3
LINKS_PER_PAGE_MAX = 150
PAGERANK_NOTABLE = 0.10
PAGERANK_DAMPING = 0.85
PAGERANK_TOLERANCE = 1e-9
PAGERANK_MAX_ITERATIONS = 100
REDIRECT_MAX_HOPS = 10
PREVIEW_MIN_WIDTH = 1200

THRESHOLDS = {"STRIKING_MIN_IMPRESSIONS": STRIKING_MIN_IMPRESSIONS, "LINKS_PER_PAGE_MAX": LINKS_PER_PAGE_MAX,
              "PREVIEW_MIN_WIDTH": PREVIEW_MIN_WIDTH}

CLASSES = "ABCDE"
SOURCE_CLASSES = "ABCD"

# The audit file goes into the project's git, so these never enter a finding.
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
CONTACT = re.compile(r"[?&][^=\s&?]+=|" + EMAIL.pattern)
PHONE = re.compile(r"\+?\d[\d\s()-]{8,}\d")
# A dated slug or a numeric id inside a path is not a phone number: the phone pattern runs on the text around paths.
PATH_TOKEN = re.compile(r"/\S*")


def personal(text: str, query_strings: bool = True) -> bool:
    """Whether a text holds an email, a phone number or (unless `query_strings` is off) a query string with a value.

    `query_strings=False` is the rule for the address of a source: its query (`?uri=CELEX:…`) belongs to the address.
    """
    return bool((CONTACT if query_strings else EMAIL).search(text) or PHONE.search(PATH_TOKEN.sub(" ", text)))


def safe_anchor(anchor: str) -> str:
    return "…" if personal(anchor) else anchor


def host_key(netloc: str) -> str:
    host = netloc.lower()
    return host[4:] if host.startswith("www.") else host


def page_key(url: str, home: str = "") -> str:
    """Path on the `home` host; on another host of the site, the full address — two roots must stay two pages."""
    parts = urllib.parse.urlsplit(url)
    # Trailing / is kept: the crawler tells /a and /a/ apart, map_file.path_key would merge them.
    path = parts.path or "/"
    if not home or host_key(parts.netloc) == home:
        return path
    return f"{parts.scheme.lower()}://{host_key(parts.netloc)}{path}"


def normalize_anchor(text: str) -> str:
    return " ".join(text.split()).casefold()


def lang_subtag(lang: str) -> str:
    return lang.split("-")[0].strip().lower()


class Link:
    def __init__(self, src: str, dst: str, anchor: str, lang: str):
        self.src, self.dst, self.anchor, self.lang = src, dst, anchor, lang


class Graph:
    """The crawl snapshot as page keys: statuses, links of 200 pages, internal redirects, and every edge.

    Every host in the snapshot is a host of the site — the crawler records no other — and the home host, whose
    pages keep bare paths, is the host of the first row: site_crawl.py starts at the first `--base-url`.
    """

    def __init__(self, rows: Iterable[Dict[str, str]]):
        rows = list(rows)
        self.host = next((host_key(urllib.parse.urlsplit(r["from_url"]).netloc) for r in rows if r.get("from_url")), "")
        self.status: Dict[str, str] = {}
        self.links: List[Link] = []
        self.redirects: Dict[str, str] = {}
        self.urls: Dict[str, str] = {}
        self.homes: Set[str] = set()
        for r in rows:
            src_url = r.get("from_url", "")
            src, st = self.key(src_url), r.get("http_status", "")
            self.status.setdefault(src, st)
            self.urls.setdefault(src, src_url)
            parts = urllib.parse.urlsplit(src_url)
            self.homes.add(self.key(urllib.parse.urlunsplit((parts.scheme, parts.netloc, "/", "", ""))))
            to = r.get("to_url", "")
            if not to:
                continue
            dst = self.key(to)
            self.urls.setdefault(dst, to)
            if st.startswith("3"):
                self.redirects[src] = dst
            elif st == "200":
                self.links.append(Link(src, dst, r.get("anchor", ""), r.get("lang", "")))
        self.homes.add("/")
        self.edges: Set[Tuple[str, str]] = {(l.src, l.dst) for l in self.links if l.src != l.dst}
        self.edges |= {(s, d) for s, d in self.redirects.items() if s != d}
        self.pages: Set[str] = {k for k, s in self.status.items() if s == "200"}
        ends = {k for e in self.edges for k in e}
        self.nodes: List[str] = sorted(set(self.status) | ends)
        self.missing = len(ends - set(self.status))

    def key(self, url: str) -> str:
        return page_key(url, self.host)

    def final(self, key: str) -> str:
        seen = {key}
        for _ in range(REDIRECT_MAX_HOPS):
            nxt = self.redirects.get(key)
            if nxt is None or nxt in seen:
                break
            seen.add(nxt)
            key = nxt
        return key


class Inputs:
    """`gsc`, `core`, `services`, `pages` None: that input is absent, and the rules that need it are skipped."""

    def __init__(self, graph: Graph, gsc: Optional[List[Dict[str, str]]] = None,
                 core: Optional[List[Dict[str, str]]] = None, services: Optional[Set[str]] = None,
                 stop_list: Optional[Dict[str, Set[str]]] = None, langs: Optional[Set[str]] = None,
                 pages: Optional[List[Dict[str, str]]] = None):
        self.graph, self.gsc, self.core, self.services = graph, gsc, core, services
        self.pages = pages
        self.stop_list = stop_list or {}
        self.langs = langs or set()


class Finding:
    def __init__(self, page: str, detail: str, measured: str, facts: Dict):
        self.page, self.detail, self.measured, self.facts = page, detail, measured, facts


Result = Tuple[List[Finding], List[str]]


def broken_links(inp: Inputs) -> Result:
    found: Dict[Tuple[str, str], Finding] = {}
    for l in inp.graph.links:
        st = inp.graph.status.get(l.dst, "")
        if st.startswith("4") and (l.src, l.dst) not in found:
            anchor = safe_anchor(l.anchor)
            found[(l.src, l.dst)] = Finding(l.src, l.dst, f"ссылка на {l.dst} ({st}), анкор «{anchor}»",
                                            {"to": l.dst, "status": st, "anchor": anchor})
    return _sorted(found.values()), []


def redirect_links(inp: Inputs) -> Result:
    g = inp.graph
    found: Dict[Tuple[str, str], Finding] = {}
    for l in g.links:
        if l.dst in g.redirects and (l.src, l.dst) not in found:
            final, anchor = g.final(l.dst), safe_anchor(l.anchor)
            found[(l.src, l.dst)] = Finding(
                l.src, l.dst, f"ссылка на {l.dst} ({g.status.get(l.dst, '3xx')} → {final}), анкор «{anchor}»",
                {"to": l.dst, "final": final, "status": g.status.get(l.dst, ""), "anchor": anchor})
    return _sorted(found.values()), []


def orphans(inp: Inputs) -> Result:
    g = inp.graph
    incoming = {d for s, d in g.edges}
    impressions = _page_impressions(inp.gsc, g) if inp.gsc is not None else None
    # A page the crawl never fetched may hold the only link to an orphan; the snapshot cannot tell, so the finding says so.
    caveat = (f"; обход неполный — адресов без строки: {g.missing}, входящая ссылка может стоять на необойдённой странице"
              if g.missing else "")
    found = []
    for key in sorted(g.pages):
        if key in g.homes or key in incoming:
            continue
        shown = impressions.get(key, 0) if impressions is not None else None
        tail = "" if shown is None else f"; показов в Search Console: {shown}"
        found.append(Finding(key, "", f"входящих ссылок нет{tail}{caveat}",
                             {"impressions": shown, "incomplete": bool(g.missing)}))
    return found, []


def generic_anchors(inp: Inputs) -> Result:
    found: Dict[Tuple[str, str], Finding] = {}
    missing: Set[str] = set()
    for l in inp.graph.links:
        lang = lang_subtag(l.lang)
        if lang and lang not in inp.stop_list:
            missing.add(lang)
            continue
        langs = [lang] if lang else sorted(x for x in inp.langs if x in inp.stop_list)
        anchor = normalize_anchor(l.anchor)
        if anchor and any(anchor in inp.stop_list[x] for x in langs):
            detail = f"«{anchor}» → {l.dst}"
            found.setdefault((l.src, detail), Finding(l.src, detail, f"анкор «{anchor}» ведёт на {l.dst}",
                                                      {"to": l.dst, "anchor": anchor}))
    return _sorted(found.values()), [f"нет стоп-листа для языка {x}" for x in sorted(missing)]


def anchor_conflicts(inp: Inputs) -> Result:
    groups: Dict[Tuple[str, str], Dict[str, Set[str]]] = {}
    every_stop = set().union(*inp.stop_list.values()) if inp.stop_list else set()
    for l in inp.graph.links:
        anchor, lang = normalize_anchor(l.anchor), lang_subtag(l.lang)
        stop = inp.stop_list.get(lang, set()) if lang else every_stop
        if not anchor or anchor in stop or personal(anchor):
            continue
        groups.setdefault((lang, anchor), {}).setdefault(l.dst, set()).add(l.src)
    found = []
    for (lang, anchor), targets in sorted(groups.items()):
        if len(targets) < 2:
            continue
        sources = sorted({s for srcs in targets.values() for s in srcs})
        found.append(Finding(sources[0], f"«{anchor}» ({lang or '—'})",
                             f"анкор «{anchor}» ведёт на {', '.join(sorted(targets))}; страниц-источников: {len(sources)}",
                             {"anchor": anchor, "lang": lang, "targets": sorted(targets), "sources": sources}))
    return _sorted(found), []


def striking(inp: Inputs) -> Result:
    if inp.gsc is None:
        return [], ["нет снимка Search Console"]
    if inp.core is None:
        return [], ["нет core.csv"]
    agg = _aggregate(inp.gsc, inp.graph)
    # The API returns only top rows, so impressions are a lower bound: an undercounted page may miss the threshold but never yields a false finding.
    reached = sorted(k for k, a in agg.items() if a["impressions"] >= STRIKING_MIN_IMPRESSIONS)
    if not reached:
        return [], [f"данных мало: ни одна страница не набрала {STRIKING_MIN_IMPRESSIONS} показов"]
    clusters: Dict[str, Set[str]] = {}
    for r in inp.core:
        clusters.setdefault(r.get("query", ""), set()).add(r.get("cluster", ""))
    owner = {q: next(iter(cs)) for q, cs in clusters.items() if q and len(cs) == 1}
    g = inp.graph
    lo, hi = STRIKING_POSITION
    found, skipped = [], []
    shown_by_cluster: Dict[str, Dict[str, int]] = {}
    for key in reached:
        a = agg[key]
        position = a["weighted"] / a["impressions"]
        if not lo <= position <= hi:
            continue
        if key not in g.pages:
            skipped.append(f"{key}: нет в снимке обхода")
            continue
        by_cluster: Dict[str, int] = {}
        for q, n in a["queries"].items():
            if n and q in owner:
                by_cluster[owner[q]] = by_cluster.get(owner[q], 0) + n
        if not by_cluster:
            skipped.append(f"{key}: запросы страницы не найдены в core.csv")
            continue
        cluster = sorted(by_cluster.items(), key=lambda x: (-x[1], x[0]))[0][0]
        queries = {q for q, c in owner.items() if c == cluster}
        if cluster not in shown_by_cluster:
            shown_by_cluster[cluster] = {p: s for p, s in ((p, sum(b["queries"].get(q, 0) for q in queries))
                                                            for p, b in agg.items()) if s}
        donors = {p: s for p, s in shown_by_cluster[cluster].items()
                  if p != key and p in g.pages and (p, key) not in g.edges}
        if not donors:
            skipped.append(f"{key}: нет доноров")
            continue
        top = sorted(donors.items(), key=lambda x: (-x[1], x[0]))[:STRIKING_MAX_DONORS]
        anchor = sorted(((a["queries"][q], q) for q in queries if a["queries"].get(q)), key=lambda x: (-x[0], x[1]))[0][1]
        listed = ", ".join(f"{p} ({n})" for p, n in top)
        found.append(Finding(key, "", f"позиция {position:.1f}, показов {a['impressions']}; доноры без ссылки: {listed}",
                             {"position": round(position, 2), "impressions": a["impressions"],
                              "donors": [[p, n] for p, n in top], "anchor": anchor, "cluster": cluster}))
    return found, skipped


def link_count(inp: Inputs) -> Result:
    targets: Dict[str, Set[str]] = {}
    for l in inp.graph.links:
        if l.dst != l.src:
            targets.setdefault(l.src, set()).add(l.dst)
    found = [Finding(src, "", f"уникальных внутренних адресов: {len(dsts)}", {"count": len(dsts)})
             for src, dsts in sorted(targets.items()) if len(dsts) > LINKS_PER_PAGE_MAX]
    return found, []


NO_PAGES = "нет файла страниц обхода"


def _preview_rows(inp: Inputs) -> List[Tuple[str, Dict[str, str]]]:
    return [(inp.graph.key(r["url"]), r) for r in inp.pages or []]


def _image_label(url: str) -> str:
    """The image address for `detail` and `measured`: the audit file refuses a query with a value in them, since it may
    carry personal data, so the query is cut to `?…`; `facts` keeps the full address."""
    parts = urllib.parse.urlsplit(url)
    base = urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))
    return base + "?…" if parts.query else base


def _loaded(r: Dict[str, str]) -> bool:
    return r["og_image_status"] == "200" and r["og_image_type"].startswith("image/")


def preview_missing(inp: Inputs) -> Result:
    if inp.pages is None:
        return [], [NO_PAGES]
    found = [Finding(key, "", "страница без og:image", {}) for key, r in _preview_rows(inp) if not r["og_image"]]
    return _sorted(found), []


def preview_broken(inp: Inputs) -> Result:
    # An empty status is an image the crawl did not request — a foreign host; a 3xx with a target left the site.
    if inp.pages is None:
        return [], [NO_PAGES]
    found = []
    for key, r in _preview_rows(inp):
        status, img = r["og_image_status"], r["og_image"]
        if not status or _loaded(r) or (status.startswith("3") and r["og_image_location"]):
            continue
        label = _image_label(img)
        found.append(Finding(key, label, f"og:image {label}: ответ {status}, тип {r['og_image_type'] or '—'}",
                             {"image": img, "status": status, "type": r["og_image_type"]}))
    return _sorted(found), []


def preview_narrow(inp: Inputs) -> Result:
    if inp.pages is None:
        return [], [NO_PAGES]
    found = []
    for key, r in _preview_rows(inp):
        width = r["og_image_width"]
        if _loaded(r) and width.isdigit() and int(width) < PREVIEW_MIN_WIDTH:
            img, label = r["og_image"], _image_label(r["og_image"])
            found.append(Finding(key, label, f"og:image {label}: {width}×{r['og_image_height']} px, порог {PREVIEW_MIN_WIDTH}",
                                 {"image": img, "width": width, "height": r["og_image_height"]}))
    return _sorted(found), []


MEASURES: Dict[str, Callable[[Inputs], Result]] = {
    "broken_links": broken_links,
    "redirect_links": redirect_links,
    "orphans": orphans,
    "generic_anchors": generic_anchors,
    "anchor_conflicts": anchor_conflicts,
    "striking": striking,
    "link_count": link_count,
    "preview_missing": preview_missing,
    "preview_broken": preview_broken,
    "preview_narrow": preview_narrow,
}
# The measures that read the crawl's page facts; seo_audit.py loads the file only for a group that has one of them.
PAGES_MEASURES = {"preview_missing", "preview_broken", "preview_narrow"}


def pagerank(nodes: Iterable[str], edges: Iterable[Tuple[str, str]]) -> Dict[str, float]:
    """Power iteration; a dangling node spreads its weight over every node."""
    nodes = sorted(set(nodes))
    if not nodes:
        return {}
    present = set(nodes)
    out: Dict[str, List[str]] = {u: [] for u in nodes}
    for s, d in sorted(set(edges)):
        if s != d and s in present and d in present:
            out[s].append(d)
    n, d = len(nodes), PAGERANK_DAMPING
    pr = {u: 1.0 / n for u in nodes}
    for _ in range(PAGERANK_MAX_ITERATIONS):
        dangling = sum(pr[u] for u in nodes if not out[u])
        new = {u: (1 - d) / n + d * dangling / n for u in nodes}
        for u in nodes:
            if out[u]:
                share = d * pr[u] / len(out[u])
                for v in out[u]:
                    new[v] += share
        diff = sum(abs(new[u] - pr[u]) for u in nodes)
        pr = new
        if diff < PAGERANK_TOLERANCE:
            break
    return pr


def pagerank_table(inp: Inputs, extra: Iterable[Tuple[str, str]]) -> List[Dict]:
    """Pages whose weight moves by PAGERANK_NOTABLE or more once the `extra` edges are added."""
    extra = set(extra)
    nodes = set(inp.graph.nodes) | {k for e in extra for k in e}
    before = pagerank(nodes, inp.graph.edges)
    after = pagerank(nodes, inp.graph.edges | extra)
    rows = []
    for u in sorted(nodes):
        if before[u] <= 0:
            continue
        ratio = after[u] / before[u] - 1
        if abs(ratio) < PAGERANK_NOTABLE:
            continue
        rows.append({"page": u, "before": round(before[u], 4), "after": round(after[u], 4),
                     "delta": int(round(ratio * 100)),
                     "service_loses": bool(inp.services) and u in inp.services and ratio <= -PAGERANK_NOTABLE})
    return sorted(rows, key=lambda r: (-abs(r["delta"]), r["page"]))


def _sorted(found: Iterable[Finding]) -> List[Finding]:
    return sorted(found, key=lambda f: (f.page, f.detail))


def _aggregate(rows: List[Dict[str, str]], graph: Graph) -> Dict[str, Dict]:
    agg: Dict[str, Dict] = {}
    for r in rows:
        key = graph.key(r.get("page", ""))
        n, pos = int(r.get("impressions") or 0), float(r.get("position") or 0)
        a = agg.setdefault(key, {"impressions": 0, "weighted": 0.0, "queries": {}})
        a["impressions"] += n
        a["weighted"] += pos * n
        q = r.get("query", "")
        a["queries"][q] = a["queries"].get(q, 0) + n
    return agg


def _page_impressions(rows: List[Dict[str, str]], graph: Graph) -> Dict[str, int]:
    return {k: a["impressions"] for k, a in _aggregate(rows, graph).items()}
