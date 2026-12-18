"""Tests for gsc_file.py — run: python3 -m unittest discover -s ~/.claude/skills/seo/tests -v"""
import datetime
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import gsc_file  # noqa: E402

DAY = datetime.date(2026, 10, 11)
HEADER = ",".join(gsc_file.COLUMNS) + "\n"
ROW = "gsc,2026-10-11T10:00:00+03:00,,,татуювання ціна,https://example.com/,3,120,4.5,2026-07-11,2026-10-08\n"


def row(**change):
    values = dict(zip(gsc_file.COLUMNS, ROW.rstrip("\n").split(",")))
    values.update(change)
    return {k: str(v) for k, v in values.items()}


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def put(self, text, name="2026-10-11-example-com.csv"):
        p = self.root / gsc_file.SNAPSHOT_DIR / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return gsc_file.read(p)


class SiteSlugTest(unittest.TestCase):
    def test_domain_and_prefix_properties(self):
        for site in ("sc-domain:example.com", "https://www.example.com/", "http://example.com/ru/"):
            self.assertEqual(gsc_file.site_slug(site), "example-com", site)
        self.assertEqual(gsc_file.rel_name(DAY, "sc-domain:example.com"), "docs/_local/seo/gsc/2026-10-11-example-com.csv")


class ReadTest(Base):
    def test_clean_snapshot(self):
        snap = self.put(HEADER + ROW)
        self.assertEqual(snap.findings, [])
        self.assertEqual([r["query"] for r in snap.rows], ["татуювання ціна"])

    def test_name_and_columns(self):
        self.assertIn((0, None, "имя не по шаблону YYYY-MM-DD-<site>.csv"), self.put(HEADER + ROW, "gsc.csv").findings)
        self.assertIn((0, "page", "нет колонки"), self.put("source,fetched_at,geo,lang,query\n").findings)

    def test_value_rules(self):
        cases = [
            (dict(source="serp-browser"), "source", "не gsc"),
            (dict(fetched_at="2026-10-11"), "fetched_at", "нет даты и времени с поясом"),
            (dict(geo="kyiv"), "geo", "не пусто"),
            (dict(lang="uk"), "lang", "не пусто"),
            (dict(query=""), "query", "пусто"),
            (dict(clicks="-1"), "clicks", "не неотрицательное целое"),
            (dict(impressions="1.5"), "impressions", "не неотрицательное целое"),
            (dict(position="0.9"), "position", "не число ≥ 1"),
            (dict(start_date="2026-10-09"), "start_date", "позже end_date"),
            (dict(end_date="2026-13-01"), "end_date", "не дата"),
        ]
        for change, field, reason in cases:
            r = row(**change)
            text = HEADER + ",".join(r[c] for c in gsc_file.COLUMNS) + "\n"
            self.assertIn((2, field, reason), self.put(text).findings, change)


class WriteTest(Base):
    def test_write_reads_back_clean(self):
        rel = gsc_file.write(self.root, DAY, "sc-domain:example.com", [row()])
        self.assertEqual(rel, "docs/_local/seo/gsc/2026-10-11-example-com.csv")
        snap = gsc_file.read(self.root / rel)
        self.assertEqual((snap.findings, len(snap.rows)), ([], 1))


if __name__ == "__main__":
    unittest.main()
