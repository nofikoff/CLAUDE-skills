"""Tests for landing_status.py — run: python3 -m unittest discover -s ~/.claude/skills/landing/tests -v

Also run on /usr/bin/python3: ADR-012 holds skill scripts to Python 3.9, and only the real 3.9 catches it.
"""
import datetime
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from test_skeleton import CONTRACT, section, table_cells

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
SCRIPT = SCRIPTS / "landing_status.py"
TODAY = "2026-10-12"
EMPTY_PROJECT = "docs/landing/ нет — результатов работы над конверсией в проекте нет."
NEXT_AUDIT = "Следующая команда: `/landing audit <page>`"
CHAIN_DONE = "Следующая команда: цепочка пройдена; следующая страница — по решению автора"
FILES = "`src/page.astro` · `src/Hero.astro`"
COLUMNS = "| block | problem | basis | severity | action_type | owner | action |\n|---|---|---|---|---|---|---|\n"
AUDITS = "docs/landing/audits/"
DRAFTS = "docs/landing/drafts/"


def landing_status():
    """The script as a module, for its constants; imported lazily so a missing script fails the tests that need it."""
    sys.path.insert(0, str(SCRIPTS))
    import landing_status as module
    return module


def days_ago(n):
    return (datetime.date.fromisoformat(TODAY) - datetime.timedelta(days=n)).isoformat()


def row(block="first-screen", problem="кнопка записи ниже первого экрана", basis="эвристика", severity="high",
        action_type="fix", owner="/landing", action="поднять CTA"):
    return f"| {block} | {problem} | {basis} | {severity} | {action_type} | {owner} | {action} |"


def audit_md(sha, date="2026-10-01", files=FILES, rows=(), page="service-a-price", columns=COLUMNS):
    """An audit file; a None part is left out, rows=None drops the Findings section."""
    head = [f"# Audit: {page}", ""]
    if date is not None:
        head.append(f"**Date:** {date}")
    if sha is not None:
        head.append(f"**Commit:** {sha}")
    if files is not None:
        head.append(f"**Files:** {files}")
    body = "" if rows is None else "\n## Findings\n" + columns + "".join(r + "\n" for r in rows)
    return "\n".join(head) + "\n" + body


def line_of(text, needle):
    return next(n for n, l in enumerate(text.splitlines(), 1) if needle in l)


def without_neighbour(out):
    """The status minus its last line: that is /seo's, and what it says is pinned in test_landing_neighbour.py."""
    head, _, last = out.rstrip("\n").rpartition("\n\n")
    assert last.startswith("Соседний скилл:"), last
    return head + "\n"


class Project:
    """A throwaway project tree; git and an ignored docs/_local/ unless a test asks otherwise."""

    def __init__(self, path, git=True, ignore_local=True):
        self.path = Path(path)
        self.path.mkdir(parents=True)
        if git:
            self.git("init", "-q")
            self.git("config", "user.email", "t@example.com")
            self.git("config", "user.name", "t")
            self.write(".gitignore", "docs/_local/\n" if ignore_local else "vendor/\n")
            self.commit()

    def git(self, *args):
        # No optional locks: `git status` in state() must not refresh the index it is measuring.
        env = dict(os.environ, GIT_OPTIONAL_LOCKS="0")
        return subprocess.run(["git", *args], cwd=self.path, env=env, capture_output=True, text=True, check=True).stdout

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", "fixture")

    def head(self):
        return self.git("rev-parse", "HEAD").strip()

    def write(self, rel, content):
        p = self.path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            p.write_bytes(content)
        else:
            p.write_text(content, encoding="utf-8")
        return p

    def state(self):
        """Every file under the root, .git included, with size and mtime: a write anywhere shows up."""
        files = []
        for dirpath, _, names in os.walk(self.path):
            for n in names:
                p = Path(dirpath) / n
                st = p.stat()
                files.append((str(p.relative_to(self.path)), st.st_size, st.st_mtime_ns))
        porcelain = ""
        if (self.path / ".git").exists():
            porcelain = self.git("status", "--porcelain", "--ignored")
        return sorted(files), porcelain


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name).resolve()
        self.p = Project(self.tmp / "proj")
        self.p.write("src/page.astro", "<h1>Татуювання</h1>\n")
        self.p.write("src/Hero.astro", "<section></section>\n")
        self.p.commit()
        self.sha = self.p.head()

    def tearDown(self):
        self._tmp.cleanup()

    def run_status(self, *args, cwd=None, root=None, today=TODAY):
        cmd = [sys.executable, str(SCRIPT)]
        if root is not False:
            cmd += ["--root", str(root or self.p.path)]
        if today:
            cmd += ["--today", today]
        return subprocess.run(cmd + list(args), cwd=cwd or self.p.path, capture_output=True, text=True)

    def status(self, *args, **kw):
        r = self.run_status(*args, **kw)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def audit(self, page="service-a-price", rows=(), **kw):
        text = audit_md(kw.pop("sha", self.sha), rows=rows, page=page, **kw)
        self.p.write(f"{AUDITS}{page}.md", text)
        return text

    def listed(self, out):
        """Lines of the Аудиты block."""
        lines = out.splitlines()
        if "Аудиты:" not in lines:
            return []
        rest = lines[lines.index("Аудиты:") + 1:]
        return rest[:rest.index("")] if "" in rest else rest


class EmptyProjectTest(Base):
    def test_no_docs_landing_says_so_names_audit_and_changes_nothing(self):
        before = self.p.state()
        out = self.status()
        self.assertEqual(self.p.state(), before)
        self.assertIn(f"Landing-статус: {self.p.path}", out)
        self.assertIn(EMPTY_PROJECT, out)
        self.assertIn(NEXT_AUDIT, out)
        for absent in ("Аудиты:", "Черновики:", "Находки:", "Нарушения", "предупреждение", "вне git"):
            self.assertNotIn(absent, out)

    def test_answers_within_five_seconds(self):
        t = time.monotonic()
        self.status()
        self.assertLess(time.monotonic() - t, 5)

    def test_root_from_subdirectory_is_git_toplevel(self):
        sub = self.p.path / "app" / "src"
        sub.mkdir(parents=True)
        out = self.status(root=False, cwd=sub)
        self.assertIn(f"Landing-статус: {self.p.path}", out)
        self.assertNotIn("вне git", out)

    def test_outside_git_root_is_cwd_and_said_once(self):
        plain = Project(self.tmp / "plain", git=False)
        before = plain.state()
        out = self.status(root=False, cwd=plain.path)
        self.assertEqual(plain.state(), before)
        self.assertIn(f"Landing-статус: {plain.path}", out)
        self.assertEqual(out.count("вне git — корень: текущий каталог"), 1)
        self.assertIn(EMPTY_PROJECT, out)
        self.assertNotIn("предупреждение", out)

    def test_empty_landing_directories_print_no_blocks_and_still_name_audit(self):
        (self.p.path / "docs/landing/audits").mkdir(parents=True)
        (self.p.path / "docs/landing/drafts").mkdir(parents=True)
        out = self.status()
        self.assertNotIn(EMPTY_PROJECT, out)
        for absent in ("Аудиты:", "Черновики:", "Находки:", "Нарушения"):
            self.assertNotIn(absent, out)
        self.assertIn(NEXT_AUDIT, out)

    def test_bad_today_and_missing_root_exit_2(self):
        self.assertEqual(self.run_status(today="2026-13-01").returncode, 2)
        self.assertEqual(self.run_status(root=self.tmp / "missing").returncode, 2)


class LocalIgnoreTest(Base):
    WARNING = "предупреждение: docs/_local/ не исключён из git — снимки страниц попадут в историю"

    def test_unignored_local_dir_is_warned(self):
        p = Project(self.tmp / "open", ignore_local=False)
        self.assertIn(self.WARNING, self.status(root=p.path))

    def test_partly_ignored_local_dir_is_warned(self):
        p = Project(self.tmp / "partly", ignore_local=False)
        p.write(".gitignore", "docs/_local/landing/shots/\n")
        self.assertIn(self.WARNING, self.status(root=p.path))

    def test_local_dir_ignored_except_for_psi_is_warned(self):
        p = Project(self.tmp / "no-psi", ignore_local=False)
        p.write(".gitignore", "docs/_local/landing/shots/\ndocs/_local/landing/ga4/\n")
        self.assertIn(self.WARNING, self.status(root=p.path))

    def test_ignored_local_dir_is_silent(self):
        self.assertNotIn("предупреждение", self.status())


class StalenessTest(Base):
    """Fresh, stale by date, stale by commit, stale by both — on a project with a real git history."""

    def touch_page(self):
        self.p.write("src/page.astro", "<h1>Услуга B</h1>\n")
        self.p.commit()

    def line(self, out, page="service-a-price"):
        return next(l for l in self.listed(out) if l.startswith(f"  {page}  "))

    def test_fresh_audit_at_the_threshold_is_not_stale(self):
        age = landing_status().AUDIT_MAX_AGE_DAYS
        self.audit(date=days_ago(age))
        self.assertEqual(self.line(self.status()), f"  service-a-price  {days_ago(age)}  {age} дн.")

    def test_stale_by_date_one_day_past_the_threshold(self):
        age = landing_status().AUDIT_MAX_AGE_DAYS + 1
        self.audit(date=days_ago(age))
        out = self.status()
        self.assertEqual(self.line(out), f"  service-a-price  {days_ago(age)}  {age} дн.  — устарел: по дате")
        self.assertIn("Следующая команда: `/landing audit service-a-price`", out)

    def test_stale_by_commit_in_a_listed_file(self):
        self.audit(date=days_ago(3))
        self.touch_page()
        out = self.status()
        self.assertEqual(self.line(out), f"  service-a-price  {days_ago(3)}  3 дн.  — устарел: по коммиту")
        self.assertIn("Следующая команда: `/landing audit service-a-price`", out)

    def test_stale_by_both(self):
        age = landing_status().AUDIT_MAX_AGE_DAYS + 5
        self.audit(date=days_ago(age))
        self.touch_page()
        self.assertTrue(self.line(self.status()).endswith("  — устарел: по дате, по коммиту"))

    def test_file_deleted_after_the_commit_makes_the_audit_stale(self):
        self.audit(date=days_ago(3))
        self.p.git("rm", "-q", "src/Hero.astro")
        self.p.commit()
        out = self.status()
        self.assertTrue(self.line(out).endswith("  — устарел: по коммиту"))
        self.assertNotIn("Нарушения", out)

    def test_uncommitted_edit_and_commit_elsewhere_do_not_make_it_stale(self):
        self.audit(date=days_ago(3))
        self.p.write("src/other.astro", "x\n")
        self.p.commit()
        self.p.write("src/page.astro", "<h1>правка без коммита</h1>\n")
        self.assertEqual(self.line(self.status()), f"  service-a-price  {days_ago(3)}  3 дн.")

    def test_path_known_only_from_history_is_valid(self):
        self.p.write("src/old.astro", "x\n")
        self.p.commit()
        self.p.git("rm", "-q", "src/old.astro")
        self.p.commit()
        self.audit(date=days_ago(3), sha=self.p.head(), files="`src/old.astro`")
        out = self.status()
        self.assertNotIn("Нарушения", out)
        self.assertEqual(self.line(out), f"  service-a-price  {days_ago(3)}  3 дн.")

    def test_outside_git_only_the_date_is_checked_and_the_skip_is_said_once(self):
        plain = Project(self.tmp / "plain", git=False)
        plain.write("src/page.astro", "x\n")
        plain.write(f"{AUDITS}old.md", audit_md(None, date=days_ago(120), files="`src/page.astro`", page="old"))
        plain.write(f"{AUDITS}new.md", audit_md(self.sha, date=days_ago(2), files="`src/page.astro`", page="new"))
        out = self.status(root=plain.path)
        self.assertEqual(out.count("проверка по коммиту пропущена"), 1)
        self.assertNotIn("вне git — корень", out)
        self.assertNotIn("Нарушения", out)
        self.assertEqual(self.listed(out), [f"  old  {days_ago(120)}  120 дн.  — устарел: по дате",
                                            f"  new  {days_ago(2)}  2 дн."])
        out_cwd = self.status(root=False, cwd=plain.path)
        self.assertEqual(out_cwd.count("вне git — корень: текущий каталог"), 1)
        self.assertEqual(out_cwd.count("проверка по коммиту пропущена"), 1)


class RewrittenHistoryTest(Base):
    """An audit made on a branch merged by squash or rebase: its sha is still an object, but no longer an ancestor of HEAD."""

    def start_branch(self):
        trunk = self.p.git("rev-parse", "--abbrev-ref", "HEAD").strip()
        self.p.git("switch", "-q", "-c", "feat")
        self.p.write("src/page.astro", "<h1>Услуга B</h1>\n")
        self.p.commit()
        return trunk, self.p.head()

    def assert_sha_is_an_object_but_not_an_ancestor(self, sha):
        self.p.git("cat-file", "-e", f"{sha}^{{commit}}")
        ancestry = subprocess.run(["git", "merge-base", "--is-ancestor", sha, "HEAD"], cwd=self.p.path, capture_output=True)
        self.assertEqual(ancestry.returncode, 1)
        self.assertTrue(self.p.git("log", "--format=%H", f"{sha}..HEAD", "--", "src/page.astro").strip())

    def assert_fresh_until_the_merged_content_changes(self, sha):
        self.audit(date=days_ago(3), sha=sha)
        out = self.status()
        self.assertNotIn("Нарушения", out)
        self.assertEqual(self.listed(out), [f"  service-a-price  {days_ago(3)}  3 дн."])
        self.p.write("src/page.astro", "<h1>Эпиляция</h1>\n")
        self.p.commit()
        out = self.status()
        self.assertNotIn("Нарушения", out)
        self.assertEqual(self.listed(out), [f"  service-a-price  {days_ago(3)}  3 дн.  — устарел: по коммиту"])
        self.assertIn("`/landing audit service-a-price`", out)

    def test_squash_merge_and_a_deleted_branch(self):
        trunk, sha = self.start_branch()
        self.p.git("switch", "-q", trunk)
        self.p.git("merge", "-q", "--squash", "feat")
        self.p.git("commit", "-q", "-m", "squash")
        self.p.git("branch", "-q", "-D", "feat")
        self.assert_sha_is_an_object_but_not_an_ancestor(sha)
        self.assert_fresh_until_the_merged_content_changes(sha)

    def test_squash_merge_of_an_edit_made_after_the_audit_is_stale_at_once(self):
        trunk, sha = self.start_branch()
        self.p.write("src/page.astro", "<h1>Услуга B (вариант 2)</h1>\n")
        self.p.commit()
        self.p.git("switch", "-q", trunk)
        self.p.git("merge", "-q", "--squash", "feat")
        self.p.git("commit", "-q", "-m", "squash")
        self.p.git("branch", "-q", "-D", "feat")
        self.audit(date=days_ago(3), sha=sha)
        out = self.status()
        self.assertNotIn("Нарушения", out)
        self.assertEqual(self.listed(out), [f"  service-a-price  {days_ago(3)}  3 дн.  — устарел: по коммиту"])

    def test_rebase_merge_and_a_deleted_branch(self):
        trunk, sha = self.start_branch()
        self.p.git("switch", "-q", trunk)
        self.p.write("src/other.astro", "x\n")
        self.p.commit()
        self.p.git("switch", "-q", "feat")
        self.p.git("rebase", "-q", trunk)
        self.p.git("switch", "-q", trunk)
        self.p.git("merge", "-q", "--ff-only", "feat")
        self.p.git("branch", "-q", "-D", "feat")
        self.assert_sha_is_an_object_but_not_an_ancestor(sha)
        self.assert_fresh_until_the_merged_content_changes(sha)

    def test_a_sha_on_a_branch_merged_with_a_merge_commit_stays_in_the_history(self):
        trunk, sha = self.start_branch()
        self.p.git("switch", "-q", trunk)
        self.p.git("merge", "-q", "--no-ff", "-m", "merge", "feat")
        self.audit(date=days_ago(3), sha=sha)
        self.p.write("src/page.astro", "<h1>Эпиляция</h1>\n")
        self.p.commit()
        out = self.status()
        self.assertNotIn("Нарушения", out)
        self.assertEqual(self.listed(out), [f"  service-a-price  {days_ago(3)}  3 дн.  — устарел: по коммиту"])


class FileLevelViolationTest(Base):
    """Level file of the contract's violation table: the audit leaves the list, the chain and the handoffs."""

    def check(self, name, content, expected):
        self.p.write(f"{AUDITS}{name}", content)
        self.audit(page="service-b", rows=[row()])
        out = self.status()
        self.assertIn(f"  {AUDITS}{name}{expected}\n", out)
        self.assertEqual([l.split()[0] for l in self.listed(out)], ["service-b"])
        self.assertIn("Нарушения контракта (1):", out)

    def test_unreadable_file(self):
        self.check("service-a-price.md", audit_md(self.sha, rows=[row()]).encode("cp1251"), " — нечитаем: не UTF-8")

    def test_name_is_not_a_slug(self):
        self.check("Service_A_Price.md", audit_md(self.sha), " — имя не по шаблону <slug>.md")

    def test_no_date(self):
        self.check("service-a-price.md", audit_md(self.sha, date=None), " — нет строки `**Date:** YYYY-MM-DD`")

    def test_date_that_does_not_parse(self):
        self.check("service-a-price.md", audit_md(self.sha, date="2026-13-01"), ":3 Date — не дата YYYY-MM-DD: 2026-13-01")
        self.check("service-a-price.md", audit_md(self.sha, date="вчера"), ":3 Date — не дата YYYY-MM-DD: вчера")

    def test_date_later_than_today(self):
        self.check("service-a-price.md", audit_md(self.sha, date="2026-10-13"), ":3 Date — позже сегодняшней даты")

    def test_no_files_line(self):
        self.check("service-a-price.md", audit_md(self.sha, files=None), " — нет строки `**Files:**`")

    def test_empty_files_line(self):
        self.check("service-a-price.md", audit_md(self.sha, files=""), ":5 Files — нет путей в обратных кавычках")
        self.check("service-a-price.md", audit_md(self.sha, files="src/page.astro"), ":5 Files — нет путей в обратных кавычках")

    def test_no_commit_line_in_a_git_project(self):
        self.check("service-a-price.md", audit_md(None), " — нет строки `**Commit:** <sha>`")

    def test_commit_that_is_not_40_hex(self):
        self.check("service-a-price.md", audit_md(self.sha[:7]), f":4 Commit — не 40 hex: {self.sha[:7]}")

    def test_a_repeated_header_line_is_a_violation_but_the_first_is_read(self):
        text = audit_md(self.sha, date=days_ago(3)).replace(f"**Date:** {days_ago(3)}\n", f"**Date:** {days_ago(3)}\n**Date:** 2020-01-01\n")
        self.p.write(f"{AUDITS}service-a-price.md", text)
        out = self.status()
        self.assertIn(f"  {AUDITS}service-a-price.md:4 Date — повтор строки, читается первая\n", out)
        self.assertEqual(self.listed(out), [f"  service-a-price  {days_ago(3)}  3 дн."])

    def test_header_lines_are_looked_for_in_the_first_ten_lines_only(self):
        text = "# Audit\n" + "\n" * 10 + f"**Date:** {days_ago(3)}\n**Commit:** {self.sha}\n**Files:** {FILES}\n"
        self.p.write(f"{AUDITS}service-a-price.md", text)
        self.assertIn(f"{AUDITS}service-a-price.md — нет строки `**Date:** YYYY-MM-DD`", self.status())

    def test_excluded_audit_is_not_a_chain_candidate_and_names_the_fix(self):
        self.p.write(f"{AUDITS}service-a-price.md", audit_md(self.sha, date=None))
        out = self.status()
        self.assertIn(f"Следующая команда: исправить нарушения в {AUDITS}service-a-price.md", out)
        self.assertNotIn("Аудиты:", out)

    def test_outside_git_a_commit_line_is_not_required_and_not_checked(self):
        plain = Project(self.tmp / "plain", git=False)
        plain.write("src/page.astro", "x\n")
        plain.write(f"{AUDITS}a.md", audit_md(None, date=days_ago(2), files="`src/page.astro`", page="a"))
        plain.write(f"{AUDITS}b.md", audit_md("not-a-sha", date=days_ago(2), files="`src/page.astro`", page="b"))
        out = self.status(root=plain.path)
        self.assertNotIn("Нарушения", out)
        self.assertEqual([l.split()[0] for l in self.listed(out)], ["a", "b"])


class CommitLevelViolationTest(Base):
    """Level commit: the audit stays listed without the commit check, the reason is named, the age is still checked."""

    def test_sha_missing_from_the_history(self):
        ghost = "0123456789abcdef0123456789abcdef01234567"
        self.audit(date=days_ago(3), sha=ghost)
        self.p.write("src/page.astro", "changed\n")
        self.p.commit()
        out = self.status()
        self.assertIn(f"  {AUDITS}service-a-price.md:4 Commit — нет в истории проекта\n", out)
        self.assertEqual(self.listed(out), [f"  service-a-price  {days_ago(3)}  3 дн.  — коммит не проверен: sha не в истории"])

    def test_age_is_still_checked_when_the_commit_is_not(self):
        age = landing_status().AUDIT_MAX_AGE_DAYS + 1
        self.audit(date=days_ago(age), sha="0123456789abcdef0123456789abcdef01234567")
        line = self.listed(self.status())[0]
        self.assertTrue(line.endswith("  — устарел: по дате; коммит не проверен: sha не в истории"), line)

    def test_each_invalid_files_path(self):
        self.p.write("docs/_local/shot.png", "x")
        (self.tmp / "outside.txt").write_text("x\n", encoding="utf-8")
        os.symlink(self.tmp, self.p.path / "link")
        cases = [
            ("`../outside.txt`", "путь за корнем проекта: ../outside.txt"),
            ("`link/outside.txt`", "путь за корнем проекта: link/outside.txt"),
            ("`/etc/hosts`", "путь за корнем проекта: /etc/hosts"),
            ("`src/../../x.txt`", "путь за корнем проекта: src/../../x.txt"),
            ("`docs/_local/shot.png`", "путь под .gitignore: docs/_local/shot.png"),
            ("`src/missing.astro`", "нет ни в дереве, ни в истории: src/missing.astro"),
            ("`src/*.astro`", "нет ни в дереве, ни в истории: src/*.astro"),
            ("`:(glob)src/*.astro`", "путь за корнем проекта: :(glob)src/*.astro"),
        ]
        for files, reason in cases:
            with self.subTest(files=files):
                self.audit(date=days_ago(3), files=f"`src/page.astro` · {files}")
                out = self.status()
                self.assertIn(f"  {AUDITS}service-a-price.md:5 Files — {reason}\n", out)
                self.assertEqual(self.listed(out), [f"  service-a-price  {days_ago(3)}  3 дн.  — коммит не проверен: недопустимый путь в Files"])

    def test_invalid_path_blocks_the_commit_check_even_when_a_listed_file_changed(self):
        self.audit(date=days_ago(3), files="`src/page.astro` · `src/missing.astro`")
        self.p.write("src/page.astro", "changed\n")
        self.p.commit()
        line = self.listed(self.status())[0]
        self.assertNotIn("по коммиту", line)
        self.assertIn("коммит не проверен", line)

    def test_audit_with_a_commit_level_violation_keeps_its_findings(self):
        self.audit(date=days_ago(3), sha="0123456789abcdef0123456789abcdef01234567", rows=[row(), row(block="seo-h1", owner="/seo page service-a-price")])
        out = self.status()
        self.assertIn("  /landing  1 (к черновику: 1, черновик есть: 0, нужна правка вне текста: 0)\n", out)
        self.assertIn("  передано в /seo  1\n", out)

    def test_git_that_does_not_answer_the_ancestry_check_is_no_violation(self):
        ls = landing_status()
        self.audit(date=days_ago(3))
        real_git = ls.git

        def git(cwd, *args, **kw):
            return None if args[0] == "merge-base" else real_git(cwd, *args, **kw)

        with mock.patch.object(ls, "git", git):
            report = ls.Report(self.p.path, datetime.date.fromisoformat(TODAY), True)
            scan = ls.scan_project(report)
        self.assertEqual(report.violations, [])
        self.assertEqual([a.unchecked for a in scan.audits], ["git не ответил"])


class ProjectBelowToplevelTest(Base):
    """`--root` on a subdirectory of the repository: a Files path stays inside that subdirectory."""

    def setUp(self):
        super().setUp()
        self.p.write("outside.txt", "v1\n")
        self.p.write("sub/src/page.astro", "<h1>x</h1>\n")
        self.p.commit()
        self.sub_sha = self.p.head()
        self.p.write("outside.txt", "v2\n")
        self.p.commit()

    def test_git_pathspec_magic_does_not_reach_the_repository_toplevel(self):
        sub = self.p.path / "sub"
        for magic in (":/outside.txt", ":(top)outside.txt"):
            with self.subTest(magic=magic):
                probe = subprocess.run(["git", "-C", str(sub), "log", "--format=%H", "-1", "--", magic], capture_output=True, text=True)
                self.assertTrue(probe.stdout.strip(), "git must resolve the magic from the toplevel, or the test proves nothing")
                self.p.write(f"sub/{AUDITS}service-a-price.md",
                             audit_md(self.sub_sha, date=days_ago(3), files=f"`src/page.astro` · `{magic}`"))
                out = self.status(root=sub)
                self.assertIn(f"  {AUDITS}service-a-price.md:5 Files — путь за корнем проекта: {magic}\n", out)
                self.assertEqual(self.listed(out), [f"  service-a-price  {days_ago(3)}  3 дн.  — коммит не проверен: недопустимый путь в Files"])

    def test_a_path_of_the_subdirectory_is_checked_against_its_own_history(self):
        self.p.write(f"sub/{AUDITS}service-a-price.md", audit_md(self.sub_sha, date=days_ago(3), files="`src/page.astro`"))
        out = self.status(root=self.p.path / "sub")
        self.assertNotIn("Нарушения", out)
        self.assertEqual(self.listed(out), [f"  service-a-price  {days_ago(3)}  3 дн."])
        self.p.write("sub/src/page.astro", "<h1>y</h1>\n")
        self.p.commit()
        out = self.status(root=self.p.path / "sub")
        self.assertNotIn("Нарушения", out)
        self.assertEqual(self.listed(out), [f"  service-a-price  {days_ago(3)}  3 дн.  — устарел: по коммиту"])


class RowLevelViolationTest(Base):
    def test_each_row_violation_names_file_line_and_column(self):
        rows = [
            row(block="hero"),
            row(problem=""),
            row(basis="наверное"),
            row(basis="измерено ga4 2026-10-13"),
            row(basis="измерено yandex 2026-10-01"),
            row(basis="измерено ga4 2026-13-45"),
            row(severity="critical"),
            row(action_type="refactor"),
            row(owner="/seo page service-a-price"),
            row(block="seo-h1", owner="/landing"),
            row(block="seo-h1", owner="/seo core"),
            row(block="seo-h1", owner="/seo page other"),
            row(block="seo-internal-links", owner="/seo page service-a-price"),
            row(action=""),
        ]
        text = self.audit(date=days_ago(3), rows=rows)
        first = line_of(text, "| hero |")
        expected = [
            "block — не из списка блоков",
            "problem — пусто",
            "basis — не эвристика и не измерено <source> YYYY-MM-DD",
            "basis — дата позже сегодняшней",
            "basis — источник не из page-browser, ga4, psi, manual",
            "basis — дата не разбирается",
            "severity — не high, medium или low",
            "action_type — не fix, test, instrument или investigate",
            "owner — ожидается /landing",
            "owner — ожидается /seo page service-a-price",
            "owner — ожидается /seo page service-a-price",
            "owner — ожидается /seo page service-a-price",
            "owner — ожидается /seo audit internal-links",
            "action — пусто",
        ]
        out = self.status()
        for offset, reason in enumerate(expected):
            with self.subTest(offset=offset):
                self.assertIn(f"  {AUDITS}service-a-price.md:{first + offset} {reason}\n", out)
        self.assertIn(f"Нарушения контракта ({len(expected)}):", out)
        self.assertNotIn("Находки:", out)
        self.assertEqual(len(self.listed(out)), 1)

    def test_measured_basis_with_each_source_is_accepted(self):
        rows = [row(basis=f"измерено {s} 2026-10-11") for s in ("page-browser", "ga4", "psi", "manual")]
        self.audit(date=days_ago(3), rows=rows)
        out = self.status()
        self.assertNotIn("Нарушения", out)
        self.assertIn("  /landing  4 (", out)

    def test_missing_required_column_names_the_header_and_drops_every_row(self):
        columns = "| block | problem | basis | severity | action_type | action |\n|---|---|---|---|---|---|\n"
        rows = ["| first-screen | кнопка ниже | эвристика | high | fix | поднять |", "| value-proposition | заголовок | эвристика | low | test | переписать |"]
        text = self.audit(date=days_ago(3), rows=rows, columns=columns)
        out = self.status()
        self.assertIn(f"  {AUDITS}service-a-price.md:{line_of(text, '| block |')} owner — нет колонки\n", out)
        self.assertIn("Нарушения контракта (1):", out)
        self.assertNotIn("Находки:", out)

    def test_row_with_a_wrong_cell_count_is_a_violation(self):
        text = self.audit(date=days_ago(3), rows=["| first-screen | кнопка | эвристика | high |"])
        self.assertIn(f"  {AUDITS}service-a-price.md:{line_of(text, '| first-screen |')} — не та длина строки\n", self.status())

    def test_extra_columns_case_and_escaped_pipes_are_fine(self):
        columns = "| Block | Problem | Basis | Severity | Action_Type | Owner | Action | notes |\n|:---|---|---|---|---|---|---:|---|\n"
        rows = [row(problem="кнопка \\| ниже") + " заметка |"]
        self.audit(date=days_ago(3), rows=rows, columns=columns)
        out = self.status()
        self.assertNotIn("Нарушения", out)
        self.assertIn("  /landing  1 (", out)

    def test_audit_mode_columns_and_sections_change_neither_violations_groups_nor_handoffs(self):
        # The sections and columns `audit` writes on top of the base grammar (contract.md §Audit file); a status that
        # started to read them would shift the groups of every audit written by the mode.
        rows = [row(), row(block="value-proposition", action_type="test"), row(block="speed"),
                row(block="seo-h1", owner="/seo page service-a-price")]
        self.audit(date=days_ago(3), rows=rows)
        plain = (without_neighbour(self.status()), self.status("--handoffs"))
        extras = ["first-screen.1", "value-proposition.2", "speed.3", "seo-h1.1"]
        columns = "| block | problem | basis | severity | action_type | owner | action | item | evidence | lang |\n" \
                  "|---|---|---|---|---|---|---|---|---|---|\n"
        findings = "".join(f"{r} {item} | shot uk-390 y=1020 | all |\n" for r, item in zip(rows, extras))
        text = "\n".join([
            "# Audit: service-a-price", "",
            f"**Date:** {days_ago(3)}", f"**Commit:** {self.sha}", f"**Files:** {FILES}", "",
            "Находка — область внимания для проверки, а не доказанный дефект.", "",
            "## Scope", "- uk: https://example.com/", "",
            "## Owner answers", "| question | answer | by | date |", "|---|---|---|---|",
            "| owner.1 | запись через телефон | автор | 2026-10-13 |", "",
            "## Findings", columns + findings,
            "## Questions for the owner", "- owner.3 — Какие возражения клиенты называют перед записью?", "",
        ])
        self.p.write(f"{AUDITS}service-a-price.md", text)
        out = without_neighbour(self.status())
        self.assertNotIn("Нарушения", out)
        self.assertEqual((out, self.status("--handoffs")), plain)
        self.assertIn("  /landing  3 (к черновику: 2, черновик есть: 0, нужна правка вне текста: 1)\n  передано в /seo  1\n", out)

    def test_a_cell_wrapped_in_backticks_is_read_without_them(self):
        self.audit(date=days_ago(3), rows=[row(block="`first-screen`", owner="`/landing`")])
        self.assertNotIn("Нарушения", self.status())

    def test_audit_without_findings_section_or_with_an_empty_table_is_valid(self):
        self.audit(page="no-section", date=days_ago(3), rows=None)
        self.audit(page="empty-table", date=days_ago(4), rows=())
        out = self.status()
        self.assertNotIn("Нарушения", out)
        self.assertNotIn("Находки:", out)
        self.assertEqual([l.split()[0] for l in self.listed(out)], ["empty-table", "no-section"])

    def test_findings_section_with_text_but_no_table_is_a_violation(self):
        text = audit_md(self.sha, date=days_ago(3), rows=None) + "\n## Findings\nпока ничего\n| block |\n"
        self.p.write(f"{AUDITS}service-a-price.md", text)
        self.assertIn(f"  {AUDITS}service-a-price.md:{line_of(text, '## Findings')} ## Findings — нет таблицы\n", self.status())

    def test_the_findings_heading_may_differ_in_case_and_carry_a_tail(self):
        for heading in ("## findings", "## Findings (7)", "##  FINDINGS — разбор"):
            with self.subTest(heading=heading):
                text = audit_md(self.sha, date=days_ago(3), rows=[row(), row(block="seo-h1", owner="/seo page service-a-price")])
                self.p.write(f"{AUDITS}service-a-price.md", text.replace("## Findings", heading))
                out = self.status()
                self.assertNotIn("Нарушения", out)
                self.assertIn("  /landing  1 (", out)
                self.assertEqual(len(self.status("--handoffs").splitlines()), 1)

    def test_a_findings_table_outside_a_findings_section_is_a_violation(self):
        text = audit_md(self.sha, date=days_ago(3), rows=None) + "\n## Результаты\n" + COLUMNS + row() + "\n"
        self.p.write(f"{AUDITS}service-a-price.md", text)
        out = self.status()
        self.assertIn(f"  {AUDITS}service-a-price.md:{line_of(text, '| block |')} — таблица находок вне раздела ## Findings\n", out)
        self.assertIn("Нарушения контракта (1):", out)
        self.assertNotIn("Находки:", out)
        self.assertEqual(len(self.listed(out)), 1)

    def test_a_findings_heading_is_a_whole_word(self):
        text = audit_md(self.sha, date=days_ago(3), rows=[row()]).replace("## Findings", "## Findingsless")
        self.p.write(f"{AUDITS}service-a-price.md", text)
        self.assertIn("— таблица находок вне раздела ## Findings\n", self.status())

    def test_a_text_only_findings_heading_before_the_real_section_names_the_lost_table(self):
        text = (audit_md(self.sha, date=days_ago(3), rows=None)
                + "\n## Findings summary\nкратко\n\n## Findings\n" + COLUMNS + row() + "\n")
        self.p.write(f"{AUDITS}service-a-price.md", text)
        out = self.status()
        self.assertIn(f"  {AUDITS}service-a-price.md:{line_of(text, '## Findings') + 3} — повтор раздела ## Findings, читается первый\n", out)
        self.assertIn(f"  {AUDITS}service-a-price.md:{line_of(text, '| block |')} — таблица находок вне раздела ## Findings\n", out)
        self.assertIn("Нарушения контракта (2):", out)

    def test_a_table_under_another_heading_after_a_findings_section_is_a_violation(self):
        text = (audit_md(self.sha, date=days_ago(3), rows=None)
                + "\n## Findings\nсм. ниже\n\n## Детали\n" + COLUMNS + row() + "\n")
        self.p.write(f"{AUDITS}service-a-price.md", text)
        out = self.status()
        self.assertIn(f"  {AUDITS}service-a-price.md:{line_of(text, '| block |')} — таблица находок вне раздела ## Findings\n", out)
        self.assertIn("Нарушения контракта (1):", out)
        self.assertNotIn("Находки:", out)

    def test_a_second_findings_table_in_the_section_is_named_and_the_first_is_read(self):
        text = (audit_md(self.sha, date=days_ago(3), rows=[row()])
                + "\nещё одна таблица\n\n" + COLUMNS + row(block="value-proposition") + "\n")
        self.p.write(f"{AUDITS}service-a-price.md", text)
        out = self.status()
        second = [n for n, l in enumerate(text.splitlines(), 1) if l.startswith("| block |")][1]
        self.assertIn(f"  {AUDITS}service-a-price.md:{second} — вторая таблица находок в разделе, читается первая\n", out)
        self.assertIn("  /landing  1 (", out)


class DraftsTest(Base):
    def test_valid_drafts_are_counted_and_bad_names_are_violations(self):
        self.p.write(f"{DRAFTS}service-a-price-first-screen.md", "# Draft\n")
        self.p.write(f"{DRAFTS}service-b-why-us.md", "# Draft\n")
        self.p.write(f"{DRAFTS}service-a-price.md", "# Draft\n")
        self.p.write(f"{DRAFTS}service-a-price-speed.md", "# Draft\n")
        self.p.write(f"{DRAFTS}Draft_1.md", "# Draft\n")
        self.p.write(f"{DRAFTS}why-us.md", "# Draft\n")
        self.p.write(f"{DRAFTS}.DS_Store", b"\x00")
        out = self.status()
        self.assertIn("Черновики: 2\n", out)
        for name in ("service-a-price.md", "service-a-price-speed.md", "Draft_1.md", "why-us.md"):
            self.assertIn(f"  {DRAFTS}{name} — имя не по шаблону <page>-<block>.md\n", out)
        self.assertIn("Нарушения контракта (4):", out)
        self.assertNotIn(".DS_Store", out)
        self.assertNotIn(EMPTY_PROJECT, out)

    def test_block_is_the_longest_text_suffix_and_the_page_may_end_in_a_block_slug(self):
        self.audit(page="why-us", date=days_ago(3), rows=[row(block="pricing")])
        self.audit(page="first-screen", date=days_ago(3), rows=[row(block="first-screen")])
        self.audit(page="plain", date=days_ago(3), rows=[row(block="why-us")])
        self.p.write(f"{DRAFTS}why-us-pricing.md", "# Draft\n")
        self.p.write(f"{DRAFTS}first-screen-first-screen.md", "# Draft\n")
        out = self.status()
        self.assertNotIn("Нарушения", out)
        self.assertIn("  /landing  3 (к черновику: 1, черновик есть: 2, нужна правка вне текста: 0)\n", out)

    def test_draft_directory_entry_is_a_naming_violation(self):
        (self.p.path / DRAFTS / "folder-why-us.md").mkdir(parents=True)
        self.assertIn(f"  {DRAFTS}folder-why-us.md — имя не по шаблону <page>-<block>.md\n", self.status())

    def test_drafts_alone_do_not_make_the_project_empty(self):
        self.p.write(f"{DRAFTS}service-a-price-why-us.md", "# Draft\n")
        out = self.status()
        self.assertNotIn(EMPTY_PROJECT, out)
        self.assertIn("Черновики: 1\n", out)


class GroupsTest(Base):
    def test_groups_are_disjoint_and_sum_to_the_landing_total(self):
        self.p.write(f"{DRAFTS}service-a-price-primary-cta.md", "# Draft\n")
        rows = [
            row(block="first-screen", action_type="fix"),
            row(block="value-proposition", action_type="test"),
            row(block="primary-cta", action_type="fix"),
            row(block="speed", action_type="fix"),
            row(block="measurement", action_type="instrument"),
            row(block="why-us", action_type="investigate"),
            row(block="seo-h1", owner="/seo page service-a-price"),
            row(block="seo-internal-links", owner="/seo audit internal-links"),
            row(block="pricing", severity="urgent"),
        ]
        self.audit(date=days_ago(3), rows=rows)
        out = self.status()
        self.assertIn("Находки:\n  /landing  6 (к черновику: 2, черновик есть: 1, нужна правка вне текста: 3)\n  передано в /seo  2\n", out)
        self.assertIn("Черновики: 1\n", out)
        self.assertIn("Нарушения контракта (1):", out)

    def test_findings_of_several_audits_are_added_up(self):
        self.audit(page="a-page", date=days_ago(3), rows=[row(), row(block="seo-h1", owner="/seo page a-page")])
        self.audit(page="b-page", date=days_ago(4), rows=[row(block="speed")])
        out = self.status()
        self.assertIn("  /landing  2 (к черновику: 1, черновик есть: 0, нужна правка вне текста: 1)\n  передано в /seo  1\n", out)

    def test_stale_audit_findings_are_counted(self):
        self.audit(date=days_ago(landing_status().AUDIT_MAX_AGE_DAYS + 1), rows=[row()])
        self.assertIn("  /landing  1 (", self.status())


class FullStatusTest(Base):
    def test_layout_follows_the_cli_contract(self):
        self.audit(page="service-a-price", date="2026-07-01", rows=[row(), row(block="seo-h1", owner="/seo page service-a-price")])
        self.audit(page="service-b", date="2026-10-01", rows=[row(block="speed", owner="/seo page service-b")])
        self.p.write("src/page.astro", "changed\n")
        self.p.commit()
        self.p.write(f"{DRAFTS}service-b-why-us.md", "# Draft\n")
        text = (self.p.path / AUDITS / "service-b.md").read_text(encoding="utf-8")
        out = without_neighbour(self.status())
        self.assertEqual(out, "\n".join([
            f"Landing-статус: {self.p.path}",
            "",
            "Аудиты:",
            "  service-a-price  2026-07-01  103 дн.  — устарел: по дате, по коммиту",
            "  service-b  2026-10-01  11 дн.  — устарел: по коммиту",
            "",
            "Черновики: 1",
            "",
            "Находки:",
            "  /landing  1 (к черновику: 1, черновик есть: 0, нужна правка вне текста: 0)",
            "  передано в /seo  1",
            "",
            "Нарушения контракта (1):",
            f"  {AUDITS}service-b.md:{line_of(text, '| speed |')} owner — ожидается /landing",
            "",
            "Следующая команда: `/landing audit service-a-price`",
        ]) + "\n")
        self.assertTrue(self.status().rstrip("\n").split("\n")[-1].startswith("Соседний скилл: "))

    def test_only_the_audit_older_than_the_last_commit_is_stale(self):
        self.audit(page="fresh-one", date=days_ago(2))
        self.p.write("src/page.astro", "changed\n")
        self.p.commit()
        self.audit(page="later", date=days_ago(2), sha=self.p.head())
        out = self.status()
        self.assertEqual(self.listed(out), [f"  fresh-one  {days_ago(2)}  2 дн.  — устарел: по коммиту", f"  later  {days_ago(2)}  2 дн."])

    def test_status_writes_nothing(self):
        self.audit(date=days_ago(3), rows=[row(), row(block="seo-h1", owner="/seo page service-a-price")])
        self.p.write(f"{DRAFTS}service-a-price-first-screen.md", "# Draft\n")
        before = self.p.state()
        self.status()
        self.status("--next")
        self.assertEqual(self.p.state(), before)


class ChainTest(Base):
    """The five steps of the chain, in order; `--next` prints the same decision as one line."""

    def next_line(self):
        return self.status("--next").splitlines()

    def test_step_1_no_audit_files(self):
        self.assertEqual(self.next_line(), ["/landing audit <page>"])
        (self.p.path / "docs/landing/audits").mkdir(parents=True)
        self.assertEqual(self.next_line(), ["/landing audit <page>"])
        self.assertIn(NEXT_AUDIT, self.status())

    def test_step_2_every_file_excluded_names_the_first_by_name(self):
        self.p.write(f"{AUDITS}b-page.md", audit_md(self.sha, date=None, page="b-page"))
        self.p.write(f"{AUDITS}a-page.md", audit_md(self.sha, date=None, page="a-page"))
        self.assertEqual(self.next_line(), [f"/landing: исправить нарушения в {AUDITS}a-page.md"])
        self.assertIn(f"Следующая команда: исправить нарушения в {AUDITS}a-page.md", self.status())

    def test_step_3_oldest_stale_audit_wins_over_draft_candidates(self):
        age = landing_status().AUDIT_MAX_AGE_DAYS
        self.audit(page="bb-page", date=days_ago(age + 10), rows=[row()])
        self.audit(page="aa-page", date=days_ago(age + 10))
        self.audit(page="fresh", date=days_ago(2), rows=[row()])
        self.assertEqual(self.next_line(), ["/landing audit aa-page"])
        self.audit(page="oldest", date=days_ago(age + 40))
        self.assertEqual(self.next_line(), ["/landing audit oldest"])

    def test_step_3_stale_by_commit_counts_too(self):
        self.audit(page="touched", date=days_ago(2), rows=[row()])
        self.p.write("src/page.astro", "changed\n")
        self.p.commit()
        self.audit(page="later", date=days_ago(2), sha=self.p.head(), rows=[row()])
        self.assertEqual(self.next_line(), ["/landing audit touched"])

    def test_step_4_candidates_by_severity_then_block_order_then_slug(self):
        self.audit(page="alpha", date=days_ago(3), rows=[
            row(block="first-screen", severity="medium"),
            row(block="primary-cta", severity="high"),
            row(block="why-us", severity="high", action_type="investigate"),
            row(block="speed", severity="high"),
            row(block="seo-h1", severity="high", owner="/seo page alpha"),
            row(block="pricing", severity="urgent"),
            row(block="objections-faq", severity="high", action_type="instrument"),
        ])
        self.audit(page="beta", date=days_ago(3), rows=[row(block="primary-cta", severity="high")])
        self.audit(page="zeta", date=days_ago(3), rows=[row(block="first-screen", severity="high")])
        order = [
            ("zeta", "first-screen"), ("alpha", "primary-cta"), ("beta", "primary-cta"), ("alpha", "first-screen"),
        ]
        for page, block in order:
            self.assertEqual(self.next_line(), [f"/landing draft {page} {block}"])
            self.assertIn(f"Следующая команда: `/landing draft {page} {block}`", self.status())
            self.p.write(f"{DRAFTS}{page}-{block}.md", "# Draft\n")
        self.assertEqual(self.next_line(), ["/landing: цепочка пройдена; следующая страница — по решению автора"])

    def test_step_4_a_test_action_on_a_text_block_is_a_candidate(self):
        self.audit(date=days_ago(3), rows=[row(block="value-proposition", action_type="test", severity="low")])
        self.assertEqual(self.next_line(), ["/landing draft service-a-price value-proposition"])

    def test_step_5_chain_done_when_no_candidates_remain(self):
        self.audit(date=days_ago(3), rows=[row(block="speed"), row(block="seo-h1", owner="/seo page service-a-price")])
        self.assertEqual(self.next_line(), ["/landing: цепочка пройдена; следующая страница — по решению автора"])
        self.assertIn(CHAIN_DONE, self.status())

    def test_violating_files_and_rows_are_not_in_the_chain(self):
        self.audit(page="good", date=days_ago(3), rows=[row(block="speed")])
        self.p.write(f"{AUDITS}bad.md", audit_md(self.sha, date=None, page="bad", rows=[row()]))
        self.audit(page="rows", date=days_ago(3), rows=[row(severity="critical")])
        self.assertEqual(self.next_line(), ["/landing: цепочка пройдена; следующая страница — по решению автора"])


class NextFlagTest(Base):
    def test_next_is_exactly_one_line_and_the_tree_is_unchanged(self):
        self.audit(date=days_ago(3), rows=[row()])
        before = self.p.state()
        r = self.run_status("--next")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, "/landing draft service-a-price first-screen\n")
        self.assertEqual(r.stderr, "")
        self.assertEqual(self.p.state(), before)

    def test_next_prints_no_notes_or_warnings(self):
        p = Project(self.tmp / "open", ignore_local=False)
        self.assertEqual(self.status("--next", root=p.path), "/landing audit <page>\n")


class HandoffsTest(Base):
    """The findings owned by /seo, as JSON Lines, for the status of /seo to show."""

    KEYS = ["page", "block", "problem", "severity", "command"]

    def handoffs(self, **kw):
        r = self.run_status("--handoffs", **kw)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stderr, "")
        return r.stdout

    def records(self, **kw):
        return [json.loads(l) for l in self.handoffs(**kw).splitlines()]

    def test_only_seo_findings_of_rows_without_violations_are_handed_off(self):
        self.audit(date=days_ago(3), rows=[
            row(),
            row(block="seo-h1", problem="H1 не содержит запрос кластера `service-a-price`", severity="medium", owner="/seo page service-a-price"),
            row(block="seo-internal-links", problem="нет ссылки на обзорную", severity="low", owner="/seo audit internal-links"),
            row(block="seo-title", owner="/seo core"),
            row(block="seo-url", owner="/landing"),
            row(block="seo-meta-description", owner="/seo page service-a-price", severity="urgent"),
        ])
        self.assertEqual(self.records(), [
            {"page": "service-a-price", "block": "seo-h1", "problem": "H1 не содержит запрос кластера `service-a-price`",
             "severity": "medium", "command": "/seo page service-a-price"},
            {"page": "service-a-price", "block": "seo-internal-links", "problem": "нет ссылки на обзорную", "severity": "low",
             "command": "/seo audit internal-links"},
        ])

    def test_each_line_is_one_object_with_the_five_keys_in_order_and_readable_text(self):
        self.audit(date=days_ago(3), rows=[row(block="seo-h1", problem="H1 без запроса \\| и кавычек", owner="/seo page service-a-price")])
        out = self.handoffs()
        self.assertEqual(out.count("\n"), 1)
        self.assertTrue(out.endswith("\n"))
        self.assertEqual(list(json.loads(out)), self.KEYS)
        self.assertIn('"problem": "H1 без запроса | и кавычек"', out)

    def test_order_is_page_slug_then_file_line(self):
        self.audit(page="b-page", date=days_ago(3), rows=[row(block="seo-url", owner="/seo page b-page")])
        self.audit(page="a-page", date=days_ago(4), rows=[
            row(block="seo-title", owner="/seo page a-page"), row(block="seo-h1", owner="/seo page a-page")])
        self.assertEqual([(r["page"], r["block"]) for r in self.records()],
                         [("a-page", "seo-title"), ("a-page", "seo-h1"), ("b-page", "seo-url")])

    def test_two_audits_with_the_same_command_both_hand_off(self):
        for page in ("a-page", "b-page"):
            self.audit(page=page, date=days_ago(3), rows=[row(block="seo-internal-links", owner="/seo audit internal-links")])
        self.assertEqual([(r["page"], r["command"]) for r in self.records()], [("a-page", "/seo audit internal-links"), ("b-page", "/seo audit internal-links")])

    def test_a_stale_audit_hands_its_findings_off(self):
        age = landing_status().AUDIT_MAX_AGE_DAYS + 1
        self.audit(page="by-date", date=days_ago(age), rows=[row(block="seo-h1", owner="/seo page by-date")])
        self.audit(page="by-commit", date=days_ago(3), rows=[row(block="seo-h1", owner="/seo page by-commit")])
        self.p.write("src/page.astro", "changed\n")
        self.p.commit()
        self.assertEqual([r["page"] for r in self.records()], ["by-commit", "by-date"])

    def test_an_audit_with_a_commit_level_violation_still_hands_off(self):
        self.audit(date=days_ago(3), sha="0123456789abcdef0123456789abcdef01234567", rows=[row(block="seo-h1", owner="/seo page service-a-price")])
        self.assertEqual(len(self.records()), 1)

    def test_an_audit_excluded_as_a_whole_hands_nothing_off(self):
        seo_row = row(block="seo-h1", owner="/seo page service-a-price")
        self.p.write(f"{AUDITS}no-date.md", audit_md(self.sha, date=None, rows=[seo_row], page="no-date"))
        self.p.write(f"{AUDITS}Bad_Name.md", audit_md(self.sha, rows=[seo_row]))
        self.p.write(f"{AUDITS}short-sha.md", audit_md(self.sha[:7], rows=[seo_row], page="short-sha"))
        self.assertEqual(self.handoffs(), "")

    def test_no_findings_is_empty_stdout_and_code_zero(self):
        self.assertEqual(self.handoffs(), "")
        self.audit(date=days_ago(3), rows=[row(), row(block="speed")])
        self.audit(page="no-section", date=days_ago(3), rows=None)
        self.assertEqual(self.handoffs(), "")

    def test_handoffs_and_next_exclude_each_other(self):
        r = self.run_status("--handoffs", "--next")
        self.assertEqual(r.returncode, 2)
        self.assertEqual(r.stdout, "")

    def test_the_tree_is_unchanged_and_no_notes_or_warnings_are_printed(self):
        p = Project(self.tmp / "open", ignore_local=False)
        self.assertEqual(self.handoffs(root=p.path), "")
        self.audit(date=days_ago(3), rows=[row(block="seo-h1", owner="/seo page service-a-price")])
        before = self.p.state()
        self.assertEqual(len(self.handoffs().splitlines()), 1)
        self.assertEqual(self.p.state(), before)


class ContractSyncTest(unittest.TestCase):
    """The script may keep its own tables only while a test pins them to the contract."""

    def setUp(self):
        self.contract = CONTRACT.read_text(encoding="utf-8")
        self.ls = landing_status()

    def test_blocks_match_the_blocks_section_in_order_zone_and_text_mark(self):
        rows = table_cells(section(self.contract, "Blocks"))
        self.assertEqual([(b.slug, b.zone, b.text) for b in self.ls.BLOCKS],
                         [(r[0], r[1], r[2] == "текстовый") for r in rows])

    def test_sources_match_the_sources_section_in_order(self):
        rows = table_cells(section(self.contract, "Sources"))
        self.assertEqual(list(self.ls.SOURCES), [r[0] for r in rows])

    def test_owner_table_matches_the_boundary_section(self):
        rows = table_cells(section(self.contract, "Boundary"))
        rest = next(r[2] for r in rows if not r[0].startswith("seo-"))
        expected = {b.slug: next((r[2] for r in rows if r[0] == b.slug), rest) for b in self.ls.BLOCKS}
        self.assertEqual(self.ls.OWNER, expected)


if __name__ == "__main__":
    unittest.main()
