"""Tests for map_file.py — run: python3 -m unittest discover -s ~/.claude/skills/seo/tests -v"""
import datetime
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import core_file  # noqa: E402
import map_file  # noqa: E402

TODAY = datetime.date(2026, 10, 10)


class ReconcileRedirectRowsTest(unittest.TestCase):
    """A 3xx row of the crawl snapshot is an edge, not a page status: `/x` → `/x/` must not lose the page."""

    def test_published_page_behind_a_slash_redirect_is_found(self):
        text = ("# Map\n\n## Site\n| lang | base_url | kb_prefix | source |\n|---|---|---|---|\n"
                "| uk | https://example.com | /wiki/ | manual 2026-10-10 |\n\n"
                "## Pages\n| page | kind | parent | cluster | lang | url | status |\n|---|---|---|---|---|---|---|\n"
                "| service-a-price | service | | | uk | /wiki/x/ | published |\n\n"
                "## Links\n| from | to | anchor | lang | reason |\n|---|---|---|---|---|\n")
        m = map_file.parse(text)
        base = "https://example.com"
        snapshot = [
            {"from_url": base + "/", "http_status": "200", "to_url": base + "/wiki/x", "anchor": "x"},
            {"from_url": base + "/wiki/x", "http_status": "301", "to_url": base + "/wiki/x/", "anchor": ""},
            {"from_url": base + "/wiki/x/", "http_status": "200", "to_url": "", "anchor": ""},
        ]
        rec = map_file.reconcile(m, snapshot)
        self.assertEqual(rec.missing_pages, [])

    def test_redirect_edge_still_counts_as_incoming(self):
        text = ("# Map\n\n## Site\n| lang | base_url | kb_prefix | source |\n|---|---|---|---|\n"
                "| uk | https://example.com | /wiki/ | manual 2026-10-10 |\n\n"
                "## Pages\n| page | kind | parent | cluster | lang | url | status |\n|---|---|---|---|---|---|---|\n"
                "| hub | hub | | c | uk | /wiki/new/ | published |\n\n"
                "## Links\n| from | to | anchor | lang | reason |\n|---|---|---|---|---|\n")
        base = "https://example.com"
        snapshot = [
            {"from_url": base + "/", "http_status": "200", "to_url": base + "/wiki/old/", "anchor": "x"},
            {"from_url": base + "/wiki/old/", "http_status": "301", "to_url": base + "/wiki/new/", "anchor": ""},
            {"from_url": base + "/wiki/new/", "http_status": "200", "to_url": "", "anchor": ""},
        ]
        self.assertEqual(map_file.reconcile(map_file.parse(text), snapshot).orphans, [])

SITE = "| uk | https://example.com | /wiki/ | manual 2026-10-10 |"
HUB = "| service-a | hub | | service-a-info | uk | /wiki/service-a/ | planned |"
PAIN = "| service-a-pain | question | service-a | service-a-pain | uk | /wiki/service-a/question-a/ | planned |"
PRICE = "| service-a-price | service | | service-a-price | uk | /service-a/ | published |"
EXPERT = "| expert-a | expert | | | uk | /about/ | planned |"
LINKS = (
    "| service-a | service-a-pain | чи боляче робити татуювання | uk | вопрос под обзорной |",
    "| service-a-pain | service-a | татуювання | uk | вверх к обзорной |",
    "| service-a | service-a-price | ціни на татуювання | uk | обзорная ведёт к услуге |",
    "| service-a-pain | service-a-price | записатися на татуювання | uk | вопрос ведёт к услуге |",
    "| service-a-price | service-a | що таке татуювання | uk | услуга отдаёт вес обзорной |",
)


def doc(site=(SITE,), pages=(HUB, PAIN, PRICE, EXPERT), links=LINKS):
    return "\n".join(
        ["# Map", "", "## Site", "| lang | base_url | kb_prefix | source |", "|---|---|---|---|", *site, "",
         "## Pages", "| page | kind | parent | cluster | lang | url | status |", "|---|---|---|---|---|---|---|", *pages, "",
         "## Links", "| from | to | anchor | lang | reason |", "|---|---|---|---|---|", *links]) + "\n"


def line_of(text, fragment):
    return next(n for n, line in enumerate(text.splitlines(), 1) if fragment in line)


def core(*pairs):
    c = core_file.Core()
    c.state = "rows"
    c.pairs = {p: None for p in pairs}
    return c


CORE = core(("service-a-info", "uk"), ("service-a-pain", "uk"), ("service-a-price", "uk"), ("service-a-care", "uk"))


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def check(self, text, langs=frozenset({"uk"}), core_=CORE):
        m = map_file.parse(text)
        map_file.check(m, self.root, TODAY, set(langs) if langs is not None else None, core_)
        return m

    def assertFinding(self, text, fragment, field, reason, **kw):
        m = self.check(text, **kw)
        line = line_of(text, fragment) if fragment else 0
        self.assertIn((line, field, reason), m.findings)
        return m


class CleanTest(Base):
    def test_contract_example_is_clean(self):
        m = self.check(doc())
        self.assertEqual(m.findings, [])
        self.assertEqual(map_file.summary(m), (4, 1, 5))
        self.assertTrue(map_file.has_kb_page(m))

    def test_next_article_and_experts_ready(self):
        m = self.check(doc())
        self.assertEqual(map_file.next_article(m), "service-a")
        self.assertFalse(map_file.experts_ready(m))
        m = self.check(doc(pages=(HUB.replace("planned", "published"), PAIN, PRICE, EXPERT.replace("planned", "draft"))))
        self.assertEqual(map_file.next_article(m), "service-a-pain")
        self.assertTrue(map_file.experts_ready(m))
        m = self.check(doc(pages=(HUB.replace("planned", "draft"), PAIN.replace("planned", "draft"), PRICE, EXPERT)))
        self.assertIsNone(map_file.next_article(m))

    def test_next_article_reads_the_status_the_caller_gives_for_a_page_worked_on_elsewhere(self):
        m = self.check(doc())
        done = {"service-a": "draft"}
        self.assertEqual(map_file.next_article(m, lambda r: done.get(r.cells["page"], r.cells["status"])), "service-a-pain")
        done = {"service-a": "draft", "service-a-pain": "published"}
        self.assertIsNone(map_file.next_article(m, lambda r: done.get(r.cells["page"], r.cells["status"])))
        self.assertEqual(map_file.next_article(m, None), "service-a")

    def test_child_waits_for_planned_parent(self):
        care = "| service-a-care | entity | service-a | service-a-care | uk | /wiki/service-a/aftercare/ | planned |"
        links = LINKS + ("| service-a | service-a-care | догляд | uk | дочерняя |",
                         "| service-a-care | service-a | татуювання | uk | вверх |",
                         "| service-a-care | service-a-price | ціни | uk | к услуге |")
        m = self.check(doc(pages=(care, HUB, PAIN, PRICE, EXPERT), links=links))
        self.assertEqual(m.findings, [])
        self.assertEqual(map_file.next_article(m), "service-a")


class SiteTest(Base):
    def test_site_rules(self):
        self.assertFinding(doc(site=(SITE.replace("https://example.com", "example.com"),)), "| uk | example", "base_url", "не адрес сайта")
        self.assertFinding(doc(site=(SITE.replace("https://example.com", "https://example.com/uk"),)), "| uk |", "base_url", "не адрес сайта")
        self.assertFinding(doc(site=(SITE.replace("/wiki/", "wiki"),)), "| uk |", "kb_prefix", "не путь раздела")
        self.assertFinding(doc(site=(SITE.replace("manual 2026-10-10", "manual 2026-10-11"),)), "| uk |", "source", "дата в будущем")
        self.assertFinding(doc(), "| uk | https", "lang", "нет в Languages", langs={"ru"})
        m = self.check(doc(site=(SITE, SITE)))
        self.assertIn((line_of(doc(), "| uk | https") + 1, "base_url", "повтор"), m.findings)

    def test_port_and_language_without_pages_allowed(self):
        local = SITE.replace("https://example.com", "http://127.0.0.1:8765")
        ru = "| ru | https://example.com | /ru/wiki/ | manual 2026-10-10 |"
        m = self.check(doc(site=(local, ru)), langs={"uk", "ru"})
        self.assertEqual(m.findings, [])


class PagesTest(Base):
    def test_value_rules(self):
        cases = [
            (HUB.replace("| service-a |", "| Service-A |", 1), "page", "не slug"),
            (HUB.replace("| hub |", "| topic |"), "kind", "не из словаря kind"),
            (HUB.replace("planned", "live"), "status", "не из словаря status"),
            (HUB.replace("/wiki/service-a/", "wiki/service-a/"), "url", "не путь от корня"),
            (HUB.replace("/wiki/service-a/", "/blog/service-a/"), "url", "вне kb_prefix"),
            (HUB.replace("| hub | |", "| hub | expert-a |"), "parent", "должен быть пуст"),
            (HUB.replace("service-a-info", "unknown-cluster"), "cluster", "нет в core.csv"),
        ]
        for row, field, reason in cases:
            with self.subTest(reason=reason):
                self.assertFinding(doc(pages=(row, PAIN, PRICE, EXPERT)), row, field, reason)

    def test_conditional_columns(self):
        pain_no_parent = PAIN.replace("| question | service-a |", "| question | |")
        self.assertFinding(doc(pages=(HUB, pain_no_parent, PRICE, EXPERT)), pain_no_parent, "parent", "пусто")
        pain_no_cluster = PAIN.replace("| service-a-pain | uk |", "| | uk |")
        self.assertFinding(doc(pages=(HUB, pain_no_cluster, PRICE, EXPERT)), pain_no_cluster, "cluster", "пусто")
        expert_cluster = EXPERT.replace("| expert | | |", "| expert | | service-a-care |")
        self.assertFinding(doc(pages=(HUB, PAIN, PRICE, expert_cluster)), expert_cluster, "cluster", "должен быть пуст")
        price_planned = PRICE.replace("published", "planned")
        self.assertFinding(doc(pages=(HUB, PAIN, price_planned, EXPERT)), price_planned, "status", "у service только published")
        pain_ru = PAIN.replace("| uk |", "| ru |")
        self.assertFinding(doc(pages=(HUB, pain_ru, PRICE, EXPERT)), pain_ru, "lang", "нет в Site", langs={"uk", "ru"})

    def test_parent_must_exist_and_be_hub_or_entity(self):
        orphan = PAIN.replace("| question | service-a |", "| question | missing-a |")
        self.assertFinding(doc(pages=(HUB, orphan, PRICE, EXPERT)), orphan, "parent", "нет такой страницы")
        under_service = PAIN.replace("| question | service-a |", "| question | service-a-price |")
        self.assertFinding(doc(pages=(HUB, under_service, PRICE, EXPERT)), under_service, "parent", "родитель не hub и не entity")

    def test_uniqueness(self):
        dup_url = PRICE.replace("| service-a-price | service |", "| price-2 | service |").replace("service-a-price |", "service-a-care |", 1)
        self.assertFinding(doc(pages=(HUB, PAIN, PRICE, dup_url, EXPERT)), dup_url, "url", "повтор")
        dup_page = HUB.replace("/wiki/service-a/", "/wiki/x/").replace("service-a-info", "service-a-care")
        self.assertFinding(doc(pages=(HUB, PAIN, PRICE, EXPERT, dup_page)), "/wiki/x/", "page", "повтор")
        same_cluster = PRICE.replace("service-a-price | uk", "service-a-pain | uk")
        self.assertFinding(doc(pages=(HUB, PAIN, same_cluster, EXPERT)), same_cluster, "cluster", "кластер уже у страницы service-a-pain")


class LinksTest(Base):
    def test_link_rules(self):
        ghost = "| service-a | missing-a | інше | uk | x |"
        self.assertFinding(doc(links=LINKS + (ghost,)), ghost, "to", "нет такой страницы")
        loop = "| service-a | service-a | татуювання | uk | x |"
        self.assertFinding(doc(links=LINKS + (loop,)), loop, "to", "ссылка на себя")
        no_anchor = "| expert-a | service-a | | uk | x |"
        self.assertFinding(doc(links=LINKS + (no_anchor,)), no_anchor, "anchor", "пусто")
        text = doc(links=LINKS + (LINKS[0],))
        m = self.check(text)
        self.assertIn((len(text.splitlines()), "to", "повтор"), m.findings)


class GraphTest(Base):
    def test_expert_per_language(self):
        text = doc(pages=(HUB, PAIN, PRICE))
        self.assertFinding(text, "| page | kind |", "kind", "нет страницы expert для языка uk")
        second = "| ivan | expert | | | uk | /ivan/ | planned |"
        self.assertFinding(doc(pages=(HUB, PAIN, PRICE, EXPERT, second)), second, "kind", "вторая страница expert для языка uk")

    def test_service_parent_and_incoming_links(self):
        text = doc(links=tuple(l for l in LINKS if "записатися" not in l))
        self.assertFinding(text, PAIN, "page", "нет связи на service")
        text = doc(links=tuple(l for l in LINKS if "вверх к обзорной" not in l))
        self.assertFinding(text, PAIN, "parent", "нет связи на родителя")
        text = doc(links=tuple(l for l in LINKS if "вопрос под обзорной" not in l))
        self.assertFinding(text, PAIN, "parent", "нет связи от родителя")
        self.assertFinding(text, PAIN, "page", "нет входящих связей")

    def test_graph_findings_invalidate_rows(self):
        m = self.check(doc(links=tuple(l for l in LINKS if "записатися" not in l)))
        self.assertEqual([r.cells["page"] for r in m.valid_rows("Pages")], ["service-a", "service-a-price", "expert-a"])


SITE_URL = "https://example.com"


def snap(*edges, status=None):
    """Snapshot rows: (from, to) paths; a page with no outgoing link is (from, ''); status: {path: code}."""
    status = status or {}
    return [{"from_url": SITE_URL + f, "http_status": status.get(f, "200"), "to_url": SITE_URL + t if t else "", "anchor": "a"}
            for f, t in edges]


PUBLISHED = (HUB.replace("planned", "published"), PAIN.replace("planned", "published"), PRICE,
             EXPERT.replace("planned", "published"))
FULL_SITE = (("/wiki/service-a/", "/wiki/service-a/question-a/"), ("/wiki/service-a/", "/service-a/"),
             ("/wiki/service-a/", "/about/"), ("/wiki/service-a/question-a/", "/wiki/service-a"),
             ("/wiki/service-a/question-a/", "/service-a/"), ("/wiki/service-a/question-a/", "/about/"),
             ("/service-a/", "/wiki/service-a/"), ("/about/", ""))


class ReconcileTest(Base):
    def reconcile(self, pages, edges, **kw):
        m = self.check(doc(pages=pages))
        self.assertEqual(m.findings, [])
        return map_file.reconcile(m, snap(*edges, **kw))

    def test_clean_site_up_to_trailing_slash(self):
        self.assertTrue(self.reconcile(PUBLISHED, FULL_SITE).empty())

    def test_missing_link_on_published_page(self):
        edges = tuple(e for e in FULL_SITE if e != ("/wiki/service-a/question-a/", "/service-a/"))
        rec = self.reconcile(PUBLISHED, edges)
        self.assertEqual(rec.missing_links, [("service-a-pain", "service-a-price", "записатися на татуювання", "uk")])
        self.assertEqual((rec.no_byline, rec.orphans, rec.outside, rec.already_live, rec.missing_pages), ([], [], [], [], []))

    def test_links_from_or_to_unpublished_pages_are_not_expected(self):
        rec = self.reconcile((HUB.replace("planned", "published"), PAIN, PRICE, EXPERT.replace("planned", "published")),
                             tuple(e for e in FULL_SITE if "/wiki/service-a/question" not in e[0] + e[1]))
        self.assertTrue(rec.empty())
        rec = self.reconcile((HUB, PAIN, PRICE, EXPERT), (("/service-a/", ""),))
        self.assertTrue(rec.empty())

    def test_no_byline(self):
        rec = self.reconcile(PUBLISHED, tuple(e for e in FULL_SITE if e != ("/wiki/service-a/", "/about/")))
        self.assertEqual(rec.no_byline, [("/wiki/service-a/", "/about/")])

    def test_already_live_and_missing_page(self):
        pages = (HUB.replace("planned", "published"), PAIN, PRICE, EXPERT.replace("planned", "published"))
        rec = self.reconcile(pages, FULL_SITE, status={"/service-a/": "404"})
        self.assertEqual(rec.already_live, [("/wiki/service-a/question-a/", "planned")])
        self.assertEqual(rec.missing_pages, [("/service-a/", "404")])
        rec = self.reconcile(pages, tuple(e for e in FULL_SITE if e[0] != "/service-a/"))
        self.assertIn(("/service-a/", "нет в снимке"), rec.missing_pages)

    def test_outside_the_map_and_orphan(self):
        edges = tuple(e for e in FULL_SITE if e[1] != "/wiki/service-a/question-a/") + (("/wiki/old-post/", ""),)
        rec = self.reconcile(PUBLISHED, edges)
        self.assertEqual(rec.outside, ["/wiki/old-post/"])
        self.assertEqual(rec.orphans, ["/wiki/service-a/question-a/"])


NX_SITE = ("| ru | https://nx-p.com | /obzory/ /kak-smotret/ | manual 2026-10-10 |",
           "| ru | https://usa.nx-p.com | | manual 2026-10-10 |",
           "| ru | https://germany.nx-p.com | | manual 2026-10-10 |")
NX_HOME = "| home | service | | home-c | ru | / | published |"
NX_USA = "| usa | service | | usa-c | ru | https://usa.nx-p.com/ | published |"
NX_GERMANY = "| germany | service | | germany-c | ru | https://germany.nx-p.com/ | published |"
NX_REVIEWS = "| obzory | hub | | obzory-c | ru | /obzory/ | published |"
NX_HOWTO = "| iptv | question | obzory | iptv-c | ru | /kak-smotret/iptv/ | published |"
NX_AUTHOR = "| avtor | expert | | | ru | /o-proekte/ | published |"
NX_PAGES = (NX_HOME, NX_USA, NX_GERMANY, NX_REVIEWS, NX_HOWTO, NX_AUTHOR)
NX_LINKS = (
    "| obzory | iptv | как смотреть iptv | ru | вопрос под обзорной |",
    "| iptv | obzory | обзоры | ru | вверх к обзорной |",
    "| obzory | home | русское тв за границей | ru | обзорная ведёт к услуге |",
    "| iptv | usa | русское тв в сша | ru | вопрос ведёт к услуге страны |",
    "| usa | iptv | как смотреть iptv | ru | страна отдаёт вес вопросу |",
    "| home | obzory | обзоры | ru | главная отдаёт вес обзорной |",
)
NX_CORE = core(*((c, "ru") for c in ("home-c", "usa-c", "germany-c", "obzory-c", "iptv-c", "kak-c")))
NX = "https://nx-p.com"
USA = "https://usa.nx-p.com"


def nx(site=NX_SITE, pages=NX_PAGES, links=NX_LINKS):
    return doc(site=site, pages=pages, links=links)


class MultiHostTest(Base):
    """One language on several hosts: a path belongs to the first `Site` row of its language, a full address names its host."""

    def check(self, text, langs=frozenset({"ru"}), core_=NX_CORE):
        return super().check(text, langs=langs, core_=core_)

    def test_roots_of_two_hosts_and_a_cross_host_link_pass(self):
        m = self.check(nx())
        self.assertEqual(m.findings, [])
        self.assertEqual(map_file.summary(m), (6, 6, 6))

    def test_cross_host_link_is_the_only_service_link(self):
        text = nx(links=tuple(l for l in NX_LINKS if "в сша" not in l))
        self.assertFinding(text, NX_HOWTO, "page", "нет связи на service")

    def test_two_kb_prefixes_on_one_host(self):
        under_second = NX_HOWTO.replace("/kak-smotret/iptv/", "/kak-smotret/sputnik/")
        self.assertEqual(self.check(nx(pages=(NX_HOME, NX_USA, NX_GERMANY, NX_REVIEWS, under_second, NX_AUTHOR))).findings, [])
        for url in ("/blog/iptv/", "https://usa.nx-p.com/kak-smotret/iptv/"):
            row = NX_HOWTO.replace("/kak-smotret/iptv/", url)
            with self.subTest(url=url):
                self.assertFinding(nx(pages=(NX_HOME, NX_USA, NX_GERMANY, NX_REVIEWS, row, NX_AUTHOR)), row, "url", "вне kb_prefix")

    def test_full_address_must_name_a_host_of_its_language(self):
        france = "| france | service | | kak-c | ru | https://france.nx-p.com/ | published |"
        self.assertFinding(nx(pages=NX_PAGES + (france,)), france, "url", "хост не в Site языка")

    def test_one_address_twice_is_a_repeat(self):
        usa_twice = NX_GERMANY.replace("https://germany.nx-p.com/", "https://usa.nx-p.com/")
        self.assertFinding(nx(pages=(NX_HOME, NX_USA, usa_twice, NX_REVIEWS, NX_HOWTO, NX_AUTHOR)), usa_twice, "url", "повтор")
        home_full = NX_GERMANY.replace("https://germany.nx-p.com/", "https://nx-p.com/")
        self.assertFinding(nx(pages=(NX_HOME, NX_USA, home_full, NX_REVIEWS, NX_HOWTO, NX_AUTHOR)), home_full, "url", "повтор")

    def test_site_rows_per_host(self):
        text = nx(site=NX_SITE + (NX_SITE[1].replace("https://usa", "https://www.usa"),))
        self.assertIn((line_of(text, "https://www.usa"), "base_url", "повтор"), self.check(text).findings)
        bad = NX_SITE[0].replace("/obzory/ /kak-smotret/", "/obzory/ kak-smotret")
        self.assertFinding(nx(site=(bad,) + NX_SITE[1:]), "| ru | https://nx-p.com |", "kb_prefix", "не путь раздела")

    def snapshot(self, *edges, status=None):
        status = status or {}
        return [{"from_url": f, "http_status": status.get(f, "200"), "to_url": t, "anchor": "a"} for f, t in edges]

    LIVE = ((NX + "/", NX + "/obzory/"), (NX + "/obzory/", NX + "/kak-smotret/iptv/"), (NX + "/obzory/", NX + "/"),
            (NX + "/obzory/", NX + "/o-proekte/"), (NX + "/kak-smotret/iptv/", NX + "/obzory/"),
            (NX + "/kak-smotret/iptv/", USA + "/"), (NX + "/kak-smotret/iptv/", NX + "/o-proekte/"),
            (USA + "/", NX + "/kak-smotret/iptv/"), ("https://germany.nx-p.com/", ""), (NX + "/o-proekte/", ""))

    def test_reconcile_sees_cross_host_links_and_tells_roots_apart(self):
        m = self.check(nx())
        self.assertTrue(map_file.reconcile(m, self.snapshot(*self.LIVE)).empty())
        rec = map_file.reconcile(m, self.snapshot(*(e for e in self.LIVE if e != (USA + "/", NX + "/kak-smotret/iptv/"))))
        self.assertEqual(rec.missing_links, [("usa", "iptv", "как смотреть iptv", "ru")])
        self.assertEqual(rec.missing_pages, [("https://usa.nx-p.com/", "нет в снимке")])

    def test_outside_is_matched_per_host(self):
        m = self.check(nx())
        extra = ((NX + "/kak-smotret/old/", ""), (USA + "/obzory/x/", ""))
        rec = map_file.reconcile(m, self.snapshot(*(self.LIVE + extra)))
        self.assertEqual(rec.outside, ["/kak-smotret/old/"])


class MissingInputsTest(Base):
    def test_rules_needing_domain_or_core_are_skipped(self):
        text = doc(pages=(HUB.replace("service-a-info", "unknown-cluster"), PAIN, PRICE, EXPERT))
        m = self.check(text, langs=None, core_=None)
        self.assertEqual(m.findings, [])


if __name__ == "__main__":
    unittest.main()
