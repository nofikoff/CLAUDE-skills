"""scripts/mobile_app_status.py — the `status` mode: what /mobile-app work a project holds, read-only.

Run: pytest ~/.claude/skills/mobile-app/tests -q
"""
import datetime
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from common import SCRIPTS, TODAY

SCRIPT = SCRIPTS / "mobile_app_status.py"
NO_RESULTS = "Результатов /mobile-app в проекте нет."
TOMORROW = (datetime.date.fromisoformat(TODAY) + datetime.timedelta(days=1)).isoformat()
FRESH = f"Устаревших фактов скилла нет на {TODAY}."
COLUMNS = "| item | severity | owner | evidence | problem | action |\n|---|---|---|---|---|---|\n"


def audit_md(target="onboarding", date="2026-11-21", platform="android", checked="launch.1, launch.2, onboarding.1",
             source="draft `docs/_local/reports/2026-11-20-mobile-app-onboarding.html`", rows=(), kind="flow"):
    head = [f"# Audit: {target}", "", f"**Date:** {date}", f"**Target:** {kind} {target}", f"**Source:** {source}",
            f"**Platform:** {platform}", f"**Checked:** {checked}", ""]
    return "\n".join(head) + "\n## Findings\n" + COLUMNS + "".join(r + "\n" for r in rows)


def row(item="onboarding.1", severity="high", owner="design", evidence="draft A2", problem="карусель", action="убрать"):
    return f"| {item} | {severity} | {owner} | {evidence} | {problem} | {action} |"


class Project:
    def __init__(self, path, git=True, ignore_local=True):
        self.path = Path(path)
        self.path.mkdir(parents=True)
        if git:
            self.git("init", "-q")
            self.git("config", "user.email", "t@example.com")
            self.git("config", "user.name", "t")
            self.write(".gitignore", "docs/_local/\n" if ignore_local else "vendor/\n")
            self.git("add", "-A")
            self.git("commit", "-q", "-m", "fixture")

    def git(self, *args):
        env = dict(os.environ, GIT_OPTIONAL_LOCKS="0")
        return subprocess.run(["git", *args], cwd=self.path, env=env, capture_output=True, text=True, check=True).stdout

    def write(self, rel, content=""):
        p = self.path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return p

    def state(self):
        files = []
        for dirpath, _, names in os.walk(self.path):
            for n in names:
                p = Path(dirpath) / n
                st = p.stat()
                files.append((str(p.relative_to(self.path)), st.st_size, st.st_mtime_ns))
        porcelain = self.git("status", "--porcelain", "--ignored") if (self.path / ".git").exists() else ""
        return sorted(files), porcelain


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name).resolve()

    def tearDown(self):
        self._tmp.cleanup()

    def run_status(self, *args, cwd=None, python=sys.executable):
        return subprocess.run([python, str(SCRIPT), *args], cwd=cwd or self.tmp, capture_output=True, text=True)

    def status(self, project, *args, today=TODAY):
        r = self.run_status("--root", str(project.path), "--today", today, *args)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def block(self, out, title):
        lines = out.splitlines()
        start = next(i for i, l in enumerate(lines) if l.startswith(title))
        rest = lines[start:]
        return rest[:rest.index("")] if "" in rest else rest


class EmptyProjectTest(Base):
    def test_an_empty_directory_outside_git_says_so_and_names_screens(self):
        d = self.tmp / "plain"
        d.mkdir()
        r = self.run_status("--today", TODAY, cwd=d)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, f"Mobile-app-статус: {d}\nвне git — корень: текущий каталог\n\n{NO_RESULTS}\n\n"
                                   f"{FRESH}\n\nСледующая команда: `/mobile-app screens <поток>`\n")

    def test_an_empty_git_project_changes_nothing(self):
        p = Project(self.tmp / "proj")
        before = p.state()
        out = self.status(p)
        self.assertEqual(out, f"Mobile-app-статус: {p.path}\n\n{NO_RESULTS}\n\n{FRESH}\n\n"
                              "Следующая команда: `/mobile-app screens <поток>`\n")
        self.assertEqual(p.state(), before)

    def test_next_prints_one_line(self):
        p = Project(self.tmp / "proj")
        self.assertEqual(self.status(p, "--next"), "/mobile-app screens <поток>\n")

    def test_usage_errors_exit_2(self):
        self.assertEqual(self.run_status("--root", str(self.tmp / "missing")).returncode, 2)
        self.assertEqual(self.run_status("--today", "yesterday").returncode, 2)


class FixtureProjectTest(Base):
    def setUp(self):
        super().setUp()
        self.p = Project(self.tmp / "proj")
        self.p.write("docs/_local/research_notes/2026-11-29-mobile-app/canon.md", "# Canon\n")
        self.p.write("docs/_local/research_notes/2026-11-29-mobile-app/stack-store.md", "# Stack\n")
        self.p.write("docs/_local/reports/2026-11-20-mobile-app-onboarding.html", "<!doctype html>")
        self.p.write("docs/_local/reports/2026-11-25-mobile-app-paywall.html", "<!doctype html>")
        self.p.write("docs/_local/reports/2026-11-25-other-report.html", "<!doctype html>")
        self.p.write("docs/mobile-app/audits/onboarding.md", audit_md(rows=[row(), row("launch.2", "low", "app", "code `app.json:14`")]))

    def test_lists_research_screens_audits_and_coverage(self):
        out = self.status(self.p)
        self.assertEqual(self.block(out, "Исследования:"), ["Исследования:", "  2026-11-29-mobile-app: canon, stack-store"])
        self.assertEqual(self.block(out, "Черновики экранов:"), [
            "Черновики экранов:", "  onboarding  2026-11-20  аудит есть", "  paywall  2026-11-25  аудита нет"])
        self.assertEqual(self.block(out, "Аудиты:"), [
            "Аудиты:", "  onboarding  2026-11-21  android  оценено 3, находок 2 (high 1, medium 0, low 1)"])
        coverage = self.block(out, "Покрытие checklist:")
        self.assertRegex(coverage[0], r"^Покрытие checklist: 3 из \d+ пунктов$")
        self.assertIn("navigation", coverage[1])
        self.assertNotIn("launch", coverage[1])
        self.assertNotIn("Нарушения контракта", out)
        self.assertTrue(out.endswith(f"{FRESH}\n\nСледующая команда: `/mobile-app audit paywall`\n"), out)

    def test_an_audit_older_than_its_draft_is_named_and_comes_next(self):
        self.p.write("docs/_local/reports/2026-11-28-mobile-app-onboarding.html", "<!doctype html>")
        self.p.write("docs/mobile-app/audits/paywall.md", audit_md("paywall", date="2026-11-26", checked="paywall.2"))
        out = self.status(self.p)
        self.assertIn("  onboarding  2026-11-28  аудит старше черновика", out)
        self.assertEqual(self.status(self.p, "--next"), "/mobile-app audit onboarding\n")

    def test_all_flows_audited_closes_the_chain(self):
        self.p.write("docs/mobile-app/audits/paywall.md", audit_md("paywall", date="2026-11-26", checked="paywall.2"))
        self.assertEqual(self.status(self.p, "--next"), "/mobile-app: цепочка пройдена; следующий поток — по решению автора\n")

    def test_a_domain_item_counts_apart(self):
        self.p.write("docs/mobile-app/audits/onboarding.md", audit_md(checked="launch.1, learning.1"))
        out = self.status(self.p)
        self.assertRegex(out, r"Покрытие checklist: 1 из \d+ пунктов")
        self.assertRegex(out, r"  домен learning: 1 из \d+")

    def test_row_violations_name_the_line_and_field_and_drop_the_finding(self):
        text = audit_md(rows=[row(item="navigation.1"), row(owner="team"), row(evidence="screenshot"),
                              row(severity="critical"), row(problem="")])
        self.p.write("docs/mobile-app/audits/onboarding.md", text)
        out = self.status(self.p)
        rel = "docs/mobile-app/audits/onboarding.md"
        lines = text.splitlines()
        first = next(n for n, l in enumerate(lines, 1) if l.startswith("| navigation.1"))
        for offset, field, why in ((0, "item", "нет в строке Checked"), (1, "owner", "не из app, design, backend, store, product"),
                                   (2, "evidence", "не в формах draft, shot, code, console, metrics, manual"),
                                   (3, "severity", "не high, medium или low"), (4, "problem", "пусто")):
            with self.subTest(field=field):
                self.assertIn(f"  {rel}:{first + offset} {field} — {why}", out)
        self.assertIn("находок 0 (high 0, medium 0, low 0)", out)

    def test_header_violations_exclude_the_audit(self):
        cases = [
            ("platform", audit_md(platform="tablet"), "Platform — не android, ios или both"),
            ("future", audit_md(date=TOMORROW), "Date — позже сегодняшней даты"),
            ("target", audit_md(target="other"), "Target — slug не совпадает с именем файла: other"),
            ("source", audit_md(source="figma"), "Source — не в формах draft, build, code"),
            ("checked", audit_md(checked=""), "Checked — пусто"),
        ]
        for name, text, needle in cases:
            with self.subTest(name):
                self.p.write("docs/mobile-app/audits/onboarding.md", text)
                out = self.status(self.p)
                self.assertIn(needle, out)
                self.assertNotIn("Аудиты:", out)

    def test_unknown_and_foreign_platform_items_are_violations_and_leave_checked(self):
        self.p.write("docs/mobile-app/audits/onboarding.md", audit_md(checked="launch.1, launch.3, nope.1"))
        out = self.status(self.p)
        self.assertIn("Checked — пункт платформы ios: launch.3", out)
        self.assertIn("Checked — нет в checklist: nope.1", out)
        self.assertIn("оценено 1,", out)

    def test_a_missing_header_line_and_a_bad_name_are_violations(self):
        self.p.write("docs/mobile-app/audits/onboarding.md", "# Audit\n\n**Date:** 2026-11-21\n")
        self.p.write("docs/mobile-app/audits/Bad Name.md", "x")
        self.p.write("docs/_local/research_notes/2026-11-29-mobile-app/notes.md", "x")
        out = self.status(self.p)
        self.assertIn("docs/mobile-app/audits/onboarding.md — нет строки `**Target:**`", out)
        self.assertIn("docs/mobile-app/audits/Bad Name.md — имя не по шаблону <target>.md", out)
        self.assertIn("docs/_local/research_notes/2026-11-29-mobile-app/notes.md — имя не по шаблону <topic>.md", out)
        self.assertIn("Следующая команда: исправить нарушения в docs/mobile-app/audits/Bad Name.md", out)

    def test_stale_skill_facts_come_first(self):
        out = self.status(self.p, today="2027-03-01")
        stale = self.block(out, "Устаревшие факты скилла")
        self.assertRegex(stale[0], r"^Устаревшие факты скилла \(recheck_after раньше 2027-03-01\): \d+$")
        self.assertIn("  store.md GP-16KB  recheck_after 2027-02-01", stale)
        self.assertEqual(self.status(self.p, "--next", today="2027-03-01"), "/mobile-app research stack-store\n")

    def test_a_stale_domain_benchmark_names_its_domain(self):
        refs = self.tmp / "refs"
        shutil.copytree(SCRIPTS.parent / "references", refs)
        for name in ("store.md", "stack.md", "patterns.md"):
            text = (refs / name).read_text(encoding="utf-8")
            (refs / name).write_text(text.replace("2027-", "2099-"), encoding="utf-8")
        out = self.status(self.p, "--refs", str(refs), "--next", today="2028-01-01")
        self.assertEqual(out, "/mobile-app research domain:learning\n")

    def test_unignored_local_dir_warns(self):
        p = Project(self.tmp / "open", ignore_local=False)
        p.write("docs/_local/reports/2026-11-20-mobile-app-onboarding.html", "x")
        self.assertIn("предупреждение: docs/_local/ не исключён из git", self.status(p))

    def test_the_run_changes_nothing(self):
        before = self.p.state()
        self.status(self.p)
        self.status(self.p, "--next")
        self.assertEqual(self.p.state(), before)

    @unittest.skipUnless(Path("/usr/bin/python3").exists(), "system Python absent")
    def test_runs_on_the_system_python(self):
        # Skill scripts stay on the Python 3.9 of macOS; only the real interpreter catches newer syntax.
        r = self.run_status("--root", str(self.p.path), "--today", TODAY, python="/usr/bin/python3")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Аудиты:", r.stdout)


if __name__ == "__main__":
    unittest.main()
