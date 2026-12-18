"""Tests for serp_file.py — run: python3 -m unittest discover -s ~/.claude/skills/seo/tests -v"""
import copy
import datetime
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import serp_file  # noqa: E402

TODAY = datetime.date(2026, 10, 11)


def snapshot(query="татуювання", lang="uk", geo="kyiv", lat=50.4501, lng=30.5234, results=3, **extra):
    data = {
        "source": "serp-browser", "fetched_at": "2026-10-11T00:19:18+03:00", "geo": geo, "lang": lang,
        "query": query, "lat": lat, "lng": lng,
        "location_label": serp_file.DEVICE_LABELS.get(lang, ""), "location_place": "Україна Хрещатий яр, Київ",
        "depth": results,
        "organic": [{"position": i + 1, "title": f"t{i}", "display_url": f"https://site{i}.example › a", "snippet": ""}
                    for i in range(results)],
        "suggestions": ["татуювання ціна"], "paa": ["Скільки триває?"],
    }
    data.update(extra)
    return data


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def put(self, data, name=None):
        rel = name or serp_file.rel_name(TODAY, data["geo"], data["lang"], data["query"])
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return p

    def findings(self, data, name=None):
        return serp_file.read(self.put(data, name)).findings


class SlugTest(unittest.TestCase):
    def test_transliterated_with_hash_and_contract_shape(self):
        s = serp_file.slug("uk", "Татуювання ціна!")
        self.assertRegex(s, r"^tatuyuvannya-tsina-[0-9a-f]{6}$")
        self.assertRegex(serp_file.slug("en", "  "), r"^q-[0-9a-f]{6}$")

    def test_same_text_in_two_languages_gets_two_names(self):
        self.assertNotEqual(serp_file.slug("uk", "татуювання"), serp_file.slug("ru", "татуювання"))
        self.assertEqual(serp_file.slug("uk", "татуювання"), serp_file.slug("uk", "татуювання"))

    def test_length_capped(self):
        s = serp_file.slug("uk", "дуже " * 40)
        self.assertLessEqual(len(s), 60 + 7)
        self.assertNotIn("--", s)


class KeyTest(unittest.TestCase):
    def test_cite_normalized(self):
        self.assertEqual(serp_file.key({"display_url": "https://www.example.org › mainua", "title": "x"}), "example.org/mainua")
        self.assertEqual(serp_file.key({"display_url": "https://www.example.org › s...", "title": "x"}), "example.org/s…")
        self.assertEqual(serp_file.key({"display_url": "http://Site.example › a › b…", "title": "x"}), "site.example/a/b…")
        self.assertEqual(serp_file.key({"display_url": "https://alpha.example › ... › Послуга-б", "title": "x"}), "alpha.example/…/послуга-б")
        self.assertEqual(serp_file.key({"display_url": "https://site.example", "title": "x"}), "site.example")

    def test_truncated_cite_matches_what_it_hides(self):
        # Measured on the example.com acceptance 2026-10-11: one page cited as `example.net › ...` and as its full breadcrumb.
        same = serp_file.same
        self.assertTrue(same("example.net/…", "example.net/додому/перманентниймакіяж"))
        self.assertTrue(same("example.net/додому/перманентниймакіяж", "example.net/…"))
        self.assertTrue(same("alpha.example/…/послуга-б", "alpha.example/послуги/послуга-б"))
        self.assertTrue(same("example.org/s…", "example.org/service-a"))
        self.assertTrue(same("a.example/x", "a.example/x"))
        self.assertFalse(same("example.org/s…", "example.org/priceua"))
        self.assertFalse(same("example.net/…", "gamma.example/tseny"))
        self.assertFalse(same("beta.example", "beta.example/tsiny"))
        self.assertFalse(same("title:…", "title:x"))

    def test_shared_counts_each_result_once(self):
        a = ["example.net/…", "a.example/x", "b.example/y"]
        b = ["example.net/додому/п", "example.net/інше", "a.example/x"]
        self.assertEqual(serp_file.shared(a, b), 2)

    def test_not_an_address_keys_on_title(self):
        item = {"display_url": "Лайков: более 250 · 6 лет назад", "title": "Давайте  поговоримо"}
        self.assertEqual(serp_file.key(item), "title:давайте поговоримо")


class ReadTest(Base):
    def test_valid_snapshot(self):
        snap = serp_file.read(self.put(snapshot()))
        self.assertEqual(snap.findings, [])
        self.assertEqual(snap.data["query"], "татуювання")
        self.assertIsNone(snap.partial_depth)

    def test_name_and_json_shape(self):
        self.assertIn((None, "имя не по шаблону YYYY-MM-DD-<geo>-<query-slug>.json"),
                      self.findings(snapshot(), "docs/_local/seo/serp/2026-10-11-kyiv.json"))
        self.assertIn((None, "нечитаем: не JSON"), self.findings("not json", "docs/_local/seo/serp/2026-10-11-kyiv-a.json"))
        self.assertIn((None, "нечитаем: не JSON-объект"), self.findings("[]", "docs/_local/seo/serp/2026-10-11-kyiv-a.json"))

    def test_field_rules(self):
        cases = [
            (dict(source="gsc"), ("source", "не serp-browser")),
            (dict(fetched_at="2026-10-11T00:19:18"), ("fetched_at", "нет даты и времени с поясом")),
            (dict(fetched_at="2026-10-10T23:19:18+03:00"), ("fetched_at", "дата не совпадает с именем")),
            (dict(lat=95), ("lat", "не широта")),
            (dict(lng="30.5"), ("lng", "не долгота")),
            (dict(location_label="За вашою ІР-адресою"), ("location_label", "не метка места с устройства")),
            (dict(depth=5), ("depth", "не равен числу результатов")),
            (dict(suggestions=["a", 1]), ("suggestions", "не список строк")),
            (dict(paa="a"), ("paa", "не список строк")),
        ]
        for change, finding in cases:
            data = snapshot()
            data.update(change)
            self.assertIn(finding, self.findings(data, serp_file.rel_name(TODAY, "kyiv", "uk", "татуювання")), change)

    def test_name_must_match_geo_and_query(self):
        name = serp_file.rel_name(TODAY, "lviv", "uk", "татуювання")
        self.assertIn(("geo", "не совпадает с именем"), self.findings(snapshot(), name))
        name = serp_file.rel_name(TODAY, "kyiv", "ru", "татуювання")
        self.assertIn(("query", "не совпадает с именем"), self.findings(snapshot(), name))

    def test_organic_rules(self):
        data = snapshot()
        data["organic"][1]["position"] = 3
        data["organic"][2]["title"] = " "
        found = self.findings(data)
        self.assertIn(("organic", "результат 2: position не 2"), found)
        self.assertIn(("organic", "результат 3: пустой title"), found)
        data = snapshot(results=0)
        self.assertIn(("depth", "нет результатов"), self.findings(data))

    def test_partial_kept_for_positions(self):
        snap = serp_file.read(self.put(snapshot(partial=True)))
        self.assertEqual((snap.findings, snap.partial_depth), ([], 3))
        self.assertIn(("partial", "не true/false"), self.findings(snapshot(partial="yes")))
        self.assertIn(("partial", "нет целого depth"), self.findings(snapshot(partial=True, depth="3")))


class ReuseAndWriteTest(Base):
    def test_reusable_only_with_same_language_and_coordinates(self):
        self.put(snapshot())
        args = (self.root, TODAY, "kyiv", "uk", "татуювання")
        self.assertIsNotNone(serp_file.reusable(*args, 50.4501, 30.5234))
        self.assertIsNone(serp_file.reusable(*args, 50.45, 30.5234))
        self.assertIsNone(serp_file.reusable(self.root, TODAY, "kyiv", "ru", "татуювання", 50.4501, 30.5234))
        self.assertIsNone(serp_file.reusable(self.root, TODAY + datetime.timedelta(days=1), "kyiv", "uk", "татуювання", 50.4501, 30.5234))

    def test_broken_snapshot_is_not_reusable(self):
        data = snapshot()
        data["depth"] = 7
        self.put(data)
        self.assertIsNone(serp_file.reusable(self.root, TODAY, "kyiv", "uk", "татуювання", 50.4501, 30.5234))

    def test_write_names_by_content_and_reads_back_clean(self):
        rel = serp_file.write(self.root, copy.deepcopy(snapshot()))
        self.assertEqual(rel, serp_file.rel_name(TODAY, "kyiv", "uk", "татуювання"))
        self.assertEqual(serp_file.read(self.root / rel).findings, [])
        self.assertEqual([p.name for p in (self.root / serp_file.SNAPSHOT_DIR).iterdir()], [Path(rel).name])

    def test_place_before_the_label(self):
        footer = "Україна Хрещатий яр, Київ - З вашого пристрою - Оновити місцезнаходження Довідка"
        self.assertEqual(serp_file.place(footer, "З вашого пристрою"), "Україна Хрещатий яр, Київ")


if __name__ == "__main__":
    unittest.main()
