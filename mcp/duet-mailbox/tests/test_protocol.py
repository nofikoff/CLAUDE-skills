"""What hook.py and the mailbox agree on: the text cut and the process start time (FR-010, FR-032, FR-004)."""
import importlib.util
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from duet_mailbox import protocol  # noqa: E402


def load_hook():
    spec = importlib.util.spec_from_file_location("duet_hook_under_test", ROOT / "hook.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ClipTextTest(unittest.TestCase):
    def test_text_within_the_limit_is_returned_as_it_is(self):
        self.assertEqual(protocol.clip_text("a " * 100, 200), "a " * 100)

    def test_the_word_the_limit_falls_inside_goes_whole(self):
        text = "alpha beta " + "g" * 300 + " tail"
        clipped = protocol.clip_text(text, 120)
        body = clipped[:clipped.index("\n[усечено")]
        self.assertEqual(body, "alpha beta")
        self.assertLessEqual(len(clipped.encode("utf-8")), 120)

    def test_a_word_that_ends_exactly_at_the_limit_is_kept(self):
        marker = "\n[усечено: исходно 1 КБ]"
        room = 80 - len(marker.encode("utf-8"))
        text = "w" * room + " rest of the text " * 20
        clipped = protocol.clip_text(text, 80)
        self.assertEqual(clipped, "w" * room + marker)

    def test_a_cut_inside_a_multibyte_character_drops_that_word_too(self):
        marker = "\n[усечено: исходно 1 КБ]"
        limit = 80
        room = limit - len(marker.encode("utf-8"))
        self.assertEqual((room - len("head ")) % 2, 1)  # the limit falls inside a two-byte character
        text = "head " + "ж" * 200 + " tail" * 40
        self.assertEqual(protocol.clip_text(text, limit), "head" + marker)

    def test_text_without_whitespace_in_the_head_keeps_none_of_it(self):
        clipped = protocol.clip_text("k" * 400, 200)
        self.assertTrue(clipped.startswith("\n[усечено"), clipped)

    def test_the_result_always_fits_the_limit(self):
        for text in ("слово " * 500, "a b\n" * 300, "ж" * 700, "x" * 700):
            with self.subTest(text=text[:6]):
                self.assertLessEqual(len(protocol.clip_text(text, 300).encode("utf-8")), 300)
                self.assertNotIn("\ufffd", protocol.clip_text(text, 300))

    def test_clipped_tells_a_cut_text_by_its_marker_at_the_end(self):
        self.assertTrue(protocol.clipped(protocol.clip_text("слово " * 7000)))  # 77 KB
        self.assertFalse(protocol.clipped(protocol.clip_text("слово " * 50)))
        self.assertFalse(protocol.clipped("цитата\n[усечено: исходно 3 КБ]\nи дальше текст автора"))


class ProcessStartTest(unittest.TestCase):
    """`lstart` has no zone: the key of a session must not move when the system zone does."""

    def ps_under_utc(self, pid):
        proc = subprocess.run([protocol.PS, "-o", "lstart=", "-p", str(pid)], stdout=subprocess.PIPE,
                              env={"LC_ALL": "C", "TZ": "UTC"}, timeout=10, check=True)
        return " ".join(proc.stdout.decode("ascii").split())

    def test_the_start_time_is_the_one_ps_prints_in_utc(self):
        self.assertEqual(protocol.proc_start(os.getpid()), self.ps_under_utc(os.getpid()))

    def test_the_zone_of_the_calling_process_does_not_change_it(self):
        starts = set()
        for zone in ("UTC", "Asia/Tokyo", "America/Los_Angeles"):
            with mock.patch.dict(os.environ, {"TZ": zone}):
                starts.add(protocol.proc_start(os.getpid()))
        self.assertEqual(len(starts), 1, starts)

    def test_both_ps_calls_run_in_the_fixed_zone(self):
        seen = []

        def fake_run(args, **kwargs):
            seen.append(kwargs["env"])
            return subprocess.CompletedProcess(args, 0, stdout=b"1 claude\n" if "ppid=,comm=" in args else
                                               b"Sun Dec 20 10:00:00 2026\n", stderr=b"")

        hook = load_hook()
        with mock.patch("subprocess.run", fake_run):
            protocol.proc_start(1234)
            hook.claude_ancestor(protocol)
        self.assertEqual(len(seen), 2)
        for env in seen:
            self.assertEqual((env.get("TZ"), env.get("LC_ALL")), ("UTC", "C"))


if __name__ == "__main__":
    unittest.main()
