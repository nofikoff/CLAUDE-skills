"""Tests for pages_file.py — run: python3 -m unittest discover -s ~/.claude/skills/seo/tests -v"""
import datetime
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import pages_file  # noqa: E402

DAY = datetime.date(2026, 11, 30)
NAME = "2026-11-30-pages.csv"
HEADER = ",".join(pages_file.COLUMNS) + "\n"
ROW = ("site-crawl,2026-11-30T10:00:00+02:00,,en,https://www.example.com/en,200,"
       "https://www.example.com/images/og.jpg,200,image/jpeg,1200,630,\n")


def line(**change):
    values = dict(zip(pages_file.COLUMNS, ROW.rstrip("\n").split(",")))
    values.update(change)
    return ",".join(values[c] for c in pages_file.COLUMNS) + "\n"


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def put(self, text, name=NAME):
        p = self.root / pages_file.SNAPSHOT_DIR / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return pages_file.read(p)


class ReadTest(Base):
    def test_valid_file_reads_without_findings(self):
        snap = self.put(HEADER + ROW + line(og_image="", og_image_status="", og_image_type="", og_image_width="",
                                            og_image_height=""))
        self.assertEqual(snap.findings, [])
        self.assertEqual(len(snap.rows), 2)
        self.assertEqual(snap.rows[0]["og_image_width"], "1200")

    def test_foreign_image_and_left_site_redirect_are_valid(self):
        foreign = line(og_image="https://img.youtube.com/vi/x/0.jpg", og_image_status="", og_image_type="",
                       og_image_width="", og_image_height="")
        left = line(og_image_status="302", og_image_type="", og_image_width="", og_image_height="",
                    og_image_location="https://cdn.example.net/og.jpg")
        self.assertEqual(self.put(HEADER + foreign + left).findings, [])

    def test_error_status_is_valid(self):
        self.assertEqual(self.put(HEADER + line(og_image_status="error", og_image_type="", og_image_width="",
                                                og_image_height="")).findings, [])

    def test_name_outside_the_pattern_is_a_whole_file_finding(self):
        snap = self.put(HEADER + ROW, name="2026-11-30-links.csv")
        self.assertEqual(snap.findings, [(0, None, pages_file.NAME_RULE)])

    def test_missing_column(self):
        header = ",".join(c for c in pages_file.COLUMNS if c != "og_image_location") + "\n"
        snap = self.put(header + ROW)
        self.assertIn((0, "og_image_location", "нет колонки"), snap.findings)

    def test_row_value_findings(self):
        cases = {
            "source": ("gsc", "не site-crawl"),
            "http_status": ("404", "не 200"),
            "url": ("/en", "не абсолютный адрес http(s)"),
            "og_image": ("/images/og.jpg", "не абсолютный адрес http(s)"),
            "og_image_status": ("ok", "не код ответа, error или пусто"),
            "og_image_width": ("1200px", "не целое или пусто"),
            "og_image_height": ("-1", "не целое или пусто"),
            "og_image_location": ("cdn/og.jpg", "не абсолютный адрес http(s)"),
            "fetched_at": ("2026-11-30", "нет даты и времени с поясом"),
        }
        for col, (value, reason) in cases.items():
            with self.subTest(col=col):
                snap = self.put(HEADER + line(**{col: value}))
                self.assertIn((2, col, reason), snap.findings)

    def test_unreadable_bytes(self):
        p = self.root / pages_file.SNAPSHOT_DIR / NAME
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"\xff\xfe\x00")
        self.assertEqual(pages_file.read(p).findings, [(0, None, "нечитаем: не UTF-8")])


class WriteTest(Base):
    def test_write_then_read_round_trip(self):
        row = dict(zip(pages_file.COLUMNS, ROW.rstrip("\n").split(",")))
        rel = pages_file.write(self.root, DAY, [row])
        self.assertEqual(rel, f"{pages_file.SNAPSHOT_DIR}/{NAME}")
        snap = pages_file.read(self.root / rel)
        self.assertEqual((snap.findings, snap.rows), ([], [row]))
        self.assertEqual(list((self.root / pages_file.SNAPSHOT_DIR).iterdir()), [self.root / rel])


if __name__ == "__main__":
    unittest.main()
