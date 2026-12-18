"""Tests for seo_core.py — run: python3 -m unittest discover -s ~/.claude/skills/seo/tests -v"""
import base64
import csv
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "scripts" / "seo_core.py"
sys.path.insert(0, str(HERE.parent / "scripts"))
import serp_file  # noqa: E402

TODAY = "2026-10-11"
DAY = datetime.date(2026, 10, 11)
DOMAIN = """# Domain

## Geography
| geo | location | lat | lng | source |
|---|---|---|---|---|
| kyiv | Kyiv, Ukraine | 50.4501 | 30.5234 | manual 2026-10-01 |

## Languages
| lang | source |
|---|---|
| uk | manual 2026-10-01 |
| ru | manual 2026-10-01 |

## Offer seeds
| seed | lang | service | source |
|---|---|---|---|
| татуювання | uk | tattoo | manual 2026-10-01 |

## Project constraints
| constraint | source |
|---|---|
"""
HEADER = "query,lang,geo,cluster,intent,volume,volume_source,volume_date,target_url\n"
FOOTER_UK = "Україна Хрещатий яр, Київ - З вашого пристрою - Оновити місцезнаходження Довідка"
FOOTER_LVIV = "Україна Галицький район, Львів - З вашого пристрою - Оновити місцезнаходження Довідка"
FOOTER_IP = "Україна Галицький район, Львів - За вашою ІР-адресою - Оновити місцезнаходження"
FOOTER_RU = "Украина Хрещатий яр, Киев - С вашего устройства - Обновить Справка"
FOOTER_LVIV_RU = "Украина Галицкий район, Львов - С вашего устройства - Обновить Справка"
KYIV_ROW = "| kyiv | Kyiv, Ukraine | 50.4501 | 30.5234 | manual 2026-10-01 |"
TWO_GEOS = DOMAIN.replace(KYIV_ROW, KYIV_ROW + "\n| lviv | Lviv, Ukraine | 49.8397 | 24.0297 | manual 2026-10-01 |")
# Runs the printed collector against a page that only records the order of what reaches the browser.
FAKE_PAGE = """
const fn = eval('(' + require('fs').readFileSync(0, 'utf8') + ')');
const log = [];
const context = { grantPermissions: async () => {}, setGeolocation: async () => log.push('set'),
  cookies: async () => [{ name: 'NID', value: 'x' }, { name: 'UULE', value: 'j+cookie' }] };
const control = { filter: () => control, first: () => control, count: async () => 1,
  click: async () => log.push('click') };
const page = {
  context: () => context, goto: async () => log.push('goto'), url: () => 'u', locator: () => control,
  waitForTimeout: async () => {}, waitForLoadState: async () => {},
  evaluate: async (f) => {
    const s = String(f);
    if (s.includes('/sorry/')) return false;
    return s.includes('footcnt') ? process.env.FOOTER : { organic: [], paa: [] };
  },
};
fn(page).then((out) => console.log(JSON.stringify({ log, status: out.status, cookie: out.location_cookie })));
"""


def uule(lat, lng):
    """The `UULE` cookie as measured on 2026-11-02: a JSON array behind `j+`, coordinates at index 4 in degrees × 1e7."""
    body = [1, 12, 1793653486805000, None, [round(lat * 1e7), round(lng * 1e7)], None, 31000, None, 6]
    return "j+" + base64.b64encode(json.dumps(body, separators=(",", ":")).encode()).decode()


def answer(query="татуювання", lang="uk", results=3, **extra):
    data = {
        "status": "ok", "query": query, "geo": "kyiv", "lang": lang, "lat": 50.4501, "lng": 30.5234,
        "url": "https://www.google.com/search?q=x", "footer": FOOTER_UK, "location_cookie": uule(50.4501, 30.5234),
        "organic": [{"position": i + 1, "title": f"Заголовок {i}", "display_url": f"https://site{i}.example › a", "snippet": "s"}
                    for i in range(results)],
        "suggestions": ["татуювання ціна", "татуювання ціна", " "], "paa": ["Чи боляче?"], "message": "",
    }
    data.update(extra)
    return data


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.write("docs/seo/domain.md", DOMAIN)

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def run_core(self, *args, stdin=None, today=TODAY, pause="0"):
        cmd = [sys.executable, str(SCRIPT), *args, "--root", str(self.root)]
        if today:
            cmd += ["--today", today]
        if args and args[0] == "collect-code":
            cmd += ["--pause", pause]
        return subprocess.run(cmd, input=stdin, capture_output=True, text=True, timeout=60)

    def collect(self, query="татуювання", lang="uk", *extra, **kw):
        return self.run_core("collect-code", "--query", query, "--geo", "kyiv", "--lang", lang, *extra, **kw)

    def save(self, data):
        return self.run_core("save", "-", stdin=data if isinstance(data, str) else json.dumps(data, ensure_ascii=False))

    def ledger(self):
        p = self.root / f"docs/_local/seo/loads/{TODAY}.csv"
        if not p.is_file():
            return []
        with p.open(encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))

    def snapshots(self):
        d = self.root / serp_file.SNAPSHOT_DIR
        return sorted(p.name for p in d.iterdir() if not p.name.startswith(".")) if d.is_dir() else []


def params_of(code):
    m = re.search(r"const P = (\{.*?\});\n", code)
    return json.loads(m.group(1))


class CollectCodeTest(Base):
    def test_prints_the_collector_with_parameters_and_logs_the_load(self):
        r = self.collect("татуювання", "uk", "--suggest")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(r.stdout.startswith("async (page) =>"))
        self.assertNotIn("/*PARAMS*/null", r.stdout)
        p = params_of(r.stdout)
        self.assertEqual((p["query"], p["geo"], p["lang"], p["lat"], p["lng"], p["suggest"], p["depth"]),
                         ("татуювання", "kyiv", "uk", 50.4501, 30.5234, True, 10))
        self.assertEqual((p["device_label"], p["update_label"]), ("З вашого пристрою", "Оновити місцезнаходження"))
        self.assertIn("загрузка 1 из 40", r.stderr)
        rows = self.ledger()
        self.assertEqual([(x["geo"], x["lang"], x["query"]) for x in rows], [("kyiv", "uk", "татуювання")])
        self.assertIsNotNone(datetime.datetime.fromisoformat(rows[0]["issued_at"]).tzinfo)

    @unittest.skipUnless(shutil.which("node"), "node is not installed: the collector's syntax goes unchecked")
    def test_printed_collector_is_one_javascript_function(self):
        r = self.collect('a"b\\c</script> ', "uk", "--suggest")
        check = subprocess.run(["node", "-e", "const f = eval('(' + require('fs').readFileSync(0, 'utf8') + ')');"
                                "if (typeof f !== 'function' || f.length !== 1) process.exit(1);"],
                               input=r.stdout, capture_output=True, text=True, timeout=30)
        self.assertEqual(check.returncode, 0, check.stderr)

    def test_query_text_stays_data(self):
        nasty = 'a"b\\c</script> d`${x}`'
        r = self.collect(nasty, "uk")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn(" ", r.stdout)
        self.assertEqual(params_of(r.stdout)["query"], nasty)
        self.assertFalse(params_of(r.stdout)["suggest"])

    def test_missing_or_broken_domain_names_the_domain_mode(self):
        (self.root / "docs/seo/domain.md").unlink()
        r = self.collect()
        self.assertEqual(r.returncode, 2)
        self.assertIn("`domain`", r.stderr)
        self.write("docs/seo/domain.md", DOMAIN.replace("| 50.4501 |", "| 95 |"))
        r = self.collect()
        self.assertEqual(r.returncode, 2)
        self.assertIn("kyiv", r.stderr)
        self.write("docs/seo/domain.md", DOMAIN)
        self.assertEqual(self.collect("q", "en").returncode, 2)
        self.assertEqual(self.ledger(), [])

    def test_todays_snapshot_is_reused_without_a_load(self):
        self.assertEqual(self.save(answer()).returncode, 0)
        r = self.collect()
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout.strip(), "снимок есть: " + serp_file.rel_name(DAY, "kyiv", "uk", "татуювання"))
        self.assertEqual(self.ledger(), [])
        self.assertEqual(self.collect("татуювання", "ru").returncode, 0)


def lviv(footer=FOOTER_LVIV, **extra):
    extra.setdefault("location_cookie", uule(49.8397, 24.0297))
    return answer(geo="lviv", lat=49.8397, lng=24.0297, footer=footer, **extra)


class TwoGeos(Base):
    def setUp(self):
        super().setUp()
        self.write("docs/seo/domain.md", TWO_GEOS)

    def load(self, geo, query="татуювання"):
        r = self.run_core("collect-code", "--query", query, "--geo", geo, "--lang", "uk")
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout


class RefreshTest(TwoGeos):
    def test_first_load_of_the_day_refreshes(self):
        self.assertTrue(params_of(self.load("kyiv"))["refresh"])

    def test_changed_geography_refreshes(self):
        self.load("kyiv")
        self.assertEqual(self.save(answer()).returncode, 0)
        self.assertTrue(params_of(self.load("lviv"))["refresh"])

    def test_same_geography_after_a_saved_load_does_not_refresh(self):
        self.load("kyiv")
        self.assertEqual(self.save(answer()).returncode, 0)
        self.assertFalse(params_of(self.load("kyiv", "інший"))["refresh"])

    def test_retry_after_a_load_left_unsaved_refreshes(self):
        # A stop keeps the browser on the old place: without this the retry could never leave it.
        self.load("lviv")
        self.assertTrue(params_of(self.load("lviv"))["refresh"])


@unittest.skipUnless(shutil.which("node"), "node is not installed: the collector's behaviour goes unchecked")
class CollectorRunTest(TwoGeos):
    def run_collector(self, code, footer):
        r = subprocess.run(["node", "-e", FAKE_PAGE], input=code, capture_output=True, text=True, timeout=30,
                           env={"PATH": os.environ["PATH"], "FOOTER": footer})
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_refresh_presses_update_under_the_device_label_with_coordinates_set_after_the_load(self):
        out = self.run_collector(self.load("kyiv"), FOOTER_UK)
        self.assertEqual(out, {"log": ["set", "goto", "set", "click"], "status": "ok", "cookie": "j+cookie"})

    def test_no_refresh_leaves_the_device_place_alone(self):
        self.load("kyiv")
        self.assertEqual(self.save(answer()).returncode, 0)
        out = self.run_collector(self.load("kyiv", "інший"), FOOTER_UK)
        self.assertEqual(out["log"], ["set", "goto"])

    def test_place_not_from_the_device_is_updated_without_the_flag(self):
        self.load("kyiv")
        self.assertEqual(self.save(answer()).returncode, 0)
        out = self.run_collector(self.load("kyiv", "інший"), FOOTER_IP)
        self.assertEqual(out["log"], ["set", "goto", "set", "click"])


class DevicePointTest(TwoGeos):
    def test_cookie_of_another_point_stops_even_with_a_place_never_seen(self):
        r = self.save(lviv(location_cookie=uule(52.52, 13.405)))
        self.assertEqual(r.returncode, 4, r.stderr)
        lines = r.stderr.splitlines()
        self.assertEqual(len(lines), 2, r.stderr)
        self.assertIn("город не применился: Google держит точку 52.5200, 13.4050, а нужна 49.8397, 24.0297", lines[0])
        self.assertTrue(lines[1].startswith("нужно от автора: "), lines[1])
        self.assertEqual(self.snapshots(), [])

    def test_own_place_on_the_footer_outweighs_a_cookie_left_at_the_ip_point(self):
        # test-nx-p 2026-11-04: footer named the target city from the device, UULE still held the IP guess of 2026-11-03.
        self.assertEqual(self.save(answer()).returncode, 0)
        r = self.save(answer(query="інший", location_cookie=uule(49.8012, 24.0574)))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(self.snapshots()), 2)
        self.assertIn("cookie UULE держит точку 49.8012, 24.0574, а не 50.4501, 30.5234: место подтверждено подвалом, как в "
                      + serp_file.rel_name(DAY, "kyiv", "uk", "татуювання"), r.stdout)

    def test_place_new_to_this_point_stops_before_the_cookie_is_read(self):
        self.assertEqual(self.save(answer()).returncode, 0)
        r = self.save(answer(query="інший", footer="Україна Поділ, Київ - З вашого пристрою",
                             location_cookie=uule(49.8012, 24.0574)))
        self.assertEqual(r.returncode, 4, r.stderr)
        self.assertIn("место «Україна Поділ, Київ» не встречалось в снимках этой точки", r.stderr)
        self.assertNotIn("Google держит точку", r.stderr)
        self.assertEqual(len(self.snapshots()), 1)

    def test_first_snapshot_of_a_point_with_a_cookie_far_from_it_stops(self):
        r = self.save(answer(location_cookie=uule(49.8012, 24.0574)))
        self.assertEqual(r.returncode, 4, r.stderr)
        self.assertIn("Google держит точку 49.8012, 24.0574, а нужна 50.4501, 30.5234", r.stderr)
        self.assertEqual(self.snapshots(), [])

    def test_own_place_does_not_hide_another_geography_naming_it(self):
        self.assertEqual(self.save(answer()).returncode, 0)
        r = self.save(lviv(FOOTER_UK, location_cookie=uule(49.8012, 24.0574)))
        self.assertEqual(r.returncode, 4, r.stderr)
        self.assertIn("место другой географии", r.stderr)

    def test_confirmed_point_adds_nothing_to_the_output(self):
        r = self.save(lviv())
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("не подтверждены", r.stdout)

    def test_unreadable_cookie_leaves_the_place_check_and_says_so(self):
        bad = ["", "a+WzEsMTJd", "j+не-base64", "j+" + base64.b64encode(b"[1,12]").decode(),
               "j+" + base64.b64encode(b'[1,12,3,null,["a","b"]]').decode(), None, 7]
        for i, cookie in enumerate(bad):
            r = self.save(lviv(query=f"запит {i}", location_cookie=cookie))
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("координаты не подтверждены: cookie UULE нечитаема, сверено только место", r.stdout)

    def test_measured_cookie_is_read_to_the_point(self):
        cookie = "j+" + base64.b64encode(b"[1,12,1793653486805000,null,[407128000,-740060000],null,31000,null,6]").decode()
        self.assertEqual(serp_file.device_point(cookie), (40.7128, -74.006))


class PointHistoryTest(TwoGeos):
    """A point with clean snapshots accepts only a place they named, whatever the cookie (ADR-035)."""

    def save_new_place(self, data):
        return self.run_core("save", "-", "--new-place", stdin=json.dumps(data, ensure_ascii=False))

    def test_place_never_seen_at_a_point_with_history_stops_even_with_the_cookie_at_the_point(self):
        # test-nx-p 2026-11-06: a second usa load showed the IP place in the footer while UULE already held New York.
        self.assertEqual(self.save(answer()).returncode, 0)
        r = self.save(answer(query="інший", footer=FOOTER_LVIV))
        self.assertEqual(r.returncode, 4, r.stderr)
        lines = r.stderr.splitlines()
        self.assertEqual(len(lines), 2, r.stderr)
        self.assertIn("город не применился: место «Україна Галицький район, Львів» не встречалось в снимках этой точки, "
                      "её место — «Україна Хрещатий яр, Київ», как в " + serp_file.rel_name(DAY, "kyiv", "uk", "татуювання"),
                      lines[0])
        self.assertIn("--new-place", lines[1])
        self.assertEqual(len(self.snapshots()), 1)

    def test_first_snapshot_of_a_point_takes_any_place_its_cookie_confirms(self):
        r = self.save(answer(footer=FOOTER_LVIV))
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_new_place_is_written_on_the_authors_word_whatever_the_cookie(self):
        self.assertEqual(self.save(answer()).returncode, 0)
        r = self.save_new_place(answer(query="інший", footer="Україна Поділ, Київ - З вашого пристрою",
                                       location_cookie=uule(49.8012, 24.0574)))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("место «Україна Поділ, Київ» новое для этой точки: принято по слову автора (--new-place)", r.stdout)
        self.assertEqual(len(self.snapshots()), 2)
        # Once written, the new place is the point's own: the next load needs no flag.
        self.assertEqual(self.save(answer(query="третій", footer="Україна Поділ, Київ - З вашого пристрою")).returncode, 0)

    def test_new_place_on_a_known_place_says_nothing_extra(self):
        self.assertEqual(self.save(answer()).returncode, 0)
        r = self.save_new_place(answer(query="інший"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("--new-place", r.stdout)

    def test_new_place_does_not_admit_another_geographys_place(self):
        self.assertEqual(self.save(lviv()).returncode, 0)
        r = self.save_new_place(answer(footer=FOOTER_LVIV))
        self.assertEqual(r.returncode, 4, r.stderr)
        self.assertIn("место другой географии", r.stderr)


class PlaceHistoryPerLanguageTest(TwoGeos):
    """Google names one point in the language of the results page, so its history is kept per lang (ADR-058)."""

    def test_first_snapshot_in_another_language_is_decided_by_the_cookie(self):
        # delta.example 2026-11-22: kyiv was «Україна Хрещатий яр, Київ» on uk and «Украина Хрещатий яр, Киев» on ru.
        self.assertEqual(self.save(answer()).returncode, 0)
        r = self.save(answer(query="послуга б", lang="ru", footer=FOOTER_RU))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("--new-place", r.stdout)
        self.assertEqual(len(self.snapshots()), 2)

    def test_first_snapshot_in_another_language_with_a_cookie_far_from_it_stops(self):
        self.assertEqual(self.save(answer()).returncode, 0)
        r = self.save(answer(query="послуга б", lang="ru", footer=FOOTER_RU, location_cookie=uule(49.8012, 24.0574)))
        self.assertEqual(r.returncode, 4, r.stderr)
        self.assertIn("Google держит точку 49.8012, 24.0574, а нужна 50.4501, 30.5234", r.stderr)

    def test_a_language_with_history_still_accepts_only_its_place(self):
        self.assertEqual(self.save(answer()).returncode, 0)
        self.assertEqual(self.save(answer(query="послуга б", lang="ru", footer=FOOTER_RU)).returncode, 0)
        r = self.save(answer(query="другой", lang="ru", footer=FOOTER_LVIV_RU))
        self.assertEqual(r.returncode, 4, r.stderr)
        self.assertIn("её место — «Украина Хрещатий яр, Киев»", r.stderr)

    def test_another_geographys_place_stops_a_first_snapshot_in_a_new_language(self):
        self.assertEqual(self.save(lviv(FOOTER_LVIV_RU, query="львов", lang="ru")).returncode, 0)
        self.assertEqual(self.save(answer()).returncode, 0)
        r = self.save(answer(query="послуга б", lang="ru", footer=FOOTER_LVIV_RU))
        self.assertEqual(r.returncode, 4, r.stderr)
        self.assertIn("место другой географии", r.stderr)


class ForeignPlaceTest(TwoGeos):
    def assertForeign(self, data, stdin_today=TODAY):
        before = self.snapshots()
        r = self.run_core("save", "-", stdin=json.dumps(data, ensure_ascii=False), today=stdin_today)
        self.assertEqual(r.returncode, 4, r.stderr)
        lines = r.stderr.splitlines()
        self.assertEqual(len(lines), 2, r.stderr)
        self.assertTrue(lines[0].startswith("остановка: «"), lines[0])
        self.assertIn("место другой географии", lines[0])
        self.assertTrue(lines[1].startswith("нужно от автора: "), lines[1])
        self.assertEqual(self.snapshots(), before)
        return r

    def test_place_of_another_geography_stops(self):
        self.assertEqual(self.save(answer()).returncode, 0)
        r = self.assertForeign(lviv(FOOTER_UK))
        self.assertIn(serp_file.rel_name(DAY, "kyiv", "uk", "татуювання"), r.stderr)

    def test_notice_before_the_place_does_not_hide_it(self):
        notice = "Результаты не персонализированы "
        self.assertEqual(self.save(answer()).returncode, 0)
        self.assertForeign(lviv(notice + FOOTER_UK))
        self.assertEqual(self.save(answer(query="з поміткою", footer=notice + FOOTER_UK)).returncode, 0)
        (self.root / serp_file.rel_name(DAY, "kyiv", "uk", "татуювання")).unlink()
        self.assertForeign(lviv(FOOTER_UK))

    def test_snapshot_of_an_earlier_date_counts(self):
        r = self.run_core("save", "-", stdin=json.dumps(answer(), ensure_ascii=False), today="2026-10-10")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertForeign(lviv(FOOTER_UK))

    def test_each_geography_with_its_own_place_passes(self):
        self.assertEqual(self.save(lviv()).returncode, 0)
        self.assertEqual(self.save(answer()).returncode, 0)
        self.assertEqual(len(self.snapshots()), 2)

    def test_repeat_in_the_same_geography_passes(self):
        self.assertEqual(self.save(answer()).returncode, 0)
        self.assertEqual(self.save(answer()).returncode, 0)
        self.assertEqual(self.save(answer(query="інший")).returncode, 0)

    def test_two_names_of_one_point_are_not_foreign(self):
        self.write("docs/seo/domain.md", TWO_GEOS.replace(
            KYIV_ROW, KYIV_ROW + "\n| kyiv_old | Kyiv, Ukraine | 50.4501 | 30.5234 | manual 2026-10-01 |"))
        self.assertEqual(self.save(answer(geo="kyiv_old")).returncode, 0)
        self.assertEqual(self.save(answer()).returncode, 0)


class SaveTest(Base):
    def test_writes_a_clean_snapshot(self):
        r = self.save(answer())
        self.assertEqual(r.returncode, 0, r.stderr)
        rel = serp_file.rel_name(DAY, "kyiv", "uk", "татуювання")
        self.assertEqual(r.stdout, f"снимок: {rel}\nместо: Україна Хрещатий яр, Київ — З вашого пристрою\n"
                                   "результатов: 3, подсказок: 1, вопросов: 1\n")
        snap = serp_file.read(self.root / rel)
        self.assertEqual(snap.findings, [])
        self.assertEqual(snap.data["suggestions"], ["татуювання ціна"])
        self.assertEqual(snap.data["location_label"], "З вашого пристрою")
        self.assertTrue(snap.data["fetched_at"].startswith(TODAY))

    def test_the_query_itself_is_not_a_question(self):
        self.assertEqual(self.save(answer(paa=["Татуювання", "Чи боляче?"])).returncode, 0)
        snap = serp_file.read(self.root / serp_file.rel_name(DAY, "kyiv", "uk", "татуювання"))
        self.assertEqual(snap.data["paa"], ["Чи боляче?"])

    def test_depth_capped_and_untitled_results_dropped(self):
        data = answer(results=12)
        data["organic"][0]["title"] = "  "
        self.assertEqual(self.save(data).returncode, 0)
        snap = serp_file.read(self.root / serp_file.rel_name(DAY, "kyiv", "uk", "татуювання"))
        self.assertEqual(snap.data["depth"], 10)
        self.assertEqual([o["position"] for o in snap.data["organic"]], list(range(1, 11)))
        self.assertEqual(snap.data["organic"][0]["title"], "Заголовок 1")

    def test_not_an_answer_is_refused(self):
        for bad in ("not json", "[]", json.dumps({"status": "ok"}), json.dumps(answer(status="weird"))):
            r = self.save(bad)
            self.assertEqual(r.returncode, 2, bad)
        self.assertEqual(self.snapshots(), [])


class StopTest(Base):
    def assertStop(self, data, code, *texts):
        r = self.save(data)
        self.assertEqual(r.returncode, code, r.stderr)
        lines = r.stderr.splitlines()
        self.assertEqual(len(lines), 2, r.stderr)
        self.assertTrue(lines[0].startswith("остановка: «"), lines[0])
        self.assertTrue(lines[1].startswith("нужно от автора: "), lines[1])
        for t in texts:
            self.assertIn(t, r.stderr)
        self.assertEqual(self.snapshots(), [])
        return r

    def test_captcha_asks_only_to_wait(self):
        r = self.assertStop(answer(status="captcha", organic=[]), 3, "CAPTCHA", "подождать и повторить позже")
        self.assertNotIn("реш", r.stderr.lower())

    def test_place_not_from_the_device(self):
        footer = "Україна Галицький район, Львів - За вашою ІР-адресою - Оновити місцезнаходження"
        self.assertStop(answer(footer=footer), 4, "город не применился", "За вашою ІР-адресою")

    def test_language_without_a_known_label(self):
        self.write("docs/seo/domain.md", DOMAIN.replace("| ru | manual 2026-10-01 |", "| ru | manual 2026-10-01 |\n| pl | manual 2026-10-01 |"))
        self.assertStop(answer(lang="pl"), 4, "метка места для языка pl неизвестна", "DEVICE_LABELS")

    def test_results_not_recognized(self):
        self.assertStop(answer(results=0), 5, "разметка выдачи не распознана", "serp_collect.js")
        self.assertStop(answer(status="error", message="Timeout 30000ms"), 5, "Timeout 30000ms")

    def test_answer_for_other_coordinates_is_refused(self):
        r = self.save(answer(lat=46.48))
        self.assertEqual(r.returncode, 2)
        self.assertIn("координаты", r.stderr)
        self.assertEqual(self.snapshots(), [])


class LimitTest(Base):
    def fill_ledger(self, n, issued_at="2020-01-01T00:00:00+00:00"):
        rows = "".join(f"{issued_at},kyiv,uk,q{i}\n" for i in range(n))
        self.write(f"docs/_local/seo/loads/{TODAY}.csv", "issued_at,geo,lang,query\n" + rows)

    def test_daily_limit_refuses_without_logging(self):
        self.fill_ledger(40)
        r = self.collect()
        self.assertEqual(r.returncode, 3)
        self.assertIn("лимит загрузок на сегодня исчерпан: 40 из 40", r.stderr)
        self.assertEqual(r.stdout, "")
        self.assertEqual(len(self.ledger()), 40)

    def test_reuse_still_answers_at_the_limit(self):
        self.assertEqual(self.save(answer()).returncode, 0)
        self.fill_ledger(40)
        self.assertEqual(self.collect().returncode, 1)

    def test_load_logged_even_if_never_saved(self):
        self.fill_ledger(39)
        self.assertEqual(self.collect().returncode, 0)
        self.assertEqual(self.collect("інший", "uk").returncode, 3)

    def test_pause_since_the_previous_load(self):
        recent = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
        self.fill_ledger(1, issued_at=recent)
        t = time.monotonic()
        self.assertEqual(self.collect(pause="2").returncode, 0)
        self.assertGreaterEqual(time.monotonic() - t, 1.0)
        t = time.monotonic()
        self.fill_ledger(1)
        self.assertEqual(self.collect(pause="2").returncode, 0)
        self.assertLess(time.monotonic() - t, 1.0)


class OverlapTest(Base):
    def snap(self, query, urls):
        organic = [{"position": i + 1, "title": f"{query} {i}", "display_url": u, "snippet": ""} for i, u in enumerate(urls)]
        self.assertEqual(self.save(answer(query=query, organic=organic)).returncode, 0)

    def test_pairs_and_verdicts(self):
        common = ["https://www.a.ua › x", "https://b.ua › y...", "https://c.ua"]
        self.snap("татуювання ціна", common + ["https://d.ua", "https://e.ua"])
        self.snap("ціна татуювання", ["https://a.ua › x", "https://b.ua › y…", "https://c.ua", "https://f.ua"])
        self.snap("татуювання київ", ["https://c.ua", "https://g.ua", "https://h.ua"])
        r = self.run_core("overlap", "--geo", "kyiv", "--lang", "uk", "татуювання ціна", "ціна татуювання", "татуювання київ")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, "«татуювання ціна» × «ціна татуювання»: общих 3 из 4 — один кластер\n"
                                   "«татуювання ціна» × «татуювання київ»: общих 1 из 3 — два кластера\n"
                                   "«ціна татуювання» × «татуювання київ»: общих 1 из 3 — два кластера\n")

    def test_missing_snapshot(self):
        self.snap("татуювання ціна", ["https://a.ua"])
        r = self.run_core("overlap", "--geo", "kyiv", "--lang", "uk", "татуювання ціна", "інший")
        self.assertEqual(r.returncode, 2)
        self.assertIn("нет сегодняшнего снимка: «інший» kyiv uk", r.stderr)
        self.assertEqual(self.run_core("overlap", "--geo", "kyiv", "--lang", "uk", "один").returncode, 2)


class DiffTest(Base):
    WRITTEN = (HEADER + "татуювання,uk,kyiv,service-a,informational,100,keyword planner,2026-09-01,\n"
               + "татуювання ціна,uk,kyiv,service-a-price,commercial,unknown,,,\n"
               + "старий запит,uk,kyiv,service-a-old,informational,unknown,,,\n")

    def test_rows_clusters_and_dates(self):
        self.write("docs/seo/core.csv", self.WRITTEN)
        self.write("docs/seo/map.md", "# Map\n\n## Pages\n| page | kind | parent | cluster | lang | url | status |\n"
                   "|---|---|---|---|---|---|---|\n| old-page | entity | hub | service-a-old | uk | /wiki/old/ | planned |\n")
        draft = (HEADER + "татуювання,uk,kyiv,service-a-info,informational,100,keyword planner,2026-10-11,\n"
                 + "татуювання ціна,uk,kyiv,service-a-price,commercial,unknown,,,\n"
                 + "записатися на татуювання,uk,kyiv,service-a-booking,transactional,unknown,,,\n")
        r = self.run_core("diff", "-", stdin=draft)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, "Разница с docs/seo/core.csv:\n"
                         "  + строка: «записатися на татуювання» uk kyiv → service-a-booking\n"
                         "  - строка: «старий запит» uk kyiv (service-a-old)\n"
                         "  ~ строка: «татуювання» uk kyiv: cluster service-a → service-a-info\n"
                         "  ! дата частоты изменена при том же числе: «татуювання» uk kyiv 2026-09-01 → 2026-10-11\n"
                         "  + кластер: service-a-booking (uk)\n"
                         "  + кластер: service-a-info (uk)\n"
                         "  ? кластер исчез: service-a (uk)\n"
                         "  ? кластер исчез: service-a-old (uk) — в map.md: old-page\n")

    def test_no_changes_and_no_file(self):
        self.assertEqual(self.run_core("diff", "-", stdin=self.WRITTEN).returncode, 2)
        self.write("docs/seo/core.csv", self.WRITTEN)
        r = self.run_core("diff", "-", stdin=self.WRITTEN)
        self.assertEqual(r.stdout, "Разница с docs/seo/core.csv:\n  изменений нет\n")


class CheckTest(Base):
    def test_clean_draft(self):
        draft = HEADER + "татуювання ціна,uk,kyiv,service-a-price,commercial,unknown,,,\nщо таке татуювання,uk,kyiv,service-a-info,,unknown,,,\n"
        r = self.run_core("check", "-", stdin=draft)
        self.assertEqual((r.returncode, r.stdout), (0, "строк: 2, кластеров: 2\n"))

    def test_findings_against_the_domain(self):
        draft = (HEADER + "a,uk,lviv,c1,,unknown,,,\n" + "b,en,kyiv,c1,,unknown,,,\n"
                 + "c,uk,kyiv,c2,,unknown,,,\n" + "c,uk,kyiv,c3,,unknown,,,\n" + "d,uk,kyiv,c4,,5,,,\n")
        r = self.run_core("check", "-", stdin=draft)
        self.assertEqual(r.returncode, 1)
        for line in ("черновик:2 geo — нет в Geography", "черновик:3 lang — нет в Languages",
                     "черновик:5 query — повтор", "черновик:6 volume_source — нет источника у числа"):
            self.assertIn(line + "\n", r.stdout)

    def test_written_file_and_missing_inputs(self):
        self.assertEqual(self.run_core("check").returncode, 2)
        self.write("docs/seo/core.csv", HEADER + "a,uk,kyiv,c1,,unknown,,,\n")
        r = self.run_core("check")
        self.assertEqual((r.returncode, r.stdout), (0, "строк: 1, кластеров: 1\n"))
        (self.root / "docs/seo/domain.md").unlink()
        self.assertEqual(self.run_core("check").returncode, 2)


if __name__ == "__main__":
    unittest.main()
