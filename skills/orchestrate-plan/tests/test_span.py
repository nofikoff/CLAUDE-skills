import os
import subprocess
import sys
import time
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "span.py"


def run(*args, tz="Europe/Kyiv"):
    env = dict(os.environ, TZ=tz)
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, env=env)


class SpanTest(unittest.TestCase):
    def test_same_local_day_prints_end_time_only(self):
        r = run("2026-10-17T11:05:00Z", "2026-10-17T12:40:30Z")
        self.assertEqual(r.stdout.strip(), "2026-10-17 14:05–15:40 (1h35m)")

    def test_local_midnight_crossing_prints_end_date(self):
        # 20:30Z is 23:30 in Kyiv, so the UTC dates agree while the local ones do not.
        r = run("2026-10-17T20:30:00Z", "2026-10-17T22:15:00Z")
        self.assertEqual(r.stdout.strip(), "2026-10-17 23:30–2026-10-18 01:15 (1h45m)")

    def test_multi_day_hours_are_not_wrapped(self):
        r = run("2026-10-17T08:00:00Z", "2026-10-18T09:30:00Z")
        self.assertEqual(r.stdout.strip(), "2026-10-17 11:00–2026-10-18 12:30 (25h30m)")

    def test_end_defaults_to_now(self):
        start = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 125 * 60))
        r = run(start)
        self.assertEqual(r.returncode, 0)
        self.assertTrue(r.stdout.strip().endswith("(2h05m)"), r.stdout)

    def test_bad_input_is_usage_error(self):
        self.assertEqual(run("yesterday").returncode, 2)
        self.assertEqual(run().returncode, 2)

    def test_naive_timestamp_is_refused(self):
        r = run("2026-10-17T14:05:00", "2026-10-17T15:40:00Z")
        self.assertEqual(r.returncode, 2)
        self.assertEqual(r.stdout, "")

    def test_end_before_start_is_refused(self):
        r = run("2026-10-17T14:05:00Z", "2026-10-17T13:00:00Z")
        self.assertEqual(r.returncode, 2)
        self.assertEqual(r.stdout, "")


if __name__ == "__main__":
    unittest.main()
