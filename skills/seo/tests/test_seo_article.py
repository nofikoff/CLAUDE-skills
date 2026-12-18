"""Tests for seo_article.py — run: python3 -m unittest discover -s ~/.claude/skills/seo/tests -v"""
import subprocess
import sys
import tempfile
import unicodedata
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "scripts" / "seo_article.py"
sys.path.insert(0, str(HERE))
import article_fixtures as fx  # noqa: E402
from test_seo_status import Project  # noqa: E402

BRIEF_REL = "docs/seo/briefs/smart-tv.md"
FIRST_LINE = f"smart-tv · ru · {fx.URL}"


def line_of(text, start):
    return next(n for n, l in enumerate(text.splitlines(), 1) if l.startswith(start))


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        fx.make_project(self.root)

    def tearDown(self):
        self._tmp.cleanup()

    def cli(self, *args, stdin=None, root=True):
        cmd = [sys.executable, str(SCRIPT), *args]
        if root:
            cmd += ["--root", str(self.root)]
        return subprocess.run(cmd, input=stdin, capture_output=True, text=True, cwd=self.root)

    def files(self):
        return sorted(str(p.relative_to(self.root)) for p in self.root.rglob("*") if p.is_file())

    def two_languages(self):
        two = fx.MAP_MD.replace("| main | service |", "| smart-tv | question | obzory | smart-tv | uk | /kak-smotret/x/ | planned |\n| main | service |")
        fx.write(self.root, "docs/seo/map.md", two)


class PageTest(Base):
    """The page argument is resolved the same way by every subcommand."""

    def test_page_missing_from_the_map_or_of_another_kind_stops_with_a_reason(self):
        for command in ("next", "check-brief"):
            with self.subTest(command=command):
                r = self.cli(command, "no-such")
                self.assertEqual((r.returncode, r.stdout), (2, ""))
                self.assertIn("no-such", r.stderr)
                self.assertIn("нет в карте", r.stderr)
                r = self.cli(command, "main")
                self.assertEqual((r.returncode, r.stdout), (2, ""))
                self.assertIn("service", r.stderr)
                r = self.cli(command, "expert")
                self.assertEqual(r.returncode, 2)

    def test_a_page_of_two_languages_needs_the_lang_option(self):
        self.two_languages()
        fx.write(self.root, BRIEF_REL, fx.brief_md())
        for command in ("next", "check-brief"):
            with self.subTest(command=command):
                r = self.cli(command, "smart-tv")
                self.assertEqual((r.returncode, r.stdout), (2, ""))
                self.assertIn("--lang", r.stderr)
                self.assertIn("ru", r.stderr)
                self.assertIn("uk", r.stderr)
        self.assertEqual(self.cli("next", "smart-tv", "--lang", "ru").returncode, 0)
        r = self.cli("next", "smart-tv", "--lang", "de")
        self.assertEqual(r.returncode, 2)
        self.assertIn("de", r.stderr)

    def test_no_map_names_the_mode_to_run_first(self):
        (self.root / "docs/seo/map.md").unlink()
        for command in ("next", "check-brief"):
            r = self.cli(command, "smart-tv")
            self.assertEqual(r.returncode, 2)
            self.assertIn("`map`", r.stderr)

    def test_a_root_that_is_not_a_directory_is_a_usage_error(self):
        r = self.cli("next", "smart-tv", "--root", str(self.root / "nope"), root=False)
        self.assertEqual(r.returncode, 2)


class NextTest(Base):
    def next(self, today=fx.TODAY):
        r = self.cli("next", "smart-tv", "--today", today)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.splitlines()

    def test_a_page_without_a_brief_is_at_the_brief_step(self):
        before = self.files()
        self.assertEqual(self.next(), [f"{FIRST_LINE} — шаг brief", "  brief: нет · черновик: нет · карта: planned"])
        self.assertEqual(self.files(), before)

    def test_a_brief_with_a_required_block_unanswered_is_at_the_interview_step(self):
        fx.write(self.root, BRIEF_REL, fx.brief_md())
        self.assertEqual(self.next(), [
            f"{FIRST_LINE} — шаг interview",
            f"  brief: {BRIEF_REL}, 2026-11-04 (0 дн.)",
            "  интервью: 0 из 1 обязательных блоков отвечено · утверждений confirmed: 0 · черновик: нет · карта: planned"])

    def test_answers_and_a_confirmed_claim_make_the_draft_step(self):
        fx.write(self.root, BRIEF_REL, fx.brief_md(answered=True, claims=True))
        lines = self.next("2026-11-06")
        self.assertEqual(lines[0], f"{FIRST_LINE} — шаг draft")
        self.assertEqual(lines[1], f"  brief: {BRIEF_REL}, 2026-11-04 (2 дн.)")
        self.assertEqual(lines[2], "  интервью: 1 из 1 обязательных блоков отвечено · утверждений confirmed: 1 · черновик: нет · карта: planned")

    def test_a_stale_brief_adds_one_line_and_keeps_the_step(self):
        fx.write(self.root, BRIEF_REL, fx.brief_md(date="2026-07-01"))
        lines = self.next()
        self.assertEqual(lines[0], f"{FIRST_LINE} — шаг interview")
        self.assertEqual(lines[1], f"  brief: {BRIEF_REL}, 2026-07-01 (126 дн.)")
        self.assertEqual(lines[3:], ["  brief устарел (порог 90): обновить Queries и Serp"])

    def test_a_draft_file_is_the_integrate_step_even_without_a_brief(self):
        fx.write(self.root, f"docs/seo/drafts/{fx.DRAFT_NAME}", fx.draft_md())
        self.assertEqual(self.next(), [
            f"{FIRST_LINE} — шаг integrate",
            f"  brief: нет · черновик: docs/seo/drafts/{fx.DRAFT_NAME} · карта: planned"])

    def test_a_map_status_of_draft_without_a_file_waits_for_the_deploy(self):
        fx.write(self.root, "docs/seo/map.md", fx.MAP_MD.replace(f"| ru | {fx.URL} | planned |", f"| ru | {fx.URL} | draft |"))
        self.assertEqual(self.next(), [f"{FIRST_LINE} — шаг done", "  brief: нет · черновик: нет · карта: draft"])

    def test_a_draft_file_of_a_published_page_is_named_a_violation(self):
        fx.write(self.root, "docs/seo/map.md", fx.MAP_MD.replace(f"| ru | {fx.URL} | planned |", f"| ru | {fx.URL} | published |"))
        fx.write(self.root, f"docs/seo/drafts/{fx.DRAFT_NAME}", fx.draft_md())
        lines = self.next()
        self.assertEqual(lines[0], f"{FIRST_LINE} — шаг done")
        self.assertEqual(lines[-1], "  нарушение: черновик опубликованной страницы (вторая копия текста)")

    def test_the_output_passes_the_same_mask_as_every_other_command(self):
        fx.write(self.root, "docs/_local/seo/deny.txt", "smart-tv\n")
        r = self.cli("next", "smart-tv", "--today", fx.TODAY)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("smart-tv", r.stdout)
        self.assertEqual(r.stdout.splitlines()[0], "… · ru · /kak-smotret/…-lg-samsung/ — шаг brief")


class WorktreeNextTest(unittest.TestCase):
    """The files of a page may live in another working copy of the repository."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name).resolve()
        self.p = Project(self.tmp / "proj")
        fx.make_project(self.p.path)
        self.p.commit()
        self.second = self.tmp / "second"
        self.p.git("worktree", "add", "-q", "-b", "seo/article-smart-tv", str(self.second))

    def tearDown(self):
        self._tmp.cleanup()

    def next(self):
        cmd = [sys.executable, str(SCRIPT), "next", "smart-tv", "--root", str(self.p.path), "--today", fx.TODAY]
        return subprocess.run(cmd, capture_output=True, text=True, cwd=self.p.path)

    def test_the_status_of_a_page_waiting_for_the_deploy_is_read_in_the_copy_that_holds_its_brief(self):
        # The procedure sets `draft` and moves the draft into the content directory in its own copy; the project root still says `planned`.
        fx.write(self.second, BRIEF_REL, fx.brief_md(answered=True, claims=True))
        fx.write(self.second, "docs/seo/map.md", fx.MAP_MD.replace(f"| ru | {fx.URL} | planned |", f"| ru | {fx.URL} | draft |"))
        r = self.next()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.splitlines(), [
            f"{FIRST_LINE} — шаг done",
            f"  brief: {BRIEF_REL}, 2026-11-04 (0 дн.) · рабочая копия: {self.second}",
            "  интервью: 1 из 1 обязательных блоков отвечено · утверждений confirmed: 1 · черновик: нет · карта: draft"])
        own = subprocess.run([sys.executable, str(SCRIPT), "next", "smart-tv", "--root", str(self.second), "--today", fx.TODAY],
                             capture_output=True, text=True, cwd=self.second)
        self.assertEqual(own.stdout.splitlines()[0], f"{FIRST_LINE} — шаг done")

    def test_a_brief_of_the_second_copy_is_found_and_the_copy_named(self):
        fx.write(self.second, BRIEF_REL, fx.brief_md())
        r = self.next()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.splitlines(), [
            f"{FIRST_LINE} — шаг interview",
            f"  brief: {BRIEF_REL}, 2026-11-04 (0 дн.) · рабочая копия: {self.second}",
            "  интервью: 0 из 1 обязательных блоков отвечено · утверждений confirmed: 0 · черновик: нет · карта: planned"])

    def test_a_copy_inside_the_project_is_named_by_its_relative_path(self):
        inside = self.p.path / ".claude/worktrees/seo-article-smart-tv"
        self.p.git("worktree", "add", "-q", "-b", "seo/inside", str(inside))
        self.p.git("worktree", "remove", "--force", str(self.second))
        fx.write(inside, BRIEF_REL, fx.brief_md())
        self.assertIn(f"· рабочая копия: .claude/worktrees/seo-article-smart-tv", self.next().stdout.splitlines()[1])

    def test_a_draft_of_the_second_copy_is_found_too(self):
        fx.write(self.second, f"docs/seo/drafts/{fx.DRAFT_NAME}", fx.draft_md())
        lines = self.next().stdout.splitlines()
        self.assertEqual(lines[0], f"{FIRST_LINE} — шаг integrate")
        self.assertEqual(lines[1], f"  brief: нет · черновик: docs/seo/drafts/{fx.DRAFT_NAME} (рабочая копия: {self.second}) · карта: planned")

    def test_check_draft_reads_the_brief_and_the_draft_of_the_second_copy(self):
        fx.write(self.second, BRIEF_REL, fx.brief_md(answered=True, claims=True))
        fx.write(self.second, DRAFT_REL, fx.draft_md())
        cmd = [sys.executable, str(SCRIPT), "check-draft", "smart-tv", "--root", str(self.p.path), "--today", fx.TODAY]
        r = subprocess.run(cmd, capture_output=True, text=True, cwd=self.p.path)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, SUMMARY_DRAFT + "\n", ""))

    def test_the_images_of_a_draft_are_looked_up_in_the_copy_the_draft_lives_in(self):
        brief, draft = with_image()
        fx.write(self.second, BRIEF_REL, brief)
        fx.write(self.second, DRAFT_REL, draft)
        fx.write(self.second, "public" + IMG, fx.webp())
        cmd = [sys.executable, str(SCRIPT), "check-draft", "smart-tv", "--root", str(self.p.path), "--today", fx.TODAY]
        r = subprocess.run(cmd, capture_output=True, text=True, cwd=self.p.path)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, SUMMARY_DRAFT + "\n", ""))

    def test_the_same_page_in_two_copies_exits_one_and_names_both(self):
        fx.write(self.p.path, BRIEF_REL, fx.brief_md())
        fx.write(self.second, BRIEF_REL, fx.brief_md())
        r = self.next()
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout.splitlines(), [f"{BRIEF_REL}:0 brief — в 2 рабочих копиях: {self.p.path}, {self.second}"])


DRAFT_REL = f"docs/seo/drafts/{fx.DRAFT_NAME}"
IMG = "/images/smart-tv/lg-menu.webp"


def with_image(brief=None, draft=None):
    """The brief and the draft of the fixture with one author's screenshot in the substance: a row of Images and an <img>."""
    brief = fx.brief_md(answered=True, claims=True) if brief is None else brief
    draft = fx.draft_md() if draft is None else draft
    where = "### Если приложения нет в каталоге\n\n"
    return brief + fx.image_row(file=IMG), draft.replace(where, f'{where}<img src="{IMG}" alt="Меню LG">\n\n')


PARAGRAPH = ("Приложение ставится из файла на флешке: файл копируется на накопитель, накопитель вставляется в телевизор, "
             "а установка запускается из меню.")
SUMMARY_DRAFT = "вопросов: 3, связей: 2, источников: 1"


class CheckDraftTest(Base):
    def setUp(self):
        super().setUp()
        fx.write(self.root, BRIEF_REL, fx.brief_md(answered=True, claims=True))
        fx.write(self.root, DRAFT_REL, fx.draft_md())

    def check(self, *args, stdin=None):
        return self.cli("check-draft", "smart-tv", *args, "--today", fx.TODAY, stdin=stdin)

    def test_a_clean_draft_prints_the_summary_and_exits_zero(self):
        r = self.check()
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, SUMMARY_DRAFT + "\n", ""))

    def test_the_query_string_of_a_source_address_is_not_a_finding(self):
        fx.write(self.root, BRIEF_REL, fx.brief_md(answered=True, claims=True).replace(fx.CLAIM_URL, fx.EUR_LEX))
        fx.write(self.root, DRAFT_REL, fx.draft_md().replace('href="https://example.org/lg-content-store"', f'href="{fx.EUR_LEX}"'))
        r = self.check()
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, SUMMARY_DRAFT + "\n", ""))

    def test_a_finding_is_a_line_of_label_line_field_reason(self):
        text = fx.draft_md().replace("Все ссылки проверены 4 ноября 2026 года.\n\n", "")
        fx.write(self.root, DRAFT_REL, text)
        r = self.check()
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout.splitlines(), [
            SUMMARY_DRAFT, f"{DRAFT_REL}:{line_of(text, '## Ссылки')} bibliography — нет строки с датой проверки над списком"])

    def test_findings_are_sorted_by_line(self):
        text = fx.draft_md().replace("Все ссылки проверены 4 ноября 2026 года.\n\n", "").replace("slug: smart-tv-lg-samsung", "slug: other")
        fx.write(self.root, DRAFT_REL, text)
        lines = self.check().stdout.splitlines()[1:]
        self.assertEqual([l.split(" ", 1)[0] for l in lines], [f"{DRAFT_REL}:4", f"{DRAFT_REL}:{line_of(text, '## Ссылки')}"])

    def test_no_brief_means_the_brief_step_first(self):
        (self.root / BRIEF_REL).unlink()
        r = self.check()
        self.assertEqual((r.returncode, r.stdout), (2, ""))
        self.assertIn("сначала шаг brief", r.stderr)
        self.assertIn(BRIEF_REL, r.stderr)

    def test_no_draft_file_is_a_missing_input(self):
        (self.root / DRAFT_REL).unlink()
        r = self.check()
        self.assertEqual((r.returncode, r.stdout), (2, ""))
        self.assertIn(DRAFT_REL, r.stderr)

    def test_a_draft_from_stdin_is_labelled_and_the_file_is_left_alone(self):
        before = (self.root / DRAFT_REL).read_bytes()
        spoiled = fx.draft_md().replace("Все ссылки проверены 4 ноября 2026 года.\n\n", "")
        r = self.check("-", stdin=spoiled)
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout.splitlines()[1], f"черновик:{line_of(spoiled, '## Ссылки')} bibliography — нет строки с датой проверки над списком")
        self.assertEqual((self.root / DRAFT_REL).read_bytes(), before)
        clean = self.check("-", stdin=fx.draft_md())
        self.assertEqual((clean.returncode, clean.stdout), (0, SUMMARY_DRAFT + "\n"))

    def test_a_named_file_is_read_from_the_project_root(self):
        (self.root / DRAFT_REL).unlink()
        fx.write(self.root, "docs/seo/drafts/copy.md", fx.draft_md())
        r = self.check("docs/seo/drafts/copy.md")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout.splitlines()[1], f"docs/seo/drafts/copy.md:4 slug — не равен имени файла (copy.md)")
        self.assertEqual(self.check("docs/seo/drafts/none.md").returncode, 2)

    def test_the_content_directory_is_compared_only_when_asked(self):
        fx.write(self.root, f"src/content/articles/{fx.DRAFT_NAME}", fx.draft_md())
        self.assertEqual(self.check().returncode, 0)
        r = self.check("--against", "src/content/articles")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout.splitlines()[1], f"{DRAFT_REL}:0 name — вторая копия текста: src/content/articles/{fx.DRAFT_NAME}")

    def test_md_and_mdx_files_of_the_directory_and_other_drafts_are_compared_for_repeats(self):
        page = "---\ntitle: Другая\ndescription: Другое описание.\nslug: other\n---\n\nВступление.\n\n## Частые вопросы\n\n" + PARAGRAPH + "\n"
        line = line_of(fx.draft_md(), "Приложение ставится из файла на флешке")
        theirs = line_of(page, "Приложение ставится")
        fx.write(self.root, "src/content/articles/other.mdx", page)
        fx.write(self.root, "src/content/articles/notes.txt", PARAGRAPH)
        r = self.check("--against", "src/content/articles")
        self.assertEqual(r.stdout.splitlines()[1:], [f"{DRAFT_REL}:{line} paragraph — повторяет абзац src/content/articles/other.mdx:{theirs}"])
        (self.root / "src/content/articles/other.mdx").unlink()
        fx.write(self.root, "docs/seo/drafts/other.md", page)
        r = self.check()
        self.assertEqual(r.stdout.splitlines()[1:], [f"{DRAFT_REL}:{line} paragraph — повторяет абзац docs/seo/drafts/other.md:{theirs}"])

    def test_the_draft_of_the_page_on_disk_is_not_a_copy_of_the_draft_from_stdin(self):
        r = self.check("-", stdin=fx.draft_md())
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_against_must_be_a_directory(self):
        r = self.check("--against", "src/none")
        self.assertEqual(r.returncode, 2)
        self.assertIn("src/none", r.stderr)

    def test_images_are_looked_up_from_the_root_and_the_static_directory(self):
        brief, draft = with_image()
        fx.write(self.root, BRIEF_REL, brief)
        fx.write(self.root, DRAFT_REL, draft)
        line = line_of(draft, "<img")
        r = self.check()
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]), (1, [f"{DRAFT_REL}:{line} images — файла нет ни от корня проекта, ни от public/"]))
        fx.write(self.root, "static" + IMG, fx.webp())
        self.assertEqual(self.check("--static", "static").returncode, 0)
        r = self.check()
        self.assertEqual(r.stdout.splitlines()[1:], [f"{DRAFT_REL}:{line} images — файла нет ни от корня проекта, ни от public/"])

    def test_a_relative_image_address_of_the_frontmatter_is_looked_up_from_the_content_directory(self):
        src = "../../assets/x.png"
        brief = fx.brief_md(answered=True, claims=True) + fx.image_row(file=src)
        draft = fx.draft_md().replace("kind: guide\n", f'kind: guide\nscreens:\n  - src: {src}\n    alt: "Меню LG"\n')
        fx.write(self.root, BRIEF_REL, brief)
        fx.write(self.root, DRAFT_REL, draft)
        fx.write(self.root, "src/assets/x.png", fx.png())
        fx.write(self.root, "src/content/articles/other.md", "---\ntitle: Другая\ndescription: Другое.\nslug: other\n---\n\nВступление.\n")
        line = line_of(draft, "  - src:")
        r = self.check()
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]), (1, [f"{DRAFT_REL}:{line} images — файла нет ни от корня проекта, ни от public/"]))
        r = self.check("--against", "src/content/articles")
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, SUMMARY_DRAFT + "\n", ""))
        self.assertEqual(self.check("-", "--against", "src/content/articles", stdin=draft).returncode, 0)
        fx.write(self.root, "src/assets/x.png", fx.png(exif=True))
        r = self.check("--against", "src/content/articles")
        self.assertEqual(r.stdout.splitlines()[1:], [f"{DRAFT_REL}:{line} images — в файле блок метаданных EXIF: удалить до записи"])

    def test_a_metadata_block_in_an_image_is_a_finding_of_the_line_of_the_image(self):
        brief, draft = with_image()
        fx.write(self.root, BRIEF_REL, brief)
        fx.write(self.root, DRAFT_REL, draft)
        fx.write(self.root, "public" + IMG, fx.webp())
        self.assertEqual(self.check().returncode, 0)
        fx.write(self.root, "public" + IMG, fx.webp(exif=True))
        r = self.check()
        self.assertEqual(r.stdout.splitlines()[1:], [f"{DRAFT_REL}:{line_of(draft, '<img')} images — в файле блок метаданных EXIF: удалить до записи"])

    def test_static_must_be_a_directory_when_given(self):
        r = self.check("--static", "nope")
        self.assertEqual((r.returncode, r.stdout), (2, ""))
        self.assertIn("--static", r.stderr)
        self.assertIn("nope", r.stderr)

    def test_a_draft_from_stdin_has_its_images_looked_up_in_the_root_of_the_run(self):
        brief, draft = with_image()
        fx.write(self.root, BRIEF_REL, brief)
        fx.write(self.root, "public" + IMG, fx.webp())
        self.assertEqual(self.check("-", stdin=draft).returncode, 0)
        (self.root / "public" / IMG.lstrip("/")).unlink()
        r = self.check("-", stdin=draft)
        self.assertEqual(r.stdout.splitlines()[1], f"черновик:{line_of(draft, '<img')} images — файла нет ни от корня проекта, ни от public/")

    def test_a_missing_deny_file_is_a_finding_of_the_whole_file(self):
        (self.root / "docs/_local/seo/deny.txt").unlink()
        r = self.check()
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]), (1, [f"{DRAFT_REL}:0 deny.txt — нет файла запретных строк"]))

    def test_the_output_never_holds_a_forbidden_string(self):
        fx.write(self.root, "docs/_local/seo/deny.txt", "Иванов\n")
        fx.write(self.root, DRAFT_REL, fx.draft_md().replace("зависит от каталога телевизора.", "зависит от каталога телевизора. Иванову."))
        r = self.check()
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("Иванов", r.stdout + r.stderr)
        self.assertIn("строка из deny.txt: …", r.stdout)

    def test_a_forbidden_string_in_an_item_id_or_a_footnote_anchor_is_masked_in_the_findings_about_them(self):
        fx.write(self.root, "docs/_local/seo/deny.txt", "ivanov\n")
        text = (fx.draft_md().replace('<a href="#ist-1">[1]</a>', '<a href="#ivanov-src">[1]</a>').replace('id="ist-1"', 'id="ivanov-1"')
                .replace('href="https://example.org/lg-content-store"', 'href="https://example.org/other"'))
        fx.write(self.root, DRAFT_REL, text)
        r = self.check()
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("ivanov", (r.stdout + r.stderr).lower())
        for reason in ("сноска на …-src без пункта", "пункт …-1 не процитирован", "адрес пункта …-1 не из утверждений confirmed"):
            self.assertIn(reason, r.stdout)

    def test_a_forbidden_string_in_a_file_name_is_masked_in_the_label_the_reason_and_the_stop_message(self):
        fx.write(self.root, "docs/_local/seo/deny.txt", "ivanov\n")
        (self.root / DRAFT_REL).unlink()
        fx.write(self.root, "docs/seo/drafts/ivanov-copy.md", fx.draft_md())
        r = self.check("docs/seo/drafts/ivanov-copy.md")
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("ivanov", (r.stdout + r.stderr).lower())
        self.assertIn("docs/seo/drafts/…-copy.md:4 slug — не равен имени файла (…-copy.md)", r.stdout)
        r = self.check("docs/seo/drafts/ivanov-none.md")
        self.assertEqual((r.returncode, r.stdout, r.stderr), (2, "", "нет docs/seo/drafts/…-none.md\n"))

    def test_a_forbidden_string_in_the_name_of_a_compared_page_is_masked(self):
        fx.write(self.root, "docs/_local/seo/deny.txt", "ivanov\n")
        page = "---\ntitle: Другая\ndescription: Другое описание.\nslug: other\n---\n\nВступление.\n\n## Частые вопросы\n\n" + PARAGRAPH + "\n"
        fx.write(self.root, "src/content/articles/ru/ivanov-other.mdx", page)
        r = self.check("--against", "src/content/articles")
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("ivanov", (r.stdout + r.stderr).lower())
        self.assertIn("paragraph — повторяет абзац src/content/articles/ru/…-other.mdx:", r.stdout)

    def test_the_content_directory_is_read_with_its_nested_folders(self):
        page = "---\ntitle: Другая\ndescription: Другое описание.\nslug: other\n---\n\nВступление.\n\n## Частые вопросы\n\n" + PARAGRAPH + "\n"
        fx.write(self.root, "src/content/articles/ru/deep/other.md", page)
        line, theirs = line_of(fx.draft_md(), "Приложение ставится из файла на флешке"), line_of(page, "Приложение ставится")
        r = self.check("--against", "src/content/articles")
        self.assertEqual(r.stdout.splitlines()[1:],
                         [f"{DRAFT_REL}:{line} paragraph — повторяет абзац src/content/articles/ru/deep/other.md:{theirs}"])

    def test_a_page_that_cannot_be_read_is_a_finding_and_the_check_goes_on(self):
        page = "---\ntitle: Другая\ndescription: Другое описание.\nslug: other\n---\n\nВступление.\n\n## Частые вопросы\n\n" + PARAGRAPH + "\n"
        fx.write(self.root, "src/content/articles/ru/other.md", page)
        fx.write(self.root, "src/content/articles/uk/broken.md", b"\xff\xfe\x00 not utf-8")
        fx.write(self.root, "docs/seo/drafts/broken.md", b"\xff\xfe\x00 not utf-8")
        line, theirs = line_of(fx.draft_md(), "Приложение ставится из файла на флешке"), line_of(page, "Приложение ставится")
        r = self.check("--against", "src/content/articles")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout.splitlines()[1:], [
            f"{DRAFT_REL}:0 compare — нечитаем docs/seo/drafts/broken.md: не UTF-8",
            f"{DRAFT_REL}:0 compare — нечитаем src/content/articles/uk/broken.md: не UTF-8",
            f"{DRAFT_REL}:{line} paragraph — повторяет абзац src/content/articles/ru/other.md:{theirs}"])

    def test_the_redirect_directory_is_an_option_and_go_is_the_default(self):
        r = self.check("--redirect-prefix", "/obzory/")
        self.assertEqual((r.returncode, r.stdout.splitlines()), (1, ["вопросов: 3, связей: 1, источников: 1",
                                                                      f"{DRAFT_REL}:0 links — связь smart-tv → obzory без ссылки в тексте"]))
        self.assertEqual(self.check("--redirect-prefix", "/go/").returncode, 0)

    def test_a_dotted_date_with_a_number_after_it_and_an_ip_address_are_not_phones(self):
        clean = fx.draft_md().replace("зависит от каталога телевизора.",
                                      "зависит от каталога телевизора. Проверено 04.11.2026 10 сервисов, DNS 176.103.130.130 и 192.168.1.100.")
        fx.write(self.root, DRAFT_REL, clean)
        r = self.check()
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, SUMMARY_DRAFT + "\n", ""))
        fx.write(self.root, DRAFT_REL, clean.replace("192.168.1.100.", "192.168.1.100, тел. 01.23.45.67.89."))
        r = self.check()
        self.assertEqual(r.returncode, 1)
        self.assertIn("personal — email, телефон или query-строка со значением: …", r.stdout)

    def test_an_entry_of_deny_txt_with_a_comment_after_it_still_finds_the_name(self):
        fx.write(self.root, "docs/_local/seo/deny.txt", "Иванов  # настоящее имя\n")
        fx.write(self.root, DRAFT_REL,fx.draft_md().replace("зависит от каталога телевизора.", "зависит от каталога телевизора. Иванову."))
        r = self.check()
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]), (1, [f"{DRAFT_REL}:{line_of(fx.draft_md(), 'Русское телевидение')} deny.txt — строка из deny.txt: …"]))


class CheckBriefTest(Base):
    SUMMARY = "вопросов: 3, связей: 2, утверждений: 0 (confirmed: 0)"

    def test_a_clean_brief_prints_the_summary_and_exits_zero(self):
        fx.write(self.root, BRIEF_REL, fx.brief_md())
        r = self.cli("check-brief", "smart-tv", "--today", fx.TODAY)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, self.SUMMARY + "\n", ""))

    def test_the_summary_counts_claims_and_confirmed_ones(self):
        fx.write(self.root, BRIEF_REL, fx.brief_md(answered=True, claims=True))
        r = self.cli("check-brief", "smart-tv", "--today", fx.TODAY)
        self.assertEqual((r.returncode, r.stdout), (0, "вопросов: 3, связей: 2, утверждений: 1 (confirmed: 1)\n"))

    def test_the_query_string_of_a_source_address_is_not_a_finding(self):
        fx.write(self.root, BRIEF_REL, fx.brief_md(answered=True, claims=True).replace(fx.CLAIM_URL, fx.EUR_LEX))
        r = self.cli("check-brief", "smart-tv", "--today", fx.TODAY)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "вопросов: 3, связей: 2, утверждений: 1 (confirmed: 1)\n", ""))

    def test_a_picture_of_a_kind_outside_the_three_is_a_finding_of_the_plan(self):
        text = fx.brief_md() + fx.image_row(kind="photo")
        fx.write(self.root, BRIEF_REL, text)
        r = self.cli("check-brief", "smart-tv", "--today", fx.TODAY)
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout.splitlines()[1:], [f"{BRIEF_REL}:{len(text.splitlines())} kind — не evidence, diagram или illustration"])

    def test_a_plan_of_pictures_whose_files_are_not_sent_yet_is_clean(self):
        fx.write(self.root, BRIEF_REL, fx.brief_md() + fx.image_row(file="", alt="", source=""))
        r = self.cli("check-brief", "smart-tv", "--today", fx.TODAY)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, self.SUMMARY + "\n", ""))

    def test_a_finding_is_a_line_of_label_line_field_reason(self):
        text = fx.brief_md().replace("| main | русское тв за границей | ru |\n", "")
        fx.write(self.root, BRIEF_REL, text)
        r = self.cli("check-brief", "smart-tv", "--today", fx.TODAY)
        header = line_of(text, "| to | anchor")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout.splitlines(), ["вопросов: 3, связей: 1, утверждений: 0 (confirmed: 0)",
                                                 f"{BRIEF_REL}:{header} Links — нет связи карты smart-tv → main"])

    def test_findings_are_sorted_by_line(self):
        text = fx.brief_md().replace("| obzory | обзоры | ru |", "| obzory | обзор | ru |").replace(
            "**Date:** 2026-11-04", "**Date:** 2026-11-09")
        fx.write(self.root, BRIEF_REL, text)
        out = self.cli("check-brief", "smart-tv", "--today", fx.TODAY).stdout.splitlines()[1:]
        self.assertEqual([l.split(" ", 1)[0] for l in out], [f"{BRIEF_REL}:3", f"{BRIEF_REL}:{line_of(text, '| obzory | обзор')}"])

    def test_a_missing_deny_file_is_a_finding_of_the_whole_file(self):
        fx.write(self.root, BRIEF_REL, fx.brief_md())
        (self.root / "docs/_local/seo/deny.txt").unlink()
        r = self.cli("check-brief", "smart-tv", "--today", fx.TODAY)
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout.splitlines()[1:], [f"{BRIEF_REL}:0 deny.txt — нет файла запретных строк"])

    def test_the_output_never_holds_a_forbidden_string(self):
        fx.write(self.root, "docs/_local/seo/deny.txt", "# the author\nИванов\n")
        fx.write(self.root, BRIEF_REL, fx.brief_md().replace("принцип V", "принцип V, письмо Иванову"))
        r = self.cli("check-brief", "smart-tv", "--today", fx.TODAY)
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("Иванов", r.stdout + r.stderr)
        self.assertIn("строка из deny.txt: …", r.stdout)

    def test_a_forbidden_string_in_the_name_of_the_checked_file_is_masked(self):
        fx.write(self.root, "docs/_local/seo/deny.txt", "ivanov\n")
        fx.write(self.root, "docs/seo/briefs/ivanov-copy.md", fx.brief_md())
        r = self.cli("check-brief", "smart-tv", "docs/seo/briefs/ivanov-copy.md", "--today", fx.TODAY)
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("ivanov", (r.stdout + r.stderr).lower())
        self.assertIn("docs/seo/briefs/…-copy.md:1 # Brief — не равен имени файла (…-copy.md)", r.stdout)

    def test_an_entry_of_deny_txt_with_a_comment_after_it_still_finds_the_name(self):
        fx.write(self.root, "docs/_local/seo/deny.txt", "Иванов  # настоящее имя\n")
        fx.write(self.root, BRIEF_REL, fx.brief_md().replace("принцип V", "принцип V, письмо Иванову"))
        r = self.cli("check-brief", "smart-tv", "--today", fx.TODAY)
        self.assertEqual(r.returncode, 1)
        self.assertIn("deny.txt — строка из deny.txt: …", r.stdout)

    def test_a_dotted_date_with_a_number_after_it_and_an_ip_address_are_not_phones(self):
        text = fx.brief_md().replace("принцип V", "принцип V, проверено 04.11.2026 10 сервисов, DNS 176.103.130.130 и 192.168.1.100")
        fx.write(self.root, BRIEF_REL, text)
        r = self.cli("check-brief", "smart-tv", "--today", fx.TODAY)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, self.SUMMARY + "\n", ""))
        fx.write(self.root, BRIEF_REL, text.replace("192.168.1.100", "192.168.1.100, тел. 01.23.45.67.89"))
        r = self.cli("check-brief", "smart-tv", "--today", fx.TODAY)
        self.assertEqual(r.returncode, 1)
        self.assertIn("personal — email, телефон или query-строка со значением: …", r.stdout)

    def test_a_draft_from_stdin_is_labelled_and_writes_nothing(self):
        before = self.files()
        r = self.cli("check-brief", "smart-tv", "-","--today", fx.TODAY, stdin=fx.brief_md().replace("| main | русское тв за границей | ru |\n", ""))
        self.assertEqual(r.returncode, 1)
        self.assertIn("черновик:", r.stdout.splitlines()[1])
        self.assertEqual(self.files(), before)
        clean = self.cli("check-brief", "smart-tv", "-", "--today", fx.TODAY, stdin=fx.brief_md())
        self.assertEqual((clean.returncode, clean.stdout), (0, self.SUMMARY + "\n"))
        self.assertEqual(self.files(), before)

    def test_a_named_file_is_read_from_the_project_root(self):
        fx.write(self.root, "docs/seo/briefs/draft-copy.md", fx.brief_md())
        r = self.cli("check-brief", "smart-tv", "docs/seo/briefs/draft-copy.md", "--today", fx.TODAY)
        self.assertEqual((r.returncode, r.stdout), (1, self.SUMMARY + "\ndocs/seo/briefs/draft-copy.md:1 # Brief — не равен имени файла (draft-copy.md)\n"))

    def test_no_brief_file_is_a_missing_input(self):
        r = self.cli("check-brief", "smart-tv")
        self.assertEqual((r.returncode, r.stdout), (2, ""))
        self.assertIn(BRIEF_REL, r.stderr)

    def test_no_core_is_a_missing_input_naming_the_mode(self):
        fx.write(self.root, BRIEF_REL, fx.brief_md())
        (self.root / "docs/seo/core.csv").unlink()
        r = self.cli("check-brief", "smart-tv")
        self.assertEqual(r.returncode, 2)
        self.assertIn("`core`", r.stderr)

    def test_a_brief_missing_a_section_still_prints_the_summary_and_the_finding(self):
        fx.write(self.root, BRIEF_REL, fx.brief_md().replace("## Genre", "## Style"))
        r = self.cli("check-brief", "smart-tv", "--today", fx.TODAY)
        self.assertEqual(r.returncode, 1)
        self.assertIn(f"{BRIEF_REL}:0 ## Genre — нет раздела", r.stdout)

    def test_a_bad_today_is_a_usage_error(self):
        r = self.cli("check-brief", "smart-tv", "--today", "yesterday")
        self.assertEqual(r.returncode, 2)


# What the procedure feeds before a commit: the staged diff, the message and the branch name, in one stream.
SCAN_DIFF = [
    "diff --git a/docs/seo/briefs/smart-tv.md b/docs/seo/briefs/smart-tv.md",
    "index 1111111..2222222 100644",
    "--- a/docs/seo/briefs/smart-tv.md",
    "+++ b/docs/seo/briefs/smart-tv.md",
    "@@ -1,2 +1,4 @@",
    "+**Date:** 2026-11-04",
    f"+| {fx.SNAPSHOT} | usa | 2026-11-03 |",
]
SCAN_MESSAGE = ["feat(seo): add the brief of smart-tv", "", "The page is planned."]
SCAN_BRANCH = ["seo/article-smart-tv"]


def scan_text(diff=SCAN_DIFF, message=SCAN_MESSAGE, branch=SCAN_BRANCH):
    return "\n".join([*diff, *message, *branch]) + "\n"


class ScanTest(Base):
    def scan(self, text, *args):
        return self.cli("scan", *args, stdin=text)

    def test_a_clean_stream_prints_the_line_count_and_exits_zero(self):
        before = self.files()
        r = self.scan(scan_text(), "-")
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, f"строк: {len(SCAN_DIFF) + len(SCAN_MESSAGE) + len(SCAN_BRANCH)}\n", ""))
        self.assertEqual(self.files(), before)

    def test_a_stream_without_the_dash_is_read_from_stdin_too(self):
        self.assertEqual(self.scan(scan_text()).returncode, 0)

    def test_dates_and_snapshot_names_are_not_phone_numbers(self):
        self.assertIn(fx.SNAPSHOT, scan_text())
        self.assertEqual(self.scan(scan_text()).returncode, 0)

    def test_scan_needs_neither_a_page_nor_a_map(self):
        (self.root / "docs/seo/map.md").unlink()
        (self.root / "docs/seo/core.csv").unlink()
        self.assertEqual(self.scan(scan_text()).returncode, 0)

    def test_a_forbidden_string_email_and_phone_are_found_in_the_diff_the_message_and_the_branch(self):
        fx.write(self.root, "docs/_local/seo/deny.txt", "# the author\nИванов\n")
        text = scan_text(diff=[*SCAN_DIFF, "+письмо Иванову"], message=[*SCAN_MESSAGE, "Call +7 (999) 123-45-67"],
                         branch=["seo/article-ivan@example.com"])
        lines = text.splitlines()
        r = self.scan(text, "-")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout.splitlines(), [
            f"строк: {len(lines)}",
            f"stdin:{lines.index('+письмо Иванову') + 1} deny.txt — строка из deny.txt: …",
            f"stdin:{lines.index('Call +7 (999) 123-45-67') + 1} personal — email, телефон или query-строка со значением: …",
            f"stdin:{len(lines)} personal — email, телефон или query-строка со значением: …"])

    def test_an_entry_with_a_comment_after_it_still_stops_the_name(self):
        fx.write(self.root, "docs/_local/seo/deny.txt", "Иванов  # настоящее имя\n")
        r = self.scan("письмо Иванову\n", "-")
        self.assertEqual((r.returncode, r.stdout.splitlines()), (1, ["строк: 1", "stdin:1 deny.txt — строка из deny.txt: …"]))

    def test_the_unicode_form_of_the_name_does_not_matter(self):
        def decomposed(text):
            self.assertNotEqual(unicodedata.normalize("NFD", text), text)
            return unicodedata.normalize("NFD", text)
        for entry, text in ((decomposed("Фёдоров"), "автор Фёдоров"), ("Фёдоров", decomposed("автор Фёдоров")), (decomposed("Йорк"), "письмо Йорку")):
            with self.subTest(entry=entry, text=text):
                fx.write(self.root, "docs/_local/seo/deny.txt", entry + "\n")
                r = self.scan(text + "\n", "-")
                self.assertEqual((r.returncode, r.stdout.splitlines()), (1, ["строк: 1", "stdin:1 deny.txt — строка из deny.txt: …"]))

    def test_a_phone_written_with_dots_a_slash_or_a_date_like_group_is_found(self):
        for number in ("тел. 01.23.45.67.89", "тел. +33 1.23.45.67.89", "моб. 0171/1234567", "тел. 8-4012-12-34-56"):
            with self.subTest(number=number):
                text = scan_text(message=[*SCAN_MESSAGE, number])
                self.assertEqual(self.scan(text).stdout.splitlines()[1:],
                                 [f"stdin:{len(SCAN_DIFF) + len(SCAN_MESSAGE) + 1} personal — email, телефон или query-строка со значением: …"])

    def test_a_dotted_date_with_a_number_after_it_and_an_ip_address_are_not_phones(self):
        for line in ("Проверено 04.11.2026 10 сервисов", "04.11.2026 10:30", "DNS 176.103.130.130", "192.168.1.100", "DNS 83.220.169.155"):
            with self.subTest(line=line):
                text = scan_text(message=[*SCAN_MESSAGE, line])
                r = self.scan(text)
                self.assertEqual((r.returncode, r.stdout, r.stderr), (0, f"строк: {len(text.splitlines())}\n", ""))
        text = scan_text(message=[*SCAN_MESSAGE, "DNS 176.103.130.130, тел. 01.23.45.67.89"])
        self.assertEqual(self.scan(text).stdout.splitlines()[1:],
                         [f"stdin:{len(SCAN_DIFF) + len(SCAN_MESSAGE) + 1} personal — email, телефон или query-строка со значением: …"])

    def test_the_address_of_a_claim_of_a_brief_of_the_project_may_carry_a_query_string(self):
        row = f"+| c1 | текст | «цитата» | {fx.EUR_LEX} | | confirmed | 2026-11-04 | webfetch | no |"
        text = scan_text(diff=[*SCAN_DIFF, row])
        self.assertEqual(self.scan(text).returncode, 1)  # no brief names the address: a query string like any other
        fx.write(self.root, BRIEF_REL, fx.brief_md(answered=True, claims=True).replace(fx.CLAIM_URL, fx.EUR_LEX))
        r = self.scan(text)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, f"строк: {len(text.splitlines())}\n", ""))
        other = scan_text(diff=[*SCAN_DIFF, row, "+см. https://example.org/a?id=5"])
        self.assertEqual(self.scan(other).stdout.splitlines()[1:], [f"stdin:{len(SCAN_DIFF) + 2} personal — email, телефон или query-строка со значением: …"])

    def test_a_number_of_a_messenger_link_or_of_a_branch_is_a_phone_and_the_ids_of_sources_are_not(self):
        fx.write(self.root, BRIEF_REL, fx.brief_md(answered=True, claims=True).replace(fx.CLAIM_URL, fx.EUR_LEX))
        row = f"+| c1 | текст | «цитата» | {fx.EUR_LEX} | | confirmed | 2026-11-04 | webfetch | no |"
        clean = scan_text(diff=[*SCAN_DIFF, row, "+см. arxiv.org/abs/2311.09735", "index abc1234..def5678 100644"])
        self.assertEqual(self.scan(clean).returncode, 0)
        for line in ("https://wa.me/79991234567", "https://api.whatsapp.com/send/?phone=79991234567"):
            with self.subTest(line=line):
                text = scan_text(message=[*SCAN_MESSAGE, line])
                self.assertEqual(self.scan(text).stdout.splitlines()[1:],
                                 [f"stdin:{len(SCAN_DIFF) + len(SCAN_MESSAGE) + 1} personal — email, телефон или query-строка со значением: …"])
        text = scan_text(branch=["seo/article-79991234567"])
        self.assertEqual(self.scan(text).stdout.splitlines()[1:], [f"stdin:{len(text.splitlines())} personal — email, телефон или query-строка со значением: …"])

    def test_a_brief_that_does_not_parse_leaves_the_scan_as_it_was(self):
        fx.write(self.root, BRIEF_REL, "не brief\n")
        self.assertEqual(self.scan(scan_text()).returncode, 0)
        self.assertEqual(self.scan(scan_text(message=[*SCAN_MESSAGE, "ivan@example.com"])).returncode, 1)

    def test_the_output_never_holds_what_was_found(self):
        fx.write(self.root, "docs/_local/seo/deny.txt", "Иванов\n")
        r = self.scan(scan_text(message=["Иванов, +7 (999) 123-45-67, ivan@example.com"]))
        self.assertEqual(r.returncode, 1)
        for secret in ("Иванов", "999", "123-45-67", "ivan@example.com"):
            self.assertNotIn(secret, r.stdout + r.stderr)

    def test_a_missing_deny_file_is_a_finding_of_the_whole_stream(self):
        (self.root / "docs/_local/seo/deny.txt").unlink()
        r = self.scan(scan_text())
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]), (1, ["stdin:0 deny.txt — нет файла запретных строк"]))

    def test_an_empty_stream_is_a_missing_input_not_a_clean_one(self):
        for text in ("", "\n\n"):
            with self.subTest(text=text):
                r = self.scan(text)
                self.assertEqual((r.returncode, r.stdout), (2, ""))
                self.assertIn("пустой ввод", r.stderr)

    def test_a_named_file_is_read_from_the_project_root_and_labelled_by_its_path(self):
        fx.write(self.root, "docs/_local/seo/deny.txt", "Иванов\n")
        fx.write(self.root, "notes/msg.txt", scan_text(message=["Иванов"]))
        r = self.cli("scan", "notes/msg.txt")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout.splitlines()[1], f"notes/msg.txt:{len(SCAN_DIFF) + 1} deny.txt — строка из deny.txt: …")
        r = self.cli("scan", "notes/none.txt")
        self.assertEqual((r.returncode, r.stdout), (2, ""))
        self.assertIn("notes/none.txt", r.stderr)

    def test_bytes_that_are_not_utf8_are_still_scanned(self):
        fx.write(self.root, "docs/_local/seo/deny.txt", "Иванов\n")
        cmd = [sys.executable, str(SCRIPT), "scan", "-", "--root", str(self.root)]
        r = subprocess.run(cmd, input=b"\xff\xfe diff\n" + "Иванов\n".encode(), capture_output=True, cwd=self.root)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("stdin:2 deny.txt".encode(), r.stdout)

    def test_a_root_that_is_not_a_directory_is_a_usage_error(self):
        r = self.cli("scan", "--root", str(self.root / "nope"), root=False)
        self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main()
