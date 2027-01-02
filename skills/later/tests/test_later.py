"""Run: /usr/bin/python3 -m unittest discover -s ~/.claude/skills/later/tests

Claude and the sender are scripts of the test; time is an argument. launchd is not touched.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime
from io import StringIO
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
os.environ["TZ"] = "Europe/Kiev"
time.tzset()

import later  # noqa: E402
import later_run  # noqa: E402
from later_store import DAY, HOUR, Store  # noqa: E402
from later_task import Task, TaskError  # noqa: E402


def at(text):
    return datetime.strptime(text, "%Y-%m-%d %H:%M").timestamp()


def reply(verdict="ok", **extra):
    body = {"is_error": False, "terminal_reason": "completed", "total_cost_usd": 0.03, "session_id": "s1", "result": "text",
            "structured_output": {"verdict": verdict, "summary": "итог " + verdict, "report": "тело отчёта"}}
    body.update(extra)
    return body


API_DOWN = reply(is_error=True, terminal_reason="api_error", structured_output=None, result="limit reached", total_cost_usd=0)


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = os.path.realpath(temp.name)
        self.home, self.project = os.path.join(self.root, "home"), os.path.join(self.root, "project")
        os.mkdir(self.project)
        self.store = Store(self.home)
        self.addCleanup(self.store.db.close)
        self.chat, self.answer = os.path.join(self.root, "chat"), os.path.join(self.root, "answer.json")
        self.down = os.path.join(self.root, "sender-down")
        claude = self.script("claude", 'echo "$@" > "%s/argv"; env > "%s/env"; pwd > "%s/cwd"; cat > /dev/null; cat "%s"; exit $(cat "%s/code" 2>/dev/null || echo 0)'
                             % (self.root, self.root, self.root, self.answer, self.root))
        sender = self.script("sender", '[ -e "%s" ] && exit 1; cat >> "%s"; printf "\\n=====\\n" >> "%s"' % (self.down, self.chat, self.chat))
        with open(os.path.join(self.home, "config.json"), "w") as fh:
            json.dump({"claude": claude, "notify": [sender]}, fh)
        self.says(reply())

    def script(self, name, body):
        path = os.path.join(self.root, name)
        with open(path, "w") as fh:
            fh.write("#!/bin/bash\n%s\n" % body)
        os.chmod(path, 0o755)
        return path

    def says(self, body):
        with open(self.answer, "w") as fh:
            json.dump(body, fh)

    def text(self, when="once 2027-01-03 18:45", kind="check", collect="echo data", **fields):
        header = {"title": "Проба", "project": self.project, "kind": kind, "when": when, "origin": "тест"}
        header.update({k: v for k, v in fields.items() if k != "rehearse"})
        body = ("## Collect\n%s\n\n## Norm\nвсё хорошо\n" if kind == "check" else "## Command\n%s\n") % collect
        if "rehearse" in fields:
            body += "\n## Rehearse\n%s\n" % fields["rehearse"]
        return "---\n%s\n---\n\n%s" % ("\n".join("%s: %s" % i for i in header.items()), body)

    def file(self, task_id="probe", now=None, paused=False, **fields):
        with open(self.store.path(task_id), "w") as fh:
            fh.write(self.text(**fields))
        self.store.load(task_id)
        self.store.register(task_id, paused, now if now is not None else at("2027-01-02 12:00"))

    def go(self, now, lane="short"):
        """A pass and, when it found work, the worker."""
        now = at(now) if isinstance(now, str) else now
        lanes = later_run.tick(self.home, now, spawn=False)
        return later_run.work(self.home, lane, clock=lambda: now) if lane in lanes else 0

    def messages(self):
        try:
            with open(self.chat) as fh:
                return [m.strip() for m in fh.read().split("=====") if m.strip()]
        except FileNotFoundError:
            return []

    def status(self, task_id="probe"):
        return self.store.state(task_id)["status"]

    def outcomes(self, task_id="probe"):
        return [r["outcome"] for r in reversed(self.store.runs(task_id))]

    def count(self, path):
        try:
            with open(path) as fh:
                return len(fh.readlines())
        except FileNotFoundError:
            return 0


class Format(Base):
    def refused(self, part, text=None, **fields):
        with self.assertRaises(TaskError) as caught:
            Task("probe", text or self.text(**fields)).check_place()
        self.assertIn(part, str(caught.exception))

    def test_what_is_refused_when_filed(self):
        self.refused("время", when="daily 25:00")
        self.refused("once", when="once tomorrow")
        self.refused("неизвестная", colour="red")
        self.refused("нет директории", project=self.root + "/absent")
        self.refused("не для kind", attention_exit="3")
        self.refused("## Norm", text=self.text().replace("## Norm\nвсё хорошо", ""))
        self.refused("from позже", when="daily 10:00", **{"from": "2027-02-01", "until": "2027-01-01"})
        self.refused("не для `once`", until="2027-01-09")

    def test_a_report_folder_tracked_by_git_is_refused(self):
        subprocess.run(["git", "init", "-q", self.project], check=True)
        self.refused("отслеживается git")
        with open(os.path.join(self.project, ".gitignore"), "w") as fh:
            fh.write("docs/_local/\n")
        Task("probe", self.text()).check_place()

    def test_a_foreign_heading_stays_inside_the_section(self):
        task = Task("probe", self.text(collect="cat <<X\n## Not ours\nX"))
        self.assertIn("## Not ours", task.sections["Collect"])


class Dues(Base):
    def due(self, when, now, activated="2027-01-01 00:00", **fields):
        found = Task("probe", self.text(when=when, **fields)).latest_due(at(now), at(activated))
        return found and datetime.fromtimestamp(found).strftime("%Y-%m-%d %H:%M")

    def test_latest_due(self):
        self.assertEqual("2027-01-05 12:12", self.due("daily 09:12,12:12", "2027-01-05 13:00"))
        self.assertEqual("2027-01-04 12:12", self.due("daily 09:12,12:12", "2027-01-05 09:00"))
        self.assertEqual("2027-01-04 10:00", self.due("weekly mon 10:00", "2027-01-10 09:00"))
        self.assertEqual("2027-01-01 12:00", self.due("every 6h", "2027-01-01 13:00"))
        self.assertIsNone(self.due("every 6h", "2027-01-01 05:00"))
        self.assertIsNone(self.due("daily 09:00", "2027-01-01 10:00", activated="2027-01-01 09:30"))

    def test_window(self):
        window = {"from": "2027-01-09", "until": "2027-01-14"}
        self.assertIsNone(self.due("daily 10:00", "2027-01-08 23:00", **window))
        self.assertEqual("2027-01-09 10:00", self.due("daily 10:00", "2027-01-09 10:01", **window))
        self.assertEqual("2027-01-14 10:00", self.due("daily 10:00", "2027-03-01 10:01", **window))

    def test_clock_changes(self):
        task = Task("probe", self.text(when="daily 03:30"))
        spring = task.latest_due(at("2027-03-28 12:00"), at("2027-03-27 12:00"))
        self.assertEqual("2027-03-28 04:30", datetime.fromtimestamp(spring).strftime("%Y-%m-%d %H:%M"))
        # 31 October has 03:30 twice; both readings of the clock owe the same due time.
        first = at("2027-10-31 02:00") + 2 * HOUR
        self.assertEqual(task.latest_due(first, 0), task.latest_due(first + HOUR, 0))


class OneOff(Base):
    def test_runs_once_late_and_silently_when_all_is_well(self):
        self.file()
        self.assertEqual(0, self.go("2027-01-03 18:30"))
        self.assertEqual(1, self.go("2027-01-04 07:00"))
        self.assertEqual(0, self.go("2027-01-04 07:15"))
        self.assertEqual("done", self.status())
        self.assertEqual([], self.messages())
        with open(self.store.runs("probe")[0]["report"]) as fh:
            self.assertIn("тело отчёта", fh.read())

    def test_claude_gets_reading_only_in_the_folder_of_the_run_and_a_clean_environment(self):
        self.file()
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_PROBE": "1"}):
            self.go("2027-01-03 18:45")
        read = lambda name: open(os.path.join(self.root, name)).read()  # noqa: E731
        for part in ("--restricted", "--strict-mcp-config", "--tools Read,Grep,Glob", "--permission-mode dontAsk"):
            self.assertIn(part, read("argv"))
        self.assertEqual(os.path.join(self.home, "runs", "1"), read("cwd").strip())
        self.assertNotIn("CLAUDE_CODE_PROBE", read("env"))

    def test_the_author_hears_what_needs_a_decision(self):
        self.file()
        self.says(reply("needs_author"))
        self.go("2027-01-03 18:45")
        self.assertEqual("done", self.status())
        (message,) = self.messages()
        for part in ("Проба", "итог needs_author", "Отчёт: ", "cd %s && claude " % self.project):
            self.assertIn(part, message)

    def test_an_answer_out_of_form_is_unclear(self):
        self.file()
        self.says(reply(structured_output=None, result="не понял"))
        self.go("2027-01-03 18:45")
        self.assertIn("не понял", self.messages()[0])

    def test_a_replaced_task_runs_again_for_the_same_due_time(self):
        self.file()
        self.go("2027-01-03 18:45")
        self.file(now=at("2027-01-03 19:00"))
        self.assertEqual(1, self.go("2027-01-03 19:15"))


class Failures(Base):
    def test_two_attempts_an_hour_apart_then_a_stop_and_one_message(self):
        self.file(collect="exit 3")
        self.assertEqual(1, self.go("2027-01-03 18:45"))
        self.assertEqual(0, self.go("2027-01-03 19:30"))
        self.assertEqual([], self.messages())
        self.assertEqual(1, self.go("2027-01-03 19:46"))
        for day in range(4, 12):
            self.assertEqual(0, self.go("2027-01-%02d 10:00" % day))
        self.assertEqual("stopped", self.status())
        self.assertEqual(1, len([m for m in self.messages() if "остановлена" in m and "Проба" in m]))

    def test_a_killed_runner_has_used_the_attempt(self):
        self.file(kind="command", collect="echo x >> %s/ran" % self.root)
        self.store.begin(self.store.load("probe"), at("2027-01-03 18:45"))
        self.go("2027-01-03 21:00")
        self.assertEqual(["interrupted"], self.outcomes())
        self.assertEqual("stopped", self.status())
        self.assertEqual(0, self.count(self.root + "/ran"))

    def test_an_unreachable_service_costs_no_attempt(self):
        self.file()
        self.says(API_DOWN)
        start = at("2027-01-03 18:45")
        for step in range(0, 10):
            self.go(start + step * HOUR)
        self.assertEqual({"transient"}, set(self.outcomes()))
        self.assertEqual("active", self.status())
        self.says(reply())
        self.go(start + 11 * HOUR)
        self.assertEqual("done", self.status())
        self.assertEqual([], self.messages())

    def test_an_unreachable_server_ends_in_one_message_after_two_days(self):
        self.file(when="daily 10:00", collect="exit 255")
        for step in range(0, 4 * 24):
            self.go(at("2027-01-03 10:00") + step * HOUR)
        self.assertEqual({"transient"}, set(self.outcomes()))
        self.assertEqual(1, len([m for m in self.messages() if "двух суток" in m]))

    def test_the_time_limit_takes_the_children_too(self):
        out, err = self.root + "/o", self.root + "/e"
        begun = time.monotonic()
        # The child sits in a session of its own and ignores the polite signal.
        child = "import os,signal,time; os.setsid(); signal.signal(signal.SIGTERM, signal.SIG_IGN); print(os.getpid(), flush=True); time.sleep(60)"
        code = later_run.run_process(["/bin/bash", "-c", "%s -c '%s' & wait" % (sys.executable, child)], self.root,
                                     later_run.clean_env({}), out, err, timeout=2, grace=1)
        self.assertIsNone(code)
        self.assertLess(time.monotonic() - begun, 15)
        pid = int(open(out).read())
        time.sleep(0.3)
        state = subprocess.run(["/bin/ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
        self.assertIn(state[:1], ("", "Z"))

    def test_an_unsent_message_is_sent_later_without_a_second_run(self):
        open(self.down, "w").close()
        self.file()
        self.says(reply("needs_author"))
        self.go("2027-01-03 18:45")
        self.assertEqual([], self.messages())
        os.remove(self.down)
        self.go("2027-01-03 19:00")
        self.assertEqual(1, len(self.messages()))
        self.assertEqual(1, len(self.outcomes()))

    def test_a_broken_file_is_told_once_and_stops_nobody_else(self):
        self.file("good")
        self.file("bad")
        with open(self.store.path("bad"), "w") as fh:
            fh.write("nonsense")
        self.assertEqual(1, self.go("2027-01-03 18:45"))
        self.go("2027-01-03 19:00")
        self.assertEqual("done", self.status("good"))
        self.assertEqual(1, len([m for m in self.messages() if "bad" in m]))

    def test_a_crash_of_the_runner_still_ends_the_run(self):
        self.file()
        with mock.patch.object(later_run, "execute", side_effect=RuntimeError("boom")), redirect_stderr(StringIO()):
            self.go("2027-01-03 18:45")
        self.assertEqual(["failed"], self.outcomes())


class Recurring(Base):
    def command(self, body, when="daily 10:00", **fields):
        self.file(kind="command", collect=body, when=when, **fields)

    def test_missed_days_cost_one_run_for_the_last_of_them(self):
        self.command('echo "$LATER_DUE_DATE" >> %s/days' % self.root)
        self.go("2027-01-06 09:00")
        self.go("2027-01-06 09:15")
        with open(self.root + "/days") as fh:
            self.assertEqual("2027-01-05\n", fh.read())

    def test_a_long_task_does_not_hold_the_short_lane(self):
        self.command("true", lane="long")
        self.file("other", when="once 2027-01-03 10:00")
        self.assertEqual(["short", "long"], later_run.tick(self.home, at("2027-01-03 10:00"), spawn=False))
        held = later_run.Lock(self.home, "lane-long")
        self.assertTrue(held.take())
        self.assertEqual(0, later_run.work(self.home, "long", clock=lambda: at("2027-01-03 10:00")))
        self.assertEqual(1, later_run.work(self.home, "short", clock=lambda: at("2027-01-03 10:00")))
        held.release()

    def test_a_series_of_failures_gives_one_message_then_a_stop_then_revives(self):
        switch = self.root + "/works"
        self.command("[ -e %s ]" % switch, when="daily 09:00,12:00,15:00")
        for hour in ("09:00", "12:00", "15:00"):
            self.go("2027-01-03 " + hour)
        self.assertEqual("active", self.status())
        self.assertEqual(1, len(self.messages()))
        for day in (4, 5, 6):
            for hour in ("09:15", "12:15", "15:15"):
                self.go("2027-01-%02d %s" % (day, hour))
        self.assertEqual("stopped", self.status())
        told = len(self.messages())
        before = len(self.outcomes())
        self.go("2027-01-06 20:00")
        self.assertEqual(before, len(self.outcomes()))
        open(switch, "w").close()
        self.go("2027-01-07 15:30")
        self.assertEqual("active", self.status())
        self.assertIn("Снова работает", self.messages()[-1])
        self.assertEqual(told + 1, len(self.messages()))

    def test_a_self_reporting_command_is_doubled_only_by_the_stop(self):
        self.command("exit 1", self_reporting="yes")
        for day in range(3, 8):
            self.go("2027-01-%02d 10:00" % day)
        self.assertEqual(1, len([m for m in self.messages() if m.startswith("Проба")]))

    def test_an_exit_code_for_the_author_is_no_failure_and_is_not_repeated_daily(self):
        self.command("echo смотри; exit 4", attention_exit="4")
        for day in range(3, 9):
            self.go("2027-01-%02d 10:00" % day)
        self.assertEqual({"attention"}, set(self.outcomes()))
        self.assertEqual(1, len([m for m in self.messages() if "смотри" in m]))
        self.go("2027-01-10 10:00")
        self.assertEqual(2, len([m for m in self.messages() if "смотри" in m]))

    def test_a_dead_source_is_told_even_when_the_command_is_content(self):
        source = self.root + "/app.log"
        open(source, "w").close()
        os.utime(source, (at("2026-10-25 22:00"),) * 2)
        self.command("echo all quiet", fresh=source + " 26h")
        self.go("2027-01-03 10:00")
        self.assertEqual(["attention"], self.outcomes())
        self.assertIn("не обновлялся с 2026-10-25", self.messages()[0])

    def test_a_window_ends_quietly_only_after_a_run(self):
        window = {"from": "2027-01-09", "until": "2027-01-10"}
        self.command("true", **window)
        self.go("2027-01-09 10:00")
        self.go("2027-01-10 10:00")
        self.go("2027-01-11 00:15")
        self.assertEqual("done", self.status())
        self.assertEqual([], [m for m in self.messages() if m.startswith("Проба")])
        self.file("never", kind="command", when="daily 10:00", collect="exit 1", **window)
        for day in (9, 10, 11):
            self.go("2027-01-%02d 10:00" % day)
        self.assertEqual("done", self.status("never"))
        self.assertEqual(1, len([m for m in self.messages() if "ни разу не прошла" in m]))

    def test_a_cancel_during_the_run_stands(self):
        self.command("true")
        task = self.store.load("probe")
        run_id, _ = self.store.begin(task, at("2027-01-03 10:00"))
        self.store.set("probe", status="cancelled")
        self.store.finish(run_id, task, later_run.Result("failed", "x"), at("2027-01-03 10:01"))
        self.assertEqual("cancelled", self.status())
        self.assertEqual(0, self.go("2027-01-04 10:00"))

    def test_digest_once_a_week(self):
        self.command("true")
        for day in range(3, 13):
            for hour in ("10:00", "10:15"):
                self.go("2027-01-%02d %s" % (day, hour))
        digests = [m for m in self.messages() if m.startswith("Отложенные задачи")]
        self.assertEqual(2, len(digests))  # Mondays 4 and 11 January
        self.assertIn("Норма: 7", digests[1])


class Runaway(Base):
    """The defects of the review of 2027-01-02: each spent runs without an end or kept a trouble from the author."""

    def told(self, part):
        return len([m for m in self.messages() if part in m])

    def test_a_missing_project_stops_after_one_run(self):
        self.file(kind="command", when="daily 10:00", collect="true")
        os.rmdir(self.project)
        self.assertEqual(1, self.go("2027-01-03 10:00"))
        for hour in ("10:15", "12:00", "20:00"):
            self.assertEqual(0, self.go("2027-01-03 " + hour))
        self.assertEqual("stopped", self.status())
        self.assertEqual(1, self.told("нет директории"))
        os.mkdir(self.project)
        self.go("2027-01-04 10:15")
        self.assertEqual("active", self.status())

    def test_failures_overtaken_by_the_next_due_time_still_count(self):
        self.says(reply(is_error=True, subtype="error_max_budget_usd", structured_output=None, total_cost_usd=1))
        self.file(when="every 1h", now=at("2027-01-03 00:00"))
        for step in range(4 * 24 * 7):
            self.go(at("2027-01-03 00:00") + step * 900)
        self.assertEqual("stopped", self.status())
        self.assertLess(len(self.outcomes()), 12)  # three hours of failures, then one probe a day
        self.assertEqual((1, 1), (self.told("Сбой:"), self.told("остановлена")))

    def test_a_refusal_after_paid_turns_is_an_attempt(self):
        self.says(dict(API_DOWN, total_cost_usd=0.9))
        self.file()
        for step in range(40):
            self.go(at("2027-01-03 18:45") + step * HOUR)
        self.assertEqual(["failed", "failed"], self.outcomes())

    def test_waiting_gets_rare_after_two_days_and_ends_with_the_window(self):
        self.file(when="daily 10:00", collect="exit 255", **{"from": "2027-01-03", "until": "2027-01-08"})
        for step in range(4 * 24 * 12):
            self.go(at("2027-01-03 10:00") + step * 900)
        self.assertEqual("done", self.status())
        self.assertLess(len(self.outcomes()), 110)
        self.assertEqual((1, 1), (self.told("больше двух суток"), self.told("ни разу не прошла")))

    def test_sleep_is_not_waiting(self):
        self.file(collect="exit 255")
        self.go("2027-01-03 18:45")
        self.go("2027-01-06 09:00")
        self.assertEqual("active", self.status())
        for step in range(1, 8):
            self.go(at("2027-01-06 09:00") + step * HOUR)
        self.assertEqual("stopped", self.status())
        self.assertEqual(1, self.told("/later resume probe"))

    def test_a_failed_pass_leaves_no_heartbeat_but_sends_what_it_can(self):
        self.store.message(None, "привет", at("2027-01-03 10:00"))
        with mock.patch.object(later_run, "digest", side_effect=RuntimeError("boom")), redirect_stderr(StringIO()):
            with self.assertRaises(RuntimeError):
                later_run.tick(self.home, at("2027-01-03 10:00"), spawn=False)
        self.assertEqual(["привет"], self.messages())
        self.assertFalse(os.path.exists(os.path.join(self.home, "heartbeat")))

    def test_a_refused_message_holds_nobody_and_is_tried_ever_less(self):
        tries = os.path.join(self.root, "tries")
        sender = self.script("picky", 'text=$(cat); case "$text" in *плохое*) echo x >> "%s"; exit 1;; esac; echo "$text" >> "%s"; echo ===== >> "%s"'
                             % (tries, self.chat, self.chat))
        with open(os.path.join(self.home, "config.json"), "w") as fh:
            json.dump({"notify": [sender]}, fh)
        start = at("2027-01-05 10:00")
        self.store.message(None, "плохое", start)
        self.store.message(None, "хорошее", start)
        for step in range(4 * 24 * 3):
            later_run.tick(self.home, start + step * 900, spawn=False)
        self.assertEqual(1, self.told("хорошее"))
        self.assertLess(self.count(tries), 12)
        with open(os.path.join(self.home, "heartbeat")) as fh:
            self.assertEqual(1, json.load(fh)["undelivered"])

    def test_a_file_broken_again_is_told_again(self):
        self.file(when="daily 10:00")
        path = self.store.path("probe")
        for day in (3, 5):
            os.rename(path, path + ".away")
            self.go("2027-01-%02d 09:00" % day)
            self.go("2027-01-%02d 09:15" % day)
            os.rename(path + ".away", path)
            self.go("2027-01-%02d 09:30" % day)
        self.assertEqual(2, self.told("Задача журнала probe не работает"))
        self.assertEqual(1, self.told("Испорчен файл:"))  # the digest of Monday, read on Tuesday

    def test_a_verdict_survives_a_report_folder_that_cannot_be_written(self):
        self.says(reply("needs_author"))
        self.file(report=self.project + "/locked")
        os.mkdir(self.project + "/locked", 0o500)
        with redirect_stderr(StringIO()):
            self.go("2027-01-03 18:45")
        run = self.store.runs("probe")[0]
        self.assertEqual(("attention", 0.03), (run["outcome"], run["cost"]))
        self.assertTrue(run["report"].startswith(os.path.join(self.home, "runs")))

    def test_a_clock_set_back_gives_no_extra_attempts(self):
        self.file(collect="exit 3", now=at("2027-01-10 12:00"))
        for step in range(60):
            self.go(at("2027-01-04 10:00") + step * 900)
        self.assertEqual(2, len(self.outcomes()))

    def test_another_time_zone_does_not_repeat_the_day(self):
        self.file(kind="command", when="daily 10:00", collect="true")
        self.go("2027-01-03 10:00")
        self.addCleanup(time.tzset)
        self.addCleanup(os.environ.__setitem__, "TZ", "Europe/Kiev")
        os.environ["TZ"] = "Europe/London"
        time.tzset()
        self.assertEqual(0, self.go("2027-01-03 10:00"))
        self.assertEqual(1, self.go("2027-01-04 10:00"))

    def test_nothing_of_the_command_outlives_it(self):
        for limit, script in ((20, "(sleep 47 &) ; true"), (1, "(sleep 48 &) ; sleep 30")):
            later_run.run_process(["/bin/bash", "-c", script], self.root, later_run.clean_env({}), self.root + "/o",
                                  self.root + "/e", timeout=limit, grace=1)
        time.sleep(0.3)
        alive = subprocess.run(["/bin/ps", "-axo", "command="], capture_output=True, text=True).stdout.splitlines()
        self.assertEqual([], [c for c in alive if c in ("sleep 47", "sleep 48")])

    def test_another_code_is_other_news(self):
        self.file(kind="command", when="daily 10:00", attention_exit="3,4", collect="echo смотри; exit $(cat %s/code)" % self.root)
        for day, code in ((3, 3), (4, 3), (5, 4)):
            with open(self.root + "/code", "w") as fh:
                fh.write(str(code))
            self.go("2027-01-%02d 10:00" % day)
        self.assertEqual(2, self.told("смотри"))


class Commands(Base):
    def run_cli(self, *argv):
        out, err = StringIO(), StringIO()
        with mock.patch.object(later, "HOME", self.home), redirect_stdout(out), redirect_stderr(err):
            code = later.main(list(argv))
        return code, out.getvalue() + err.getvalue()

    def draft(self, **fields):
        path = os.path.join(self.root, "probe.md")
        with open(path, "w") as fh:
            fh.write(self.text(**fields))
        return path

    def test_add_list_cancel(self):
        path = self.draft(when="daily 10:00")
        self.assertEqual(0, self.run_cli("add", path)[0])
        self.assertEqual(1, self.run_cli("add", path)[0])
        self.assertEqual(0, self.run_cli("add", path, "--replace")[0])
        self.assertIn("проект: project", self.run_cli("list")[1])
        self.assertEqual(0, self.run_cli("cancel", "probe")[0])
        self.assertIn("Задач нет", self.run_cli("list")[1])
        self.assertIn("отменена", self.run_cli("list", "--all")[1])
        self.assertEqual(1, self.run_cli("resume", "probe")[0])

    def test_a_paused_task_waits_and_owes_nothing_from_before(self):
        self.run_cli("add", self.draft(when="daily 00:00", kind="command", collect="true"), "--paused")
        self.assertEqual(0, self.go(time.time()))
        self.run_cli("activate", "probe")
        self.assertEqual(0, self.go(time.time()))

    def test_rehearsal(self):
        path = self.draft(kind="command", when="daily 10:00", collect="touch %s/real" % self.root)
        self.run_cli("add", path)
        self.assertEqual(1, self.run_cli("rehearse", "probe")[0])
        self.draft(kind="command", when="daily 10:00", collect="touch %s/real" % self.root, rehearse="echo dry")
        self.run_cli("add", path, "--replace")
        code, out = self.run_cli("rehearse", "probe")
        self.assertEqual((0, True), (code, "dry" in out))
        self.assertFalse(os.path.exists(self.root + "/real"))
        self.assertEqual([], self.outcomes())
        self.assertEqual([], self.messages())


if __name__ == "__main__":
    unittest.main()
