"""Tests for domain_file.py — run: python3 -m unittest discover -s ~/.claude/skills/seo/tests -v"""
import datetime
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import domain_file as df  # noqa: E402

TODAY = datetime.date(2026, 10, 7)

CLEAN = """# Domain

## Geography
| geo | location | lat | lng | source |
|---|---|---|---|---|
| kyiv | Kyiv, Ukraine | 50.4501 | 30.5234 | manual 2026-10-07 |

## Languages
| lang | source |
|---|---|
| uk | ADR-022 |
| ru | ADR-22 |

## Offer seeds
| seed | lang | service | source |
|---|---|---|---|
| татуювання | uk | tattoo | `src/data/prices.json` |
| татуировка | ru | tattoo | src/data/prices.json#tattoo |

## Project constraints
| constraint | source |
|---|---|
| без разметки FAQPage | ADR-20 |
| тексты по голосу проекта | docs/specs/ |
"""


def section(name, header, *rows):
    lines = [f"## {name}", header, "|" + "---|" * (header.count("|") - 1)]
    return "\n".join(lines + list(rows)) + "\n"


GEO = "| geo | location | lat | lng | source |"
KYIV = "| kyiv | Kyiv | 50.4501 | 30.5234 | manual 2026-10-01 |"
LANG = "| lang | source |"
SEEDS = "| seed | lang | service | source |"
CONS = "| constraint | source |"


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        for rel in ("src/data/prices.json", "docs/adr/adr-022-languages.md", "docs/adr/adr-0020-no-faq.md", "docs/specs/voice.md"):
            p = self.root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("x", encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def findings(self, text):
        d = df.parse(text)
        df.check(d, self.root, TODAY)
        return d, sorted(d.findings, key=lambda f: (f[0], f[1] or "", f[2]))

    def assertFinding(self, text, line, field, reason):
        _, found = self.findings(text)
        self.assertIn((line, field, reason), found)

    def doc(self, geo=(), lang=("| uk | ADR-022 |",), seeds=(), cons=()):
        return ("# Domain\n\n" + section("Geography", GEO, *(geo or (KYIV,)))
                + section("Languages", LANG, *lang) + section("Offer seeds", SEEDS, *seeds)
                + section("Project constraints", CONS, *cons))


class ParseTest(Base):
    def test_clean_file_has_no_findings_and_all_rows_valid(self):
        d, found = self.findings(CLEAN)
        self.assertEqual(found, [])
        self.assertEqual(len(d.valid_rows("Geography")), 1)
        self.assertEqual(len(d.valid_rows("Languages")), 2)
        self.assertEqual(len(d.valid_rows("Offer seeds")), 2)
        self.assertEqual(len(d.valid_rows("Project constraints")), 2)

    def test_cells_are_unquoted_and_unescaped_with_file_line_numbers(self):
        d = df.parse(CLEAN.replace("| без разметки FAQPage |", "| без `FAQPage` \\| и HowTo |"))
        rows = d.sections["Project constraints"].rows
        self.assertEqual(rows[0].cells["constraint"], "без `FAQPage` | и HowTo")
        self.assertEqual(d.sections["Offer seeds"].rows[0].cells["source"], "src/data/prices.json")
        self.assertEqual(d.sections["Geography"].rows[0].line, 6)
        self.assertEqual(d.sections["Geography"].header_line, 4)

    def test_column_names_are_case_insensitive_and_extra_ones_allowed(self):
        text = self.doc().replace(GEO + "\n|---|---|---|---|---|", "| Geo | Location | LAT | Lng | Source | Note |\n|---|---|---|---|---|---|").replace(
            KYIV, KYIV + " x |")
        d, found = self.findings(text)
        self.assertEqual(found, [])
        self.assertEqual(len(d.valid_rows("Geography")), 1)


class StructureTest(Base):
    def test_missing_section(self):
        text = self.doc().split("## Languages")[0] + section("Offer seeds", SEEDS) + section("Project constraints", CONS)
        self.assertFinding(text, 0, "## Languages", "нет раздела")

    def test_section_without_table(self):
        text = self.doc().replace(section("Project constraints", CONS), "## Project constraints\n\nпусто\n")
        d, found = self.findings(text)
        line = text.splitlines().index("## Project constraints") + 1
        self.assertIn((line, "## Project constraints", "нет таблицы"), found)

    def test_missing_column(self):
        text = self.doc().replace(GEO + "\n|---|---|---|---|---|", "| geo | location | source |\n|---|---|---|").replace(
            KYIV, "| kyiv | Kyiv | manual 2026-10-01 |")
        d, found = self.findings(text)
        self.assertIn((4, "lat", "нет колонки"), found)
        self.assertIn((4, "lng", "нет колонки"), found)
        self.assertEqual(d.valid_rows("Geography"), [])
        self.assertEqual(df.geographies(d), {})

    def test_duplicate_section_first_one_read(self):
        text = self.doc() + section("Geography", GEO, "| lviv | Lviv | 49.84 | 24.03 | manual 2026-10-01 |")
        d, found = self.findings(text)
        line = len(self.doc().splitlines()) + 1
        self.assertIn((line, "## Geography", "повтор раздела"), found)
        self.assertEqual([r.cells["geo"] for r in d.valid_rows("Geography")], ["kyiv"])

    def test_row_with_wrong_cell_count(self):
        text = self.doc(geo=("| kyiv | Kyiv |",))
        self.assertFinding(text, 6, None, "не та длина строки")


class RowTest(Base):
    def test_empty_required_value(self):
        self.assertFinding(self.doc(geo=("| kyiv |  | 50.45 | 30.52 | manual 2026-10-01 |",)), 6, "location", "пусто")
        self.assertFinding(self.doc(geo=("| kyiv | Kyiv |  | 30.52 | manual 2026-10-01 |",)), 6, "lat", "пусто")
        self.assertFinding(self.doc(seeds=("| татуювання | uk |  | src/data/prices.json |",)), 14, "service", "пусто")
        self.assertFinding(self.doc(cons=("|  | ADR-022 |",)), 17, "constraint", "пусто")

    def test_geo_and_lang_formats(self):
        self.assertFinding(self.doc(geo=("| Kyiv-Center | Kyiv | 50.45 | 30.52 | manual 2026-10-01 |",)), 6, "geo", "не slug географии")
        self.assertFinding(self.doc(lang=("| ukr | ADR-022 |",)), 10, "lang", "не код ISO 639-1")

    def test_duplicates(self):
        self.assertFinding(self.doc(geo=(KYIV, "| kyiv | Kiev | 50.45 | 30.52 | manual 2026-10-01 |")), 7, "geo", "повтор")
        self.assertFinding(self.doc(lang=("| uk | ADR-022 |", "| uk | ADR-022 |")), 11, "lang", "повтор")
        seeds = ("| татуювання | uk | a | src/data/prices.json |", "| татуювання | uk | b | src/data/prices.json |")
        self.assertFinding(self.doc(seeds=seeds), 15, "seed", "повтор")

    def test_seed_language_must_be_tracked(self):
        self.assertFinding(self.doc(seeds=("| tattoo | en | tattoo | src/data/prices.json |",)), 14, "lang", "нет в Languages")


class SourceTest(Base):
    def source(self, value):
        return self.doc(cons=(f"| правило | {value} |",))

    def test_manual_dates(self):
        self.assertFinding(self.source("manual 2026-13-01"), 17, "source", "manual без валидной даты")
        self.assertFinding(self.source("manual"), 17, "source", "manual без валидной даты")
        self.assertFinding(self.source("manual 2026-10-08"), 17, "source", "дата в будущем")
        _, found = self.findings(self.source("manual 2026-10-07"))
        self.assertEqual(found, [])

    def test_adr_numbers_compared_as_numbers(self):
        for ref in ("ADR-22", "ADR-022", "ADR-0022", "ADR-20"):
            _, found = self.findings(self.source(ref))
            self.assertEqual(found, [], ref)
        self.assertFinding(self.source("ADR-31"), 17, "source", "ADR-031 нет в docs/adr/")

    def test_paths(self):
        self.assertFinding(self.source("../x.json"), 17, "source", "вне проекта: ../x.json")
        self.assertFinding(self.source("/etc/hosts"), 17, "source", "вне проекта: /etc/hosts")
        self.assertFinding(self.source("src/missing.json#a"), 17, "source", "нет в проекте: src/missing.json")
        self.assertFinding(self.source(""), 17, "source", "пусто")
        for ok in ("src/", "src/data/prices.json#group", "`docs/specs/voice.md`"):
            _, found = self.findings(self.source(ok))
            self.assertEqual(found, [], ok)

    def test_invalid_row_is_not_counted(self):
        d, _ = self.findings(self.doc(geo=("| kyiv | Kyiv | 50.45 | 30.52 | src/gone.json |",)))
        self.assertEqual(d.valid_rows("Geography"), [])


class CoordinatesTest(Base):
    def geo(self, lat, lng):
        return self.doc(geo=(f"| kyiv | Kyiv | {lat} | {lng} | manual 2026-10-01 |",))

    def test_valid_coordinates_feed_geographies(self):
        for lat, lng in (("50.4501", "30.5234"), ("-90", "180"), ("0", "-180.0"), ("`50.45`", "30")):
            d, found = self.findings(self.geo(lat, lng))
            self.assertEqual(found, [], (lat, lng))
        d, _ = self.findings(self.geo("50.4501", "30.5234"))
        self.assertEqual(df.geographies(d), {"kyiv": (50.4501, 30.5234)})

    def test_latitude(self):
        for bad in ("90.0001", "-91", "50,45", "N50", "1e2", "1000"):
            self.assertFinding(self.geo(bad, "30.52"), 6, "lat", "не широта")

    def test_longitude(self):
        for bad in ("180.5", "-181", "30,52", "abc"):
            self.assertFinding(self.geo("50.45", bad), 6, "lng", "не долгота")

    def test_row_with_bad_coordinates_is_not_a_geography(self):
        d, _ = self.findings(self.geo("95", "30.52"))
        self.assertEqual(df.geographies(d), {})


if __name__ == "__main__":
    unittest.main()
