"""Tests for audit_measures.py — run: python3 -m unittest discover -s ~/.claude/skills/seo/tests -v"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import audit_measures as am  # noqa: E402

BASE = "https://example.com"


def link(src, dst, anchor="", status="200", lang="uk"):
    return {"source": "site-crawl", "fetched_at": "2026-10-16T10:00:00+03:00", "geo": "", "lang": lang,
            "from_url": BASE + src, "http_status": status, "to_url": BASE + dst if dst else "", "anchor": anchor}


def page(src, status="200", lang="uk"):
    return link(src, "", status=status, lang=lang if status == "200" else "")


def redirect(src, dst, status="301"):
    return {"source": "site-crawl", "fetched_at": "2026-10-16T10:00:00+03:00", "geo": "", "lang": "",
            "from_url": BASE + src, "http_status": status, "to_url": BASE + dst, "anchor": ""}


def gsc(query, path, impressions, position, clicks=0):
    return {"source": "gsc", "fetched_at": "2026-10-16T10:00:00+03:00", "geo": "", "lang": "", "query": query,
            "page": BASE + path, "clicks": str(clicks), "impressions": str(impressions), "position": str(position),
            "start_date": "2026-07-15", "end_date": "2026-10-13"}


def core(query, cluster, lang="uk"):
    return {"query": query, "lang": lang, "cluster": cluster}


def inputs(rows, gsc_rows=None, core_rows=None, services=None, stop=None, langs=("uk",)):
    return am.Inputs(am.Graph(rows), gsc=gsc_rows, core=core_rows, services=services,
                     stop_list=stop if stop is not None else {"uk": {"читати далі", "тут"}, "en": {"read more"}},
                     langs=set(langs))


class PageKeyTest(unittest.TestCase):
    def test_drops_scheme_host_www_query_fragment(self):
        self.assertEqual(am.page_key("https://www.example.com/Uk/Price/?utm=1#top"), "/Uk/Price/")

    def test_keeps_trailing_slash_difference(self):
        self.assertNotEqual(am.page_key("https://example.com/a"), am.page_key("https://example.com/a/"))

    def test_empty_path_is_root(self):
        self.assertEqual(am.page_key("https://example.com"), "/")

    def test_www_is_the_same_host(self):
        g = am.Graph([link("/", "/a/"), {**page("/a/"), "from_url": "https://www.example.com/a/"}])
        self.assertEqual(g.pages, {"/", "/a/"})


USA = "https://usa.example.com"


class MultiHostTest(unittest.TestCase):
    """The first host of the snapshot keeps path keys; another host of the site is keyed by its full address."""

    def rows(self):
        return [link("/", "/a/", "a"), {**link("/a/", "", "сша"), "to_url": USA + "/"},
                {**link("/", "", "x"), "from_url": USA + "/", "to_url": BASE + "/a/"},
                {**page("/"), "from_url": USA + "/b/"}]

    def test_keys_and_cross_host_edges(self):
        g = am.Graph(self.rows())
        self.assertEqual(g.host, "example.com")
        self.assertEqual(g.pages, {"/", "/a/", USA + "/", USA + "/b/"})
        self.assertIn(("/a/", USA + "/"), g.edges)
        self.assertIn((USA + "/", "/a/"), g.edges)
        self.assertEqual(am.page_key(USA + "/b/?x=1", g.host), USA + "/b/")
        self.assertEqual(am.page_key("https://www.example.com/a/", g.host), "/a/")

    def test_root_of_every_host_is_not_an_orphan(self):
        found, _ = am.orphans(inputs(self.rows()))
        self.assertEqual([f.page for f in found], [USA + "/b/"])

    def test_pagerank_keeps_the_two_roots_apart(self):
        inp = inputs(self.rows())
        before = am.pagerank(inp.graph.nodes, inp.graph.edges)
        self.assertEqual(set(before), {"/", "/a/", USA + "/", USA + "/b/"})
        self.assertAlmostEqual(sum(before.values()), 1.0)

    def test_gsc_rows_of_the_second_host_meet_its_keys(self):
        rows = [r for r in self.rows()] + [{**page("/"), "from_url": USA + "/c/"}]
        g = [{**gsc("тв сша", "/", 300, 11), "page": USA + "/c/"}, {**gsc("тв сша", "/", 200, 4), "page": USA + "/"}]
        found, _ = am.striking(inputs(rows, gsc_rows=g, core_rows=[core("тв сша", "usa")]))
        self.assertEqual([(f.page, f.facts["donors"]) for f in found], [(USA + "/c/", [[USA + "/", 200]])])


class PersonalTest(unittest.TestCase):
    def test_dated_slug_and_numeric_id_in_a_path_are_not_a_phone(self):
        for text in ("ссылка на /blog/2024-01-15-post/ (404), анкор «x»", "доноры без ссылки: /p/1234567890/ (12)"):
            self.assertFalse(am.personal(text), text)

    def test_phone_email_and_query_values_are(self):
        for text in ("позвонить +380 67 123 45 67", "написать expert-a@example.com", "ссылка на /a/?utm_source=x",
                     "/user/expert-a@example.com/"):
            self.assertTrue(am.personal(text), text)

    def test_personal_anchor_is_masked_in_the_finding(self):
        rows = [link("/", "/old/", "067 123 45 67"), page("/old/", "404")]
        found, _ = am.broken_links(inputs(rows))
        self.assertEqual(found[0].facts["anchor"], "…")
        self.assertFalse(am.personal(found[0].measured))


class BrokenLinksTest(unittest.TestCase):
    def test_link_to_404_is_a_finding_on_the_source_page(self):
        found, skipped = am.broken_links(inputs([link("/", "/old/", "прайс"), page("/old/", "404")]))
        self.assertEqual([(f.page, f.detail) for f in found], [("/", "/old/")])
        self.assertIn("404", found[0].measured)
        self.assertIn("прайс", found[0].measured)
        self.assertEqual(skipped, [])

    def test_link_to_live_or_uncrawled_page_is_no_finding(self):
        found, _ = am.broken_links(inputs([link("/", "/a/"), link("/", "/never/"), page("/a/")]))
        self.assertEqual(found, [])

    def test_same_link_twice_is_one_finding(self):
        rows = [link("/", "/old/", "прайс"), link("/", "/old/", "ціни"), page("/old/", "404")]
        self.assertEqual(len(am.broken_links(inputs(rows))[0]), 1)


class RedirectLinksTest(unittest.TestCase):
    def test_link_to_internal_redirect_names_the_final_address(self):
        rows = [link("/", "/old/"), redirect("/old/", "/mid/"), redirect("/mid/", "/new/"), page("/new/")]
        found, _ = am.redirect_links(inputs(rows))
        self.assertEqual([(f.page, f.detail) for f in found], [("/", "/old/")])
        self.assertEqual(found[0].facts["final"], "/new/")

    def test_no_redirect_rows_no_findings(self):
        self.assertEqual(am.redirect_links(inputs([link("/", "/a/"), page("/a/")]))[0], [])


class OrphansTest(unittest.TestCase):
    def test_page_without_incoming_links_is_an_orphan(self):
        found, _ = am.orphans(inputs([link("/", "/a/"), page("/a/"), page("/lonely/")]))
        self.assertEqual([f.page for f in found], ["/lonely/"])

    def test_home_is_never_an_orphan(self):
        self.assertEqual(am.orphans(inputs([page("/")]))[0], [])

    def test_redirect_edge_counts_as_incoming(self):
        rows = [link("/", "/old/"), redirect("/old/", "/new/"), page("/new/")]
        self.assertEqual(am.orphans(inputs(rows))[0], [])

    def test_self_link_is_not_incoming(self):
        self.assertEqual([f.page for f in am.orphans(inputs([page("/"), link("/a/", "/a/")]))[0]], ["/a/"])

    def test_non_200_page_is_not_an_orphan(self):
        self.assertEqual(am.orphans(inputs([page("/"), page("/gone/", "404")]))[0], [])

    def test_without_impressions_the_choice_is_remove_or_link(self):
        rows = [page("/"), page("/lonely/"), page("/seen/")]
        found, _ = am.orphans(inputs(rows, gsc_rows=[gsc("q", "/seen/", 50, 3)]))
        by_page = {f.page: f.facts["impressions"] for f in found}
        self.assertEqual(by_page, {"/lonely/": 0, "/seen/": 50})

    def test_without_gsc_impressions_are_unknown(self):
        found, _ = am.orphans(inputs([page("/"), page("/lonely/")]))
        self.assertIsNone(found[0].facts["impressions"])

    def test_incomplete_crawl_says_the_link_may_sit_on_an_unfetched_page(self):
        found, _ = am.orphans(inputs([link("/", "/never-fetched/"), page("/lonely/")]))
        self.assertTrue(found[0].facts["incomplete"])
        self.assertIn("обход неполный — адресов без строки: 1", found[0].measured)
        found, _ = am.orphans(inputs([page("/"), page("/lonely/")]))
        self.assertNotIn("обход неполный", found[0].measured)


class GenericAnchorsTest(unittest.TestCase):
    def test_stop_list_anchor_of_the_page_language(self):
        rows = [link("/", "/a/", " Читати  далі "), page("/a/")]
        found, _ = am.generic_anchors(inputs(rows))
        self.assertEqual([(f.page, f.detail) for f in found], [("/", "«читати далі» → /a/")])

    def test_language_subtag_is_used(self):
        rows = [link("/", "/a/", "Read more", lang="en-GB"), page("/a/")]
        self.assertEqual(len(am.generic_anchors(inputs(rows, langs=("uk", "en")))[0]), 1)

    def test_empty_page_language_checks_all_domain_languages(self):
        rows = [link("/", "/a/", "read more", lang=""), page("/a/")]
        self.assertEqual(len(am.generic_anchors(inputs(rows, langs=("uk", "en")))[0]), 1)

    def test_language_without_stop_list_is_skipped_by_name(self):
        rows = [link("/", "/a/", "mehr lesen", lang="de"), page("/a/", lang="de")]
        found, skipped = am.generic_anchors(inputs(rows))
        self.assertEqual(found, [])
        self.assertEqual(skipped, ["нет стоп-листа для языка de"])

    def test_descriptive_anchor_is_no_finding(self):
        self.assertEqual(am.generic_anchors(inputs([link("/", "/a/", "ціни на татуювання"), page("/a/")]))[0], [])


class AnchorConflictsTest(unittest.TestCase):
    def test_one_anchor_to_two_addresses(self):
        rows = [link("/", "/a/", "Ціни"), link("/b/", "/c/", "ціни"), page("/a/"), page("/c/")]
        found, _ = am.anchor_conflicts(inputs(rows))
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].facts["targets"], ["/a/", "/c/"])
        self.assertEqual(found[0].page, "/")

    def test_same_anchor_same_address_is_fine(self):
        rows = [link("/", "/a/", "ціни"), link("/b/", "/a/", "ціни"), page("/a/")]
        self.assertEqual(am.anchor_conflicts(inputs(rows))[0], [])

    def test_empty_and_stop_list_anchors_are_not_conflicts(self):
        rows = [link("/", "/a/", ""), link("/", "/c/", ""), link("/", "/a/", "тут"), link("/", "/c/", "тут")]
        self.assertEqual(am.anchor_conflicts(inputs(rows))[0], [])

    def test_different_languages_do_not_conflict(self):
        rows = [link("/", "/a/", "spa", lang="uk"), link("/en/", "/en/a/", "spa", lang="en")]
        self.assertEqual(am.anchor_conflicts(inputs(rows))[0], [])


class StrikingTest(unittest.TestCase):
    def site(self, extra=()):
        return [page("/"), page("/target/"), page("/donor/"), page("/donor2/"), *extra]

    def core_rows(self):
        return [core("татуювання ціна", "service-a-price"), core("татуювання київ", "service-a-price"),
                core("послуга б", "service-b")]

    def test_page_in_8_to_15_with_impressions_gets_donors(self):
        g = [gsc("татуювання ціна", "/target/", 300, 11), gsc("татуювання київ", "/target/", 100, 9),
             gsc("татуювання ціна", "/donor/", 80, 4), gsc("татуювання київ", "/donor2/", 20, 6)]
        found, skipped = am.striking(inputs(self.site(), gsc_rows=g, core_rows=self.core_rows()))
        self.assertEqual(skipped, [])
        self.assertEqual([f.page for f in found], ["/target/"])
        f = found[0]
        self.assertEqual(f.facts["impressions"], 400)
        self.assertAlmostEqual(f.facts["position"], 10.5)
        self.assertEqual(f.facts["donors"], [["/donor/", 80], ["/donor2/", 20]])
        self.assertEqual(f.facts["anchor"], "татуювання ціна")
        self.assertEqual(f.facts["cluster"], "service-a-price")

    def test_donor_already_linking_is_excluded(self):
        g = [gsc("татуювання ціна", "/target/", 300, 11), gsc("татуювання ціна", "/donor/", 80, 4),
             gsc("татуювання ціна", "/donor2/", 10, 7)]
        found, _ = am.striking(inputs(self.site([link("/donor/", "/target/")]), gsc_rows=g,
                                      core_rows=self.core_rows()))
        self.assertEqual(found[0].facts["donors"], [["/donor2/", 10]])

    def test_at_most_three_donors_ties_by_key(self):
        site = [page("/"), page("/target/")] + [page(f"/d{i}/") for i in range(5)]
        g = [gsc("татуювання ціна", "/target/", 300, 11)] + [gsc("татуювання ціна", f"/d{i}/", 10, 5) for i in range(5)]
        found, _ = am.striking(inputs(site, gsc_rows=g, core_rows=self.core_rows()))
        self.assertEqual([d[0] for d in found[0].facts["donors"]], ["/d0/", "/d1/", "/d2/"])

    def test_boundaries_8_and_15_included(self):
        for pos, expected in ((8.0, 1), (15.0, 1), (7.9, 0), (15.1, 0)):
            g = [gsc("татуювання ціна", "/target/", 300, pos), gsc("татуювання ціна", "/donor/", 10, 3)]
            found, _ = am.striking(inputs(self.site(), gsc_rows=g, core_rows=self.core_rows()))
            self.assertEqual(len(found), expected, pos)

    def test_below_threshold_page_is_no_finding(self):
        g = [gsc("татуювання ціна", "/target/", 300, 11), gsc("послуга б", "/donor2/", 99, 11),
             gsc("татуювання ціна", "/donor/", 10, 3)]
        found, _ = am.striking(inputs(self.site(), gsc_rows=g, core_rows=self.core_rows()))
        self.assertEqual([f.page for f in found], ["/target/"])

    def test_no_page_reaches_threshold_is_too_little_data(self):
        g = [gsc("татуювання ціна", "/target/", 99, 11)]
        found, skipped = am.striking(inputs(self.site(), gsc_rows=g, core_rows=self.core_rows()))
        self.assertEqual(found, [])
        self.assertEqual(skipped, [f"данных мало: ни одна страница не набрала {am.STRIKING_MIN_IMPRESSIONS} показов"])

    def test_without_donors_skipped_with_page(self):
        g = [gsc("татуювання ціна", "/target/", 300, 11)]
        found, skipped = am.striking(inputs(self.site(), gsc_rows=g, core_rows=self.core_rows()))
        self.assertEqual(found, [])
        self.assertEqual(skipped, ["/target/: нет доноров"])

    def test_query_in_two_clusters_does_not_set_the_cluster(self):
        rows = [core("татуювання", "a"), core("татуювання", "b")]
        g = [gsc("татуювання", "/target/", 300, 11), gsc("татуювання", "/donor/", 10, 3)]
        found, skipped = am.striking(inputs(self.site(), gsc_rows=g, core_rows=rows))
        self.assertEqual(found, [])
        self.assertEqual(skipped, ["/target/: запросы страницы не найдены в core.csv"])

    def test_missing_inputs(self):
        self.assertEqual(am.striking(inputs(self.site(), core_rows=self.core_rows()))[1],
                         ["нет снимка Search Console"])
        self.assertEqual(am.striking(inputs(self.site(), gsc_rows=[]))[1], ["нет core.csv"])

    def test_zero_impression_row_does_not_set_the_cluster(self):
        # Before the fix this picked a cluster with no anchor to offer and raised IndexError.
        g = [gsc("татуювання ціна", "/target/", 0, 11), gsc("не з ядра", "/target/", 300, 11),
             gsc("татуювання ціна", "/donor/", 10, 3)]
        found, skipped = am.striking(inputs(self.site(), gsc_rows=g, core_rows=self.core_rows()))
        self.assertEqual(found, [])
        self.assertEqual(skipped, ["/target/: запросы страницы не найдены в core.csv"])

    def test_donor_not_on_the_site_is_excluded(self):
        g = [gsc("татуювання ціна", "/target/", 300, 11), gsc("татуювання ціна", "/ghost/", 50, 3)]
        found, skipped = am.striking(inputs(self.site(), gsc_rows=g, core_rows=self.core_rows()))
        self.assertEqual(skipped, ["/target/: нет доноров"])


class LinkCountTest(unittest.TestCase):
    def test_more_than_max_unique_addresses(self):
        rows = [link("/", f"/p{i}/") for i in range(am.LINKS_PER_PAGE_MAX + 1)] + [link("/", "/p0/")]
        found, _ = am.link_count(inputs(rows))
        self.assertEqual([f.page for f in found], ["/"])
        self.assertEqual(found[0].facts["count"], am.LINKS_PER_PAGE_MAX + 1)

    def test_exactly_max_is_fine(self):
        rows = [link("/", f"/p{i}/") for i in range(am.LINKS_PER_PAGE_MAX)]
        self.assertEqual(am.link_count(inputs(rows))[0], [])


class PagerankTest(unittest.TestCase):
    def test_sums_to_one_and_handles_dangling(self):
        nodes = ["/", "/a/", "/b/"]
        pr = am.pagerank(nodes, {("/", "/a/"), ("/a/", "/")})
        self.assertAlmostEqual(sum(pr.values()), 1.0, places=9)
        self.assertGreater(pr["/"], pr["/b/"])

    def test_extra_edges_raise_the_target(self):
        rows = [link("/", "/a/"), link("/a/", "/"), page("/b/"), link("/c/", "/")]
        table = am.pagerank_table(inputs(rows), [("/a/", "/b/")])
        b = [r for r in table if r["page"] == "/b/"][0]
        self.assertGreater(b["after"], b["before"])
        self.assertGreater(b["delta"], 0)
        self.assertIsInstance(b["delta"], int)

    def test_values_are_rounded_to_four_places(self):
        rows = [link("/", "/a/"), link("/a/", "/"), page("/b/")]
        for r in am.pagerank_table(inputs(rows), [("/", "/b/")]):
            self.assertEqual(r["before"], round(r["before"], 4))

    def test_only_notable_changes_are_listed(self):
        rows = [link("/", "/a/"), link("/a/", "/")]
        self.assertEqual(am.pagerank_table(inputs(rows), []), [])

    def test_service_losing_weight_is_marked(self):
        rows = [link("/", "/svc/"), link("/svc/", "/"), link("/x/", "/svc/"), page("/t/"), link("/", "/x/")]
        table = am.pagerank_table(inputs(rows, services={"/svc/"}), [("/", "/t/"), ("/x/", "/t/")])
        svc = [r for r in table if r["page"] == "/svc/"]
        self.assertTrue(svc and svc[0]["service_loses"])

    def test_deterministic(self):
        rows = [link("/", "/a/"), link("/a/", "/b/"), link("/b/", "/"), page("/c/")]
        self.assertEqual(am.pagerank_table(inputs(rows), [("/", "/c/")]),
                         am.pagerank_table(inputs(rows), [("/", "/c/")]))


class RegistryTest(unittest.TestCase):
    def test_every_measure_answers_on_an_empty_site(self):
        for name, fn in am.MEASURES.items():
            with self.subTest(measure=name):
                found, skipped = fn(inputs([]))
                self.assertEqual(found, [])
                self.assertIsInstance(skipped, list)

    def test_threshold_names_are_the_module_constants(self):
        # The catalog names a threshold by the constant; a renamed constant must not leave a stale value behind.
        for name, value in am.THRESHOLDS.items():
            self.assertEqual(getattr(am, name), value, name)


IMG = BASE + "/images/og.jpg"


def facts(path, image=IMG, status="200", ctype="image/jpeg", width="1200", height="630", location=""):
    """A row of the crawl's page facts file; `image=""` is a page that declares no og:image."""
    if not image:
        status = ctype = width = height = ""
    return {"source": "site-crawl", "fetched_at": "2026-11-30T10:00:00+02:00", "geo": "", "lang": "en",
            "url": BASE + path, "http_status": "200", "og_image": image, "og_image_status": status,
            "og_image_type": ctype, "og_image_width": width, "og_image_height": height, "og_image_location": location}


def preview_inputs(rows):
    return am.Inputs(am.Graph([page("/"), page("/a/"), page("/b/")]), pages=rows)


class LinkPreviewTest(unittest.TestCase):
    def found(self, measure, rows):
        found, skipped = am.MEASURES[measure](preview_inputs(rows))
        self.assertEqual(skipped, [])
        return [(f.page, f.detail, f.facts) for f in found]

    def test_every_rule_skips_without_the_pages_file(self):
        for measure in ("preview_missing", "preview_broken", "preview_narrow"):
            with self.subTest(measure=measure):
                found, skipped = am.MEASURES[measure](am.Inputs(am.Graph([page("/")])))
                self.assertEqual((found, skipped), ([], ["нет файла страниц обхода"]))

    def test_missing_finds_only_pages_without_an_image(self):
        self.assertEqual(self.found("preview_missing", [facts("/"), facts("/a/", image="")]), [("/a/", "", {})])

    def test_broken_finds_every_answer_but_200_with_an_image_type(self):
        rows = [facts("/", status="404", ctype=""), facts("/a/", status="error", ctype=""),
                facts("/b/", ctype="text/html", width="", height="")]
        self.assertEqual(self.found("preview_broken", rows), [
            ("/", IMG, {"image": IMG, "status": "404", "type": ""}),
            ("/a/", IMG, {"image": IMG, "status": "error", "type": ""}),
            ("/b/", IMG, {"image": IMG, "status": "200", "type": "text/html"}),
        ])

    def test_broken_is_silent_on_loaded_svg_foreign_and_left_site_images(self):
        rows = [facts("/", ctype="image/svg+xml", width="", height=""),
                facts("/a/", image="https://img.youtube.com/vi/x/0.jpg", status="", ctype="", width="", height=""),
                facts("/b/", status="302", ctype="", width="", height="", location="https://cdn.example.net/og.jpg")]
        self.assertEqual(self.found("preview_broken", rows), [])

    def test_broken_counts_a_3xx_without_target(self):
        self.assertEqual(self.found("preview_broken", [facts("/", status="302", ctype="", width="", height="")]),
                         [("/", IMG, {"image": IMG, "status": "302", "type": ""})])

    def test_narrow_finds_a_loaded_image_below_the_threshold(self):
        rows = [facts("/", width="600", height="315"), facts("/a/", width=str(am.PREVIEW_MIN_WIDTH)),
                facts("/b/", width="", height="")]
        self.assertEqual(self.found("preview_narrow", rows),
                         [("/", IMG, {"image": IMG, "width": "600", "height": "315"})])

    def test_narrow_leaves_an_image_that_did_not_load_to_broken(self):
        self.assertEqual(self.found("preview_narrow", [facts("/", status="404", ctype="", width="600")]), [])

    def test_query_of_the_image_is_cut_in_what_the_audit_file_keeps(self):
        img = BASE + "/_next/image?url=%2Fog.jpg&w=640"
        found, _ = am.preview_narrow(preview_inputs([facts("/", image=img, width="640")]))
        self.assertEqual((found[0].detail, found[0].facts["image"]), (BASE + "/_next/image?…", img))
        self.assertFalse(am.personal(found[0].detail) or am.personal(found[0].measured))

    def test_threshold_is_registered(self):
        self.assertEqual((am.PREVIEW_MIN_WIDTH, am.THRESHOLDS["PREVIEW_MIN_WIDTH"]), (1200, 1200))


if __name__ == "__main__":
    unittest.main()
