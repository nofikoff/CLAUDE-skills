"""Tests for device_split.py on fixture ga4 exports — run: python3 -m unittest discover -s ~/.claude/skills/landing/tests -v"""
import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
HEADER = "source,fetched_at,access,period_start,period_end,lang,page_path,device_category,sessions,key_events"
START, END = "2026-09-15", "2026-10-12"


def device_split():
    """The script as a module; imported lazily so a missing script fails the tests that need it."""
    sys.path.insert(0, str(SCRIPTS))
    import device_split as module
    return module


def row(device, sessions, lang="uk", access="browser", start=START, end=END):
    return f"ga4,2026-10-13T10:00:00+03:00,{access},{start},{end},{lang},/,{device},{sessions},0"


class DeviceSplitTest(unittest.TestCase):
    def setUp(self):
        self.module = device_split()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.csv = Path(self._tmp.name) / "2026-10-13-home.csv"

    def run_split(self, lines, *args, header=HEADER):
        """(exit code, parsed stdout or None, stderr) for a file of `header` plus `lines`; neither gives an empty file."""
        self.csv.write_text("".join(l + "\n" for l in ([header] if header is not None else []) + list(lines)),
                            encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = self.module.main([str(self.csv), *args])
            except SystemExit as e:
                code = e.code
        text = out.getvalue()
        if code == 0:
            self.assertEqual(text.count("\n"), 1, "one JSON object on one line")
        return code, json.loads(text) if text else None, err.getvalue()

    def shifts(self, result):
        return result["shift_390"], result["shift_1440"]

    def test_a_mobile_majority_raises_390_and_a_desktop_minority_lowers_1440(self):
        code, result, err = self.run_split([row("mobile", 300), row("desktop", 100)])
        self.assertEqual(code, 0, err)
        self.assertEqual(result, {"period_start": START, "period_end": END, "access": "browser", "sessions": 400,
                                  "share": {"mobile": 0.75, "desktop": 0.25, "tablet": 0.0},
                                  "shift_390": 1, "shift_1440": -1, "reason": ""})

    def test_below_the_threshold_nothing_shifts_and_the_reason_names_the_count(self):
        _, result, _ = self.run_split([row("mobile", 45), row("desktop", 15)])
        self.assertEqual(self.shifts(result), (0, 0))
        self.assertEqual(result["reason"], "ниже 100 сессий (60)")

    def test_an_even_split_shifts_neither_width(self):
        _, result, _ = self.run_split([row("mobile", 200), row("desktop", 200)])
        self.assertEqual(self.shifts(result), (0, 0))
        self.assertEqual(result["reason"], "")

    def test_tablet_sessions_dilute_both_shares(self):
        _, result, _ = self.run_split([row("tablet", 40), row("mobile", 45), row("desktop", 15)])
        self.assertEqual(self.shifts(result), (0, -1))
        self.assertEqual(result["share"], {"mobile": 0.45, "desktop": 0.15, "tablet": 0.4})

    def test_another_category_counts_in_the_denominator_only(self):
        _, result, _ = self.run_split([row("mobile", 60), row("desktop", 40), row("smart tv", 30)])
        self.assertEqual(result["sessions"], 130)
        self.assertEqual(result["shift_390"], 0)
        self.assertEqual(set(result["share"]), {"mobile", "desktop", "tablet"})

    def test_lang_counts_only_its_version_and_without_it_all_versions_add_up(self):
        lines = [row("mobile", 300), row("desktop", 100), row("mobile", 40, lang="ru"), row("desktop", 160, lang="ru")]
        code, ru, err = self.run_split(lines, "--lang", "ru")
        self.assertEqual(code, 0, err)
        self.assertEqual((ru["sessions"], self.shifts(ru)), (200, (0, 0)))
        _, both, _ = self.run_split(lines)
        self.assertEqual((both["sessions"], self.shifts(both)), (600, (1, -1)))

    def test_no_rows_of_the_page_is_no_data_not_an_error(self):
        for name, lines, args in (("header only", [], ()), ("other version", [row("mobile", 300)], ("--lang", "en"))):
            with self.subTest(case=name):
                code, result, err = self.run_split(lines, *args)
                self.assertEqual(code, 0, err)
                self.assertEqual(self.shifts(result), (0, 0))
                self.assertEqual((result["sessions"], result["reason"]), (0, "нет данных по странице"))

    def test_the_decision_uses_unrounded_shares(self):
        _, below, _ = self.run_split([row("mobile", 12499), row("desktop", 12501)])
        self.assertEqual(below["share"]["mobile"], 0.5)
        self.assertEqual(self.shifts(below), (0, 0))
        _, above, _ = self.run_split([row("mobile", 12501), row("desktop", 12499)])
        self.assertEqual(above["share"]["desktop"], 0.5)
        self.assertEqual(self.shifts(above), (1, -1))

    def test_a_file_that_does_not_parse_stops_with_code_3(self):
        cases = {
            "empty file": ([], None),
            "missing column": ([row("mobile", 300).rsplit(",", 1)[0]], HEADER.rsplit(",", 1)[0]),
            "27-day period": ([row("mobile", 300, start="2026-09-16")], HEADER),
            "two access paths": ([row("mobile", 300), row("desktop", 100, access="analytics-mcp")], HEADER),
            "two periods": ([row("mobile", 300), row("desktop", 100, start="2026-09-14", end="2026-10-11")], HEADER),
            "fractional sessions": ([row("mobile", "12.5")], HEADER),
            "negative sessions": ([row("mobile", -1)], HEADER),
            "empty sessions": ([row("mobile", "")], HEADER),
            "unreadable date": ([row("mobile", 300, start="15.09.2026")], HEADER),
        }
        for name, (lines, header) in cases.items():
            with self.subTest(case=name):
                code, result, err = self.run_split(lines, header=header)
                self.assertEqual(code, 3)
                self.assertIsNone(result)
                self.assertTrue(err.startswith("остановка:"), err)

    def test_bad_arguments_stop_with_code_2(self):
        code, _, _ = self.run_split([row("mobile", 300)], "--lang", "rus")
        self.assertEqual(code, 2)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            with self.assertRaises(SystemExit) as stop:
                self.module.main([str(self.csv.with_name("absent.csv"))])
        self.assertEqual(stop.exception.code, 2)

    def test_the_cli_runs_on_this_interpreter(self):
        self.csv.write_text("\n".join([HEADER, row("mobile", 300), row("desktop", 100)]) + "\n", encoding="utf-8")
        r = subprocess.run([sys.executable, str(SCRIPTS / "device_split.py"), str(self.csv)], capture_output=True, text=True,
                           timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["shift_390"], 1)


if __name__ == "__main__":
    unittest.main()
