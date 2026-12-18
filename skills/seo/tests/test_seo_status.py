"""Tests for seo_status.py — run: python3 -m unittest discover -s ~/.claude/skills/seo/tests -v

Also run on /usr/bin/python3: ADR-012 holds skill scripts to Python 3.9, and only the real 3.9 catches it.
"""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "scripts" / "seo_status.py"
sys.path.insert(0, str(SCRIPT.parent))
import seo_status  # noqa: E402
TODAY = "2026-10-07"
HEADER = "query,lang,geo,cluster,intent,volume,volume_source,volume_date,target_url\n"
ROW_OK = "ремонт крыши киев,ru,kyiv,roofing,commercial,320,gsc,2026-09-30,/roofing\n"
EMPTY_PROJECT = "docs/seo/ нет — результатов SEO-работы в проекте нет."
CHAIN_DONE = "Следующий режим: цепочка пройдена; links — по решению автора"
DOMAIN_OK = """# Domain

## Geography
| geo | location | lat | lng | source |
|---|---|---|---|---|
| kyiv | Kyiv, Ukraine | 50.4501 | 30.5234 | manual 2026-10-01 |

## Languages
| lang | source |
|---|---|
| uk | manual 2026-10-01 |
| ru | manual 2026-10-01 |

## Offer seeds
| seed | lang | service | source |
|---|---|---|---|

## Project constraints
| constraint | source |
|---|---|
"""
CORE_MAP = (HEADER + "що таке татуювання,uk,kyiv,service-a-info,informational,unknown,,,\n"
            + "чи боляче татуювання,uk,kyiv,service-a-pain,informational,unknown,,,\n"
            + "татуювання ціна,uk,kyiv,service-a-price,commercial,unknown,,,\n")


def map_md(hub="planned", pain="planned", expert="planned", service_link=True):
    links = [
        "| service-a | service-a-pain | чи боляче | uk | вопрос под обзорной |",
        "| service-a-pain | service-a | татуювання | uk | вверх |",
        "| service-a | service-a-price | ціни | uk | к услуге |",
        "| service-a-price | service-a | що таке татуювання | uk | от услуги |",
    ]
    if service_link:
        links.append("| service-a-pain | service-a-price | записатися | uk | к услуге |")
    return "\n".join([
        "# Map", "", "## Site", "| lang | base_url | kb_prefix | source |", "|---|---|---|---|",
        "| uk | https://example.com | /wiki/ | manual 2026-10-01 |", "",
        "## Pages", "| page | kind | parent | cluster | lang | url | status |", "|---|---|---|---|---|---|---|",
        f"| service-a | hub | | service-a-info | uk | /wiki/service-a/ | {hub} |",
        f"| service-a-pain | question | service-a | service-a-pain | uk | /wiki/service-a/question-a/ | {pain} |",
        "| service-a-price | service | | service-a-price | uk | /service-a/ | published |",
        f"| expert-a | expert | | | uk | /about/ | {expert} |", "",
        "## Links", "| from | to | anchor | lang | reason |", "|---|---|---|---|---|", *links]) + "\n"


def next_mode(mode):
    return f"Следующий режим: `{mode}`"


def article_fixtures():
    """The fixtures of the article mode import DOMAIN_OK from this module, so they are imported when a test needs them."""
    import article_fixtures as fx
    return fx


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

    def tearDown(self):
        self._tmp.cleanup()

    def run_status(self, *args, cwd=None, root=None, today=TODAY):
        cmd = [sys.executable, str(SCRIPT)]
        if root is not False:
            cmd += ["--root", str(root or self.p.path)]
        if today:
            cmd += ["--today", today]
        return subprocess.run(cmd + list(args), cwd=cwd or self.p.path, capture_output=True, text=True)

    def status(self, **kw):
        r = self.run_status(**kw)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def full_chain(self, **map_kw):
        p = self.p
        p.write("docs/seo/domain.md", DOMAIN_OK)
        p.write("docs/seo/core.csv", CORE_MAP)
        p.write("docs/seo/map.md", map_md(**(map_kw or {"hub": "draft", "pain": "published", "expert": "draft"})))
        p.write("docs/_local/seo/positions/2026-10-01-kyiv.csv", "query,position\n")
        p.write("docs/seo/competitors.md", "# Competitors\n")


class EmptyProjectTest(Base):
    def test_no_docs_seo_names_domain_and_changes_nothing(self):
        before = self.p.state()
        out = self.status()
        self.assertEqual(self.p.state(), before)
        self.assertIn(f"SEO-статус: {self.p.path}", out)
        self.assertIn(EMPTY_PROJECT, out)
        self.assertIn(next_mode("domain"), out)
        self.assertNotIn("Результаты:", out)
        self.assertNotIn("предупреждение", out)

    def test_answers_within_five_seconds(self):
        t = time.monotonic()
        self.status()
        self.assertLess(time.monotonic() - t, 5)

    def test_root_from_subdirectory_is_git_toplevel(self):
        sub = self.p.path / "app" / "src"
        sub.mkdir(parents=True)
        out = self.status(root=False, cwd=sub)
        self.assertIn(f"SEO-статус: {self.p.path}", out)
        self.assertNotIn("вне git", out)

    def test_outside_git_root_is_cwd_and_said_once(self):
        plain = Project(self.tmp / "plain", git=False)
        before = plain.state()
        out = self.status(root=False, cwd=plain.path)
        self.assertEqual(plain.state(), before)
        self.assertIn(f"SEO-статус: {plain.path}", out)
        self.assertEqual(out.count("вне git — корень: текущий каталог"), 1)
        self.assertNotIn("предупреждение", out)


class LocalIgnoreTest(Base):
    def test_unignored_local_dir_is_warned(self):
        p = Project(self.tmp / "open", ignore_local=False)
        out = self.status(root=p.path)
        self.assertIn("предупреждение: docs/_local/ не исключён из git — сырые снимки попадут в историю", out)

    def test_unignored_site_snapshots_are_warned(self):
        p = Project(self.tmp / "partly", ignore_local=False)
        p.write(".gitignore", "docs/_local/seo/serp/\ndocs/_local/seo/positions/\n")
        out = self.status(root=p.path)
        self.assertIn("предупреждение: docs/_local/ не исключён из git", out)

    def test_unignored_gsc_or_loads_are_warned(self):
        for left_out in ("docs/_local/seo/gsc/", "docs/_local/seo/loads/"):
            p = Project(self.tmp / left_out.split("/")[-2], ignore_local=False)
            dirs = ("serp", "positions", "site", "gsc", "loads")
            p.write(".gitignore", "".join(f"docs/_local/seo/{d}/\n" for d in dirs if f"/{d}/" not in left_out))
            self.assertIn("предупреждение: docs/_local/ не исключён из git", self.status(root=p.path), left_out)

    def test_tracked_file_under_local_seo_is_warned(self):
        self.p.write("docs/_local/seo/serp/2026-10-01-kyiv-roofing.json", "{}")
        self.p.git("add", "-f", "docs/_local/seo/serp/2026-10-01-kyiv-roofing.json")
        self.p.commit()
        out = self.status()
        self.assertIn("предупреждение: в git уже есть файлы под docs/_local/seo/", out)
        self.assertNotIn("не исключён из git", out)


class ResultsTest(Base):
    def test_partial_project_lists_every_artifact(self):
        self.p.write("docs/seo/domain.md", DOMAIN_OK)
        self.p.write("docs/seo/core.csv", HEADER + ROW_OK + ROW_OK)
        out = self.status()
        expected = [
            "Результаты:",
            "  domain        docs/seo/domain.md — географий: 1, языков: 2",
            "  core          docs/seo/core.csv — строк: 2",
            "  map           docs/seo/map.md — нет",
            "  briefs        файлов требований: нет",
            "  drafts        черновиков: нет",
            "  positions     снимков позиций: нет",
            "  competitors   docs/seo/competitors.md — нет",
            "  links         docs/seo/links.md — нет",
        ]
        self.assertIn("\n".join(expected) + "\n", out)
        self.assertIn(next_mode("map"), out)

    def test_clean_full_project_prints_no_violations(self):
        self.full_chain()
        self.p.write("docs/seo/drafts/service-a.md", "# Татуювання\n")
        self.p.write("docs/seo/links.md", "# Links\n")
        out = self.status()
        self.assertNotIn("Нарушения", out)
        self.assertIn("  drafts        черновиков: 1\n", out)
        self.assertIn("  map           docs/seo/map.md — страниц: 4 (опубликовано: 2), связей: 5\n", out)
        self.assertIn(CHAIN_DONE, out)


class StalenessTest(Base):
    def test_latest_positions_snapshot_per_geo(self):
        for name in ("2026-08-01-kyiv.csv", "2026-09-30-kyiv.csv", "2026-08-20-lviv.csv"):
            self.p.write(f"docs/_local/seo/positions/{name}", "query,position\n")
        out = self.status()
        self.assertIn("  positions     снимков позиций: 3\n", out)
        self.assertIn("Снимки позиций:\n", out)
        self.assertIn("  kyiv  2026-09-30  7 дн.\n", out)
        self.assertIn("  lviv  2026-08-20  48 дн.  — устарел, порог 30\n", out)
        self.assertNotIn("2026-08-01", out)

    def test_stale_brief_and_brief_without_date(self):
        # The age of a brief is a part of the line of its page (the block «Статьи в работе»); a brief with no date is a finding of check-brief.
        fx = article_fixtures()
        fx.make_project(self.p.path, brief=fx.brief_md(date="2026-05-01"))
        self.p.write("docs/seo/briefs/facade.md", "# Brief: facade\n\nбез даты\n")
        out = self.status(today=fx.TODAY)
        self.assertIn("  smart-tv · ru — шаг interview · требования 2026-05-01 (187 дн.) · интервью 0/1 · утверждений confirmed 0 из 0 · "
                      "черновик нет · карта planned · требования устарели (порог 90): обновить Queries и Serp\n", out)
        self.assertIn("  docs/seo/briefs/facade.md **Date:** — нет строки `**Date:** YYYY-MM-DD`\n", out)

    def test_stale_snapshot_does_not_change_next_mode(self):
        self.full_chain(hub="published", pain="planned", expert="draft")
        (self.p.path / "docs/_local/seo/positions/2026-10-01-kyiv.csv").unlink()
        self.p.write("docs/_local/seo/positions/2026-01-01-kyiv.csv", "query,position\n")
        out = self.status()
        self.assertIn("устарел, порог 30", out)
        self.assertIn(next_mode("article service-a-pain"), out)


AUDIT = """# Audit: internal-links

**Date:** {date}

## Scope

| source | snapshot | date | note |
|---|---|---|---|
| site-crawl | docs/_local/seo/site/{date}-links.csv | {date} | страниц: 3 |

## Findings

| id | rule | severity | evidence | page | detail | measured | action_type | action | sources | remeasure | status |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | internal-links.1 | {severity} | A | / | /old/ | ссылка на /old/ (404) | code | заменить адрес | GSC-INDEXING | | open |

## PageRank

| page | before | after | delta | note |
|---|---|---|---|---|

## Skipped

| rule | reason |
|---|---|

## Sources

| id | title | url | read | class |
|---|---|---|---|---|
| GSC-INDEXING | Page indexing report | https://support.google.com/webmasters/answer/7440203 | 2026-10-01 | A |
"""


class AuditStatusTest(Base):
    def audit(self, date, severity="high", name=None):
        self.p.write(f"docs/seo/audits/{name or date + '-internal-links.md'}", AUDIT.format(date=date, severity=severity))

    def test_results_line_and_age_block(self):
        self.audit("2026-08-01")
        self.audit("2026-10-01")
        out = self.status()
        self.assertIn("  audits        аудитов: 2\n", out)
        self.assertIn("Аудиты:\n  internal-links  2026-10-01  6 дн.\n", out)
        self.assertNotIn("2026-08-01  ", out.split("Аудиты:")[1].split("\n\n")[0])

    def test_stale_audit(self):
        self.audit("2026-08-01")
        self.assertIn("  internal-links  2026-08-01  67 дн.  — устарел, порог 30\n", self.status())

    def test_no_audits(self):
        self.p.write("docs/seo/domain.md", DOMAIN_OK)
        out = self.status()
        self.assertIn("  audits        аудитов: нет\n", out)
        self.assertNotIn("Аудиты:", out)

    def test_schema_violation_named_with_line_and_field(self):
        self.audit("2026-10-01", severity="urgent")
        out = self.status()
        self.assertRegex(out, r"docs/seo/audits/2026-10-01-internal-links\.md:\d+ severity — не из словаря severity")

    def test_bad_name(self):
        self.audit("2026-10-01", name="audit.md")
        self.assertIn("docs/seo/audits/audit.md — имя не по шаблону YYYY-MM-DD-<group>.md", self.status())

    def test_status_with_audits_answers_within_five_seconds(self):
        self.full_chain()
        for day in range(1, 10):
            self.audit(f"2026-10-0{day}")
        t = time.monotonic()
        self.status()
        self.assertLess(time.monotonic() - t, 5)


class CoreViolationsTest(Base):
    def test_each_value_violation_named_with_line_and_field(self):
        rows = [
            "q1,ru,kyiv,roofing,,320,,2026-09-30,\n",      # 2: volume_source
            "q2,ru,kyiv,roofing,,320,gsc,,\n",             # 3: volume_date
            "q3,ru,kyiv,roofing,,,,,\n",                   # 4: volume empty
            "q4,ru,kyiv,roofing,,~500,,,\n",               # 5: volume text
            "q5,ukr,kyiv,roofing,,unknown,,,\n",           # 6: lang
            "q6,ru,kyiv,Ремонт кухни,,unknown,,,\n",       # 7: cluster
            ",ru,kyiv,roofing,,unknown,,,\n",              # 8: query empty
            "q8,ru,Kyiv-Center,roofing,,unknown,,,\n",     # 9: geo
        ]
        self.p.write("docs/seo/core.csv", HEADER + "".join(rows))
        out = self.status()
        for line in (
            "docs/seo/core.csv:2 volume_source — нет источника у числа",
            "docs/seo/core.csv:3 volume_date — нет даты у числа",
            "docs/seo/core.csv:4 volume — не число и не unknown",
            "docs/seo/core.csv:5 volume — не число и не unknown",
            "docs/seo/core.csv:6 lang — не код ISO 639-1",
            "docs/seo/core.csv:7 cluster — не slug",
            "docs/seo/core.csv:8 query — пусто",
            "docs/seo/core.csv:9 geo — не slug географии",
        ):
            self.assertIn("  " + line + "\n", out)
        self.assertIn("Нарушения контракта (8):", out)

    def test_intent_outside_vocabulary(self):
        self.p.write("docs/seo/core.csv", HEADER + "q,uk,kyiv,a,Informational,unknown,,,\n")
        self.assertIn("  docs/seo/core.csv:2 intent — не из словаря intent\n", self.status())

    def test_missing_column_named_and_core_stays_next(self):
        self.full_chain()
        self.p.write("docs/seo/core.csv", "query,lang,geo,cluster,intent,volume,volume_source,target_url\nq,ru,kyiv,roofing,,1,gsc,\n")
        out = self.status()
        self.assertIn("docs/seo/core.csv volume_date — нет колонки", out)
        self.assertIn("  core          docs/seo/core.csv — без обязательных колонок\n", out)
        self.assertIn(next_mode("core"), out)

    def test_header_only_extra_column_and_unknown_are_not_violations(self):
        self.p.write("docs/seo/core.csv", HEADER)
        out = self.status()
        self.assertNotIn("Нарушения", out)
        self.assertIn("docs/seo/core.csv — только заголовок", out)
        self.p.write("docs/seo/core.csv", HEADER.rstrip("\n") + ",notes\nq,ru,kyiv,roofing,,unknown,,,,x\n")
        out = self.status()
        self.assertNotIn("Нарушения", out)

    def test_unreadable_core_named_and_rest_still_parsed(self):
        self.full_chain()
        self.p.write("docs/seo/map.md", "# Map\n")
        self.p.write("docs/seo/core.csv", (HEADER + "ремонт,ru,kyiv,roofing,,unknown,,,\n").encode("cp1251"))
        self.p.write("docs/seo/briefs/facade.md", "# Brief\n")
        out = self.status()
        self.assertIn("docs/seo/core.csv — нечитаем: не UTF-8", out)
        # A brief of a map with no such page is read all the same: check-brief names what is missing, and the page itself.
        self.assertIn("  docs/seo/briefs/facade.md **Date:** — нет строки `**Date:** YYYY-MM-DD`\n", out)
        self.assertIn("  docs/seo/briefs/facade.md **Page:** — страницы нет в карте\n", out)
        self.assertIn(next_mode("core"), out)


class SnapshotTest(Base):
    def test_partial_serp_snapshot_shown_with_depth(self):
        self.p.write("docs/_local/seo/serp/2026-10-01-kyiv-remont-kvartyr.json", json.dumps({"partial": True, "depth": 20}))
        self.p.write("docs/_local/seo/serp/2026-10-01-kyiv-roofing.json", json.dumps({"partial": False}))
        out = self.status()
        self.assertIn("Частичные снимки выдачи:\n  docs/_local/seo/serp/2026-10-01-kyiv-remont-kvartyr.json  глубина 20\n", out)
        self.assertNotIn("kyiv-roofing.json  глубина", out)
        self.assertNotIn(EMPTY_PROJECT, out)

    def test_bad_serp_snapshots(self):
        serp = "docs/_local/seo/serp/"
        self.p.write(serp + "2026-10-01-kyiv.json", "{}")
        self.p.write(serp + "serp.json", "{}")
        self.p.write(serp + "2026-10-01-kyiv-not-json.json", "not json")
        self.p.write(serp + "2026-10-01-kyiv-array.json", "[]")
        self.p.write(serp + "2026-10-01-kyiv-no-depth.json", json.dumps({"partial": True}))
        self.p.write(serp + ".DS_Store", b"\x00")
        out = self.status()
        for line in (
            serp + "2026-10-01-kyiv.json — имя не по шаблону YYYY-MM-DD-<geo>-<query-slug>.json",
            serp + "serp.json — имя не по шаблону YYYY-MM-DD-<geo>-<query-slug>.json",
            serp + "2026-10-01-kyiv-not-json.json — нечитаем: не JSON",
            serp + "2026-10-01-kyiv-array.json — нечитаем: не JSON-объект",
            serp + "2026-10-01-kyiv-no-depth.json partial — нет целого depth",
        ):
            self.assertIn("  " + line + "\n", out)
        self.assertNotIn(".DS_Store", out)

    def test_serp_snapshot_checked_by_its_reader(self):
        sys.path.insert(0, str(HERE.parent / "scripts"))
        import serp_file
        from test_serp_file import TODAY as SERP_DAY, snapshot
        good = snapshot()
        rel = serp_file.rel_name(SERP_DAY, "kyiv", "uk", "татуювання")
        self.p.write(rel, json.dumps(good, ensure_ascii=False))
        out = self.status(today="2026-10-11")
        self.assertNotIn("Нарушения", out)
        bad = dict(good, location_label="За вашою ІР-адресою")
        self.p.write(rel, json.dumps(bad, ensure_ascii=False))
        self.assertIn(f"  {rel} location_label — не метка места с устройства\n", self.status(today="2026-10-11"))

    def test_gsc_snapshots_listed_and_checked(self):
        header = "source,fetched_at,geo,lang,query,page,clicks,impressions,position,start_date,end_date\n"
        row = "gsc,2026-10-05T10:00:00+03:00,,,татуювання,https://example.com/,1,10,3.00,2026-07-05,2026-10-02\n"
        gsc = "docs/_local/seo/gsc/"
        self.p.write(gsc + "2026-10-01-example-com.csv", header + row)
        self.p.write(gsc + "2026-10-05-example-com.csv", header + row)
        out = self.status()
        self.assertIn("Снимки Search Console:\n  example-com  2026-10-05  2 дн.\n", out)
        self.assertNotIn("Нарушения", out)
        self.assertNotIn(EMPTY_PROJECT, out)
        self.p.write(gsc + "example.csv", header)
        self.p.write(gsc + "2026-10-06-example-com.csv", header + row.replace(",1,10,", ",-1,10,"))
        out = self.status()
        self.assertIn(f"  {gsc}example.csv — имя не по шаблону YYYY-MM-DD-<site>.csv\n", out)
        self.assertIn(f"  {gsc}2026-10-06-example-com.csv:2 clicks — не неотрицательное целое\n", out)

    def test_bad_positions_name_and_the_rest_parsed(self):
        self.p.write("docs/_local/seo/positions/kyiv.csv", "")
        self.p.write("docs/_local/seo/positions/2026-13-01-kyiv.csv", "")
        self.p.write("docs/_local/seo/positions/2026-10-01-lviv.csv", "")
        out = self.status()
        self.assertIn("docs/_local/seo/positions/kyiv.csv — имя не по шаблону YYYY-MM-DD-<geo>.csv", out)
        self.assertIn("docs/_local/seo/positions/2026-13-01-kyiv.csv — имя не по шаблону YYYY-MM-DD-<geo>.csv", out)
        self.assertIn("  lviv  2026-10-01  6 дн.\n", out)


class ChainTest(Base):
    def test_order_of_the_chain(self):
        p = self.p
        steps = [
            ("docs/seo/domain.md", DOMAIN_OK, "core"),
            ("docs/seo/core.csv", CORE_MAP, "map"),
            ("docs/seo/map.md", map_md(), "expert"),
            ("docs/seo/map.md", map_md(expert="draft"), "article service-a"),
            ("docs/seo/map.md", map_md(hub="draft", expert="draft"), "article service-a-pain"),
            ("docs/seo/map.md", map_md(hub="draft", pain="draft", expert="draft"), "positions"),
            ("docs/_local/seo/positions/2026-10-01-kyiv.csv", "q\n", "competitors"),
        ]
        self.assertIn(next_mode("domain"), self.status())
        for rel, text, expected in steps:
            p.write(rel, text)
            self.assertIn(next_mode(expected), self.status(), expected)
        p.write("docs/seo/competitors.md", "# C\n")
        self.assertIn(CHAIN_DONE, self.status())

    def test_map_without_positions_comes_before_positions(self):
        self.p.write("docs/seo/domain.md", DOMAIN_OK)
        self.p.write("docs/seo/core.csv", CORE_MAP)
        self.assertIn(next_mode("map"), self.status())


class MapFileStatusTest(Base):
    def setUp(self):
        super().setUp()
        self.p.write("docs/seo/domain.md", DOMAIN_OK)
        self.p.write("docs/seo/core.csv", CORE_MAP)

    def test_clean_map_line(self):
        self.p.write("docs/seo/map.md", map_md())
        out = self.status()
        self.assertIn("  map           docs/seo/map.md — страниц: 4 (опубликовано: 1), связей: 5\n", out)
        self.assertNotIn("Нарушения", out)

    def test_violation_named_with_line_and_map_stays_next(self):
        text = map_md(service_link=False)
        self.p.write("docs/seo/map.md", text)
        line = next(n for n, l in enumerate(text.splitlines(), 1) if l.startswith("| service-a-pain | question"))
        out = self.status()
        self.assertIn(f"  docs/seo/map.md:{line} page — нет связи на service\n", out)
        self.assertIn(next_mode("map"), out)

    def test_map_without_knowledge_base_page_stays_next(self):
        keep = ("| service-a-price | service |", "| expert-a | expert |")
        text = "\n".join(l for l in map_md().splitlines()
                         if not (l.startswith("| service-a") or l.startswith("| expert-a")) or l.startswith(keep))
        self.p.write("docs/seo/map.md", text + "\n")
        out = self.status()
        self.assertNotIn("Нарушения", out)
        self.assertIn(next_mode("map"), out)

    def test_missing_and_unreadable_map(self):
        self.assertIn("  map           docs/seo/map.md — нет\n", self.status())
        self.p.write("docs/seo/map.md", map_md().encode("utf-16"))
        out = self.status()
        self.assertIn("  map           docs/seo/map.md — нечитаем\n", out)
        self.assertIn(next_mode("map"), out)


class DomainFileStatusTest(Base):
    def test_clean_domain_opens_core(self):
        self.p.write("docs/seo/domain.md", DOMAIN_OK)
        out = self.status()
        self.assertIn("  domain        docs/seo/domain.md — географий: 1, языков: 2\n", out)
        self.assertNotIn("Нарушения", out)
        self.assertIn(next_mode("core"), out)

    def test_domain_without_coordinates_keeps_domain_next(self):
        self.p.write("docs/seo/domain.md", DOMAIN_OK.replace("| geo | location | lat | lng | source |\n|---|---|---|---|---|", "| geo | location | source |\n|---|---|---|").replace(
            "| 50.4501 | 30.5234 |", "|"))
        out = self.status()
        self.assertIn("  docs/seo/domain.md:4 lat — нет колонки\n", out)
        self.assertIn(next_mode("domain"), out)

    def test_missing_section_keeps_domain_next(self):
        self.p.write("docs/seo/domain.md", DOMAIN_OK.replace("## Languages", "## Langs"))
        out = self.status()
        self.assertIn("  docs/seo/domain.md ## Languages — нет раздела\n", out)
        self.assertIn("  domain        docs/seo/domain.md — географий: 1, языков: 0\n", out)
        self.assertIn(next_mode("domain"), out)

    def test_missing_source_path_named_with_line(self):
        self.p.write("docs/seo/domain.md", DOMAIN_OK.replace(
            "| 30.5234 | manual 2026-10-01 |", "| 30.5234 | src/data/prices.json |"))
        out = self.status()
        self.assertIn("  docs/seo/domain.md:6 source — нет в проекте: src/data/prices.json\n", out)
        self.assertIn(next_mode("domain"), out)
        self.p.write("src/data/prices.json", "[]")
        self.assertIn(next_mode("core"), self.status())

    def test_empty_and_unreadable_domain(self):
        self.p.write("docs/seo/domain.md", "# Domain\n")
        out = self.status()
        self.assertIn("  domain        docs/seo/domain.md — географий: 0, языков: 0\n", out)
        self.assertIn(next_mode("domain"), out)
        self.p.write("docs/seo/domain.md", DOMAIN_OK.encode("utf-16"))
        out = self.status()
        self.assertIn("  domain        docs/seo/domain.md — нечитаем\n", out)
        self.assertIn("docs/seo/domain.md — нечитаем: не UTF-8", out)
        self.assertIn(next_mode("domain"), out)


BRIEF_REL = "docs/seo/briefs/smart-tv.md"
DRAFT_REL = "docs/seo/drafts/smart-tv-lg-samsung.md"


class ArticlesInWorkTest(Base):
    """The block «Статьи в работе»: a line per page that has a brief or a draft, with the step brief_file.step computes."""

    ROW = ("  smart-tv · ru — шаг {step} · требования 2026-11-04 (0 дн.) · интервью {answered}/1 · "
           "утверждений confirmed {confirmed} из {claims} · черновик {draft} · карта {status}")

    def setUp(self):
        super().setUp()
        self.fx = article_fixtures()
        self.fx.make_project(self.p.path)

    def status(self, today=None, **kw):
        return super().status(today=today or self.fx.TODAY, **kw)

    def block(self, out):
        return out.split("Статьи в работе:\n")[1].split("\n\n")[0].splitlines() if "Статьи в работе:\n" in out else []

    def row(self, step, answered=0, claims=0, confirmed=0, draft="нет", status="planned"):
        return self.ROW.format(step=step, answered=answered, claims=claims, confirmed=confirmed, draft=draft, status=status)

    def set_status(self, status):
        self.p.write("docs/seo/map.md", self.fx.MAP_MD.replace(f"| ru | {self.fx.URL} | planned |", f"| ru | {self.fx.URL} | {status} |"))

    def test_a_page_with_no_work_has_no_line_and_the_chain_names_it(self):
        out = self.status()
        self.assertEqual(self.block(out), [])
        self.assertNotIn("Требования к статье", out)
        self.assertIn(next_mode("article smart-tv"), out)

    def test_each_state_of_a_page_has_its_own_step(self):
        fx = self.fx
        states = [
            (fx.brief_md(), None, "planned", self.row("interview")),
            (fx.brief_md(answered=True), None, "planned", self.row("claims", answered=1)),
            (fx.brief_md(answered=True, claims=True), None, "planned", self.row("draft", answered=1, claims=1, confirmed=1)),
            (fx.brief_md(answered=True, claims=True), fx.draft_md(), "planned",
             self.row("integrate", answered=1, claims=1, confirmed=1, draft="есть")),
            (fx.brief_md(answered=True, claims=True), None, "draft", self.row("done", answered=1, claims=1, confirmed=1, status="draft")),
            (fx.brief_md(answered=True, claims=True), None, "published",
             self.row("done", answered=1, claims=1, confirmed=1, status="published")),
        ]
        for brief, draft, status, expected in states:
            with self.subTest(expected):
                self.set_status(status)
                self.p.write(BRIEF_REL, brief)
                path = self.p.path / DRAFT_REL
                if draft is None:
                    path.unlink(missing_ok=True)
                else:
                    self.p.write(DRAFT_REL, draft)
                out = self.status()
                self.assertEqual(self.block(out), [expected])
                self.assertNotIn("Нарушения", out)

    def test_a_stale_brief_keeps_its_step_and_names_what_to_refresh(self):
        self.p.write(BRIEF_REL, self.fx.brief_md(date="2026-07-01"))
        self.assertEqual(self.block(self.status()), [
            "  smart-tv · ru — шаг interview · требования 2026-07-01 (126 дн.) · интервью 0/1 · утверждений confirmed 0 из 0 · "
            "черновик нет · карта planned · требования устарели (порог 90): обновить Queries и Serp"])
        self.p.write(BRIEF_REL, self.fx.brief_md(date="2026-08-06"))
        self.assertNotIn("устарели", self.block(self.status())[0])

    def test_a_draft_written_before_the_mode_is_at_the_integrate_step_without_a_brief(self):
        self.p.write(DRAFT_REL, self.fx.draft_md())
        out = self.status()
        self.assertEqual(self.block(out), ["  smart-tv · ru — шаг integrate · требований нет · черновик есть · карта planned"])
        self.assertNotIn("Нарушения", out)

    def test_the_chain_names_the_started_page_before_the_next_page_of_the_map(self):
        fx = self.fx
        # The hub stands first in the map and is planned too: without a brief on smart-tv it is the next article.
        self.p.write("docs/seo/map.md", fx.MAP_MD.replace("| ru | /obzory/ | published |", "| ru | /obzory/ | planned |"))
        self.assertIn(next_mode("article obzory"), self.status())
        self.p.write(BRIEF_REL, fx.brief_md())
        self.assertIn(next_mode("article smart-tv"), self.status())
        r = self.run_status("--next", today=fx.TODAY)
        self.assertEqual((r.returncode, r.stdout), (0, "/seo article smart-tv\n"))

    def test_a_page_waiting_for_the_deploy_is_not_in_the_chain(self):
        self.p.write(BRIEF_REL, self.fx.brief_md(answered=True, claims=True))
        self.set_status("draft")
        out = self.status()
        self.assertIn(next_mode("positions"), out)
        self.assertEqual(len(self.block(out)), 1)

    def test_the_line_comes_from_the_same_step_function_as_the_cli(self):
        self.p.write(BRIEF_REL, self.fx.brief_md(answered=True))
        cli = HERE.parent / "scripts" / "seo_article.py"
        r = subprocess.run([sys.executable, str(cli), "next", "smart-tv", "--root", str(self.p.path), "--today", self.fx.TODAY],
                           capture_output=True, text=True)
        step = r.stdout.splitlines()[0].rsplit(" ", 1)[1]
        self.assertIn(f"шаг {step} ·", self.block(self.status())[0])

    def test_results_count_the_files_of_the_mode(self):
        self.p.write(BRIEF_REL, self.fx.brief_md())
        self.p.write(DRAFT_REL, self.fx.draft_md())
        out = self.status()
        self.assertIn("  briefs        файлов требований: 1\n", out)
        self.assertIn("  drafts        черновиков: 1\n", out)

    def test_violations_of_the_files_of_the_mode(self):
        self.p.write("docs/seo/drafts/unknown.md", "# Неизвестная\n")
        self.p.write("docs/seo/briefs/ghost.md", "# Brief: ghost\n\n**Date:** 2026-11-04\n**Page:** ghost · ru · /ghost/\n")
        self.p.write(BRIEF_REL, self.fx.brief_md(date="2026-11-09"))
        out = self.status()
        for line in (
            "docs/seo/drafts/unknown.md — имя не совпадает ни с одним адресом карты",
            "docs/seo/briefs/ghost.md:4 **Page:** — страницы нет в карте",
            f"{BRIEF_REL}:3 **Date:** — позже сегодня",
        ):
            self.assertIn("  " + line + "\n", out)

    def test_a_draft_of_a_published_page_is_a_violation_and_the_page_is_done(self):
        self.set_status("published")
        self.p.write(DRAFT_REL, self.fx.draft_md())
        out = self.status()
        self.assertEqual(self.block(out), ["  smart-tv · ru — шаг done · требований нет · черновик есть · карта published"])
        self.assertIn(f"  {DRAFT_REL} — черновик опубликованной страницы (вторая копия текста)\n", out)

    def test_a_missing_deny_file_is_one_violation_for_the_project_not_one_per_brief(self):
        (self.p.path / "docs/_local/seo/deny.txt").unlink()
        self.assertNotIn("запретных строк", self.status())
        self.p.write(BRIEF_REL, self.fx.brief_md())
        self.p.write("docs/seo/briefs/ghost.md", "# Brief: ghost\n\n**Date:** 2026-11-04\n")
        out = self.status()
        self.assertEqual(out.count("нет файла запретных строк"), 1)
        self.assertIn("  docs/_local/seo/deny.txt — нет файла запретных строк\n", out)

    def test_a_forbidden_string_of_a_brief_is_named_by_line_and_never_printed(self):
        self.p.write("docs/_local/seo/deny.txt", "# the author\nИванов\n")
        text = self.fx.brief_md().replace("принцип V", "принцип V, письмо Иванову")
        self.p.write(BRIEF_REL, text)
        line = next(n for n, l in enumerate(text.splitlines(), 1) if "письмо" in l)
        out = self.status()
        self.assertIn(f"  {BRIEF_REL}:{line} deny.txt — строка из deny.txt: …\n", out)
        self.assertNotIn("Иванов", out)

    def test_the_output_passes_the_same_mask_as_every_other_command(self):
        self.p.write("docs/_local/seo/deny.txt", "smart-tv\n")
        self.p.write(BRIEF_REL, self.fx.brief_md(answered=True))
        out = self.status()
        self.assertNotIn("smart-tv", out.lower())
        self.assertEqual(self.block(out), ["  … · ru — шаг claims · требования 2026-11-04 (0 дн.) · интервью 1/1 · "
                                           "утверждений confirmed 0 из 0 · черновик нет · карта planned"])
        self.assertIn("docs/seo/briefs/….md:", out)
        r = self.run_status("--next", today=self.fx.TODAY)
        self.assertEqual((r.returncode, r.stdout), (0, "/seo article …\n"))

    def test_a_forbidden_string_in_a_value_a_finding_echoes_is_masked(self):
        self.p.write("docs/_local/seo/deny.txt", "ivanov\n")
        self.p.write(BRIEF_REL, self.fx.brief_md().replace("interview:i1", "interview:ivanov-1"))
        self.p.write("docs/seo/briefs/ivanov-copy.md", self.fx.brief_md())
        out = self.status()
        self.assertNotIn("ivanov", out.lower())
        self.assertRegex(out, rf"  {BRIEF_REL}:\d+ source — нет строки Interview …-1\n")
        self.assertIn("  docs/seo/briefs/…-copy.md:4 **Page:** — страницы нет в карте\n", out)

    def test_an_unreadable_brief_is_a_violation_and_has_no_line(self):
        self.p.write(BRIEF_REL, self.fx.brief_md().encode("cp1251"))
        out = self.status()
        self.assertIn(f"  {BRIEF_REL} — нечитаем: не UTF-8\n", out)
        self.assertEqual(self.block(out), [])

    def test_a_file_that_is_not_named_by_a_slug_is_a_violation(self):
        self.p.write("docs/seo/briefs/Smart TV.md", self.fx.brief_md())
        self.p.write("docs/seo/drafts/notes.txt", "x")
        out = self.status()
        self.assertIn("  docs/seo/briefs/Smart TV.md — имя не по шаблону <slug>.md\n", out)
        self.assertIn("  docs/seo/drafts/notes.txt — имя не по шаблону <slug>.md\n", out)
        self.assertEqual(self.block(out), [])


class ArticlesInWorktreesTest(Base):
    """Work on a page lives in a working copy of the repository other than the one /seo runs from."""

    def setUp(self):
        super().setUp()
        self.fx = article_fixtures()
        self.fx.make_project(self.p.path)
        self.second = self.tmp / "second"
        self.p.git("worktree", "add", "-q", "-b", "seo/article-smart-tv", str(self.second))

    def status(self, **kw):
        return super().status(today=self.fx.TODAY, **kw)

    def test_a_brief_of_the_second_copy_is_found_and_the_copy_named(self):
        self.fx.write(self.second, BRIEF_REL, self.fx.brief_md(answered=True))
        out = self.status()
        self.assertIn("  smart-tv · ru — шаг claims · требования 2026-11-04 (0 дн.) · интервью 1/1 · утверждений confirmed 0 из 0 · "
                      f"черновик нет · карта planned · рабочая копия {self.second}\n", out)
        self.assertIn("  briefs        файлов требований: 1 (в других рабочих копиях: 1)\n", out)
        self.assertIn(next_mode("article smart-tv"), out)

    def test_a_page_the_copy_has_finished_is_done_here_and_leaves_the_chain(self):
        # The procedure sets `draft` in its own copy only; this root has not merged it and still says `planned`.
        self.fx.write(self.second, BRIEF_REL, self.fx.brief_md(answered=True, claims=True))
        self.fx.write(self.second, "docs/seo/map.md", self.fx.MAP_MD.replace(f"| ru | {self.fx.URL} | planned |", f"| ru | {self.fx.URL} | draft |"))
        out = self.status()
        self.assertIn("  smart-tv · ru — шаг done · требования 2026-11-04 (0 дн.) · интервью 1/1 · утверждений confirmed 1 из 1 · "
                      f"черновик нет · карта draft · рабочая копия {self.second}\n", out)
        self.assertIn(next_mode("positions"), out)
        r = self.run_status("--next", today=self.fx.TODAY)
        self.assertEqual((r.returncode, r.stdout), (0, "/seo positions\n"))

    def test_a_page_the_copy_still_works_on_stays_the_started_one(self):
        self.fx.write(self.second, BRIEF_REL, self.fx.brief_md(answered=True, claims=True))
        self.fx.write(self.second, "docs/seo/map.md", self.fx.MAP_MD)
        self.assertIn(next_mode("article smart-tv"), self.status())

    def test_a_copy_inside_the_project_is_named_by_its_relative_path(self):
        inside = self.p.path / ".claude/worktrees/seo-article-smart-tv"
        self.p.git("worktree", "add", "-q", "-b", "seo/inside", str(inside))
        self.fx.write(inside, DRAFT_REL, self.fx.draft_md())
        out = self.status()
        self.assertIn("черновик есть · карта planned · рабочая копия .claude/worktrees/seo-article-smart-tv\n", out)
        self.assertIn("  drafts        черновиков: 1 (в других рабочих копиях: 1)\n", out)

    def test_findings_of_a_brief_in_the_second_copy_carry_the_path_of_that_copy(self):
        self.fx.write(self.second, BRIEF_REL, self.fx.brief_md(date="2026-11-09"))
        self.assertIn(f"  {self.second}/{BRIEF_REL}:3 **Date:** — позже сегодня\n", self.status())

    def test_the_same_page_in_two_copies_is_a_violation(self):
        self.fx.write(self.p.path, BRIEF_REL, self.fx.brief_md())
        self.fx.write(self.second, BRIEF_REL, self.fx.brief_md())
        out = self.status()
        self.assertIn(f"  {BRIEF_REL} — в 2 рабочих копиях: {self.p.path}, {self.second}\n", out)

    def test_outside_git_only_the_project_itself_is_read(self):
        plain = Project(self.tmp / "plain", git=False)
        self.fx.make_project(plain.path, brief=self.fx.brief_md())
        out = self.status(root=plain.path)
        self.assertIn("  smart-tv · ru — шаг interview", out)
        self.assertIn("  briefs        файлов требований: 1\n", out)

    def test_the_path_of_a_working_copy_outside_the_project_is_masked_when_it_holds_a_forbidden_string(self):
        self.fx.write(self.p.path, "docs/_local/seo/deny.txt", "second\n")
        self.fx.write(self.second, BRIEF_REL, self.fx.brief_md(answered=True))
        self.fx.write(self.second, "docs/seo/briefs/ghost.md", "# Brief: ghost\n\n**Date:** 2026-11-04\n**Page:** ghost · ru · /ghost/\n")
        out = self.status()
        self.assertNotIn("second", out.lower())
        self.assertRegex(out, r" · рабочая копия /\S+/…\n")
        self.assertRegex(out, r"  /\S+/…/docs/seo/briefs/ghost\.md:4 \*\*Page:\*\* — страницы нет в карте\n")


class RunMaskedTest(unittest.TestCase):
    """The one door of a CLI's output: stdout, stderr and the message of a failure pass the mask of deny.txt."""

    def call(self, command, deny, expected=()):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = seo_status.run_masked(command, deny, expected)
        return code, out.getvalue(), err.getvalue()

    def test_the_output_is_masked_and_the_code_is_the_commands(self):
        def command():
            print("Иванов и Петров")
            return 1
        self.assertEqual(self.call(command, ["иванов"]), (1, "… и Петров\n", ""))
        self.assertEqual(self.call(command, None), (1, "Иванов и Петров\n", ""))

    def test_an_expected_failure_is_its_message_and_code_two(self):
        def command():
            print("до остановки Иванов")
            raise ValueError("нет Иванов.md")
        self.assertEqual(self.call(command, ["иванов"], (ValueError,)), (2, "до остановки …\n", "нет ….md\n"))

    def test_an_unexpected_failure_is_a_masked_message_with_its_type_and_code_two(self):
        def command():
            print("до сбоя")
            raise KeyError("ivanov-1")
        self.assertEqual(self.call(command, ["ivanov"]), (2, "до сбоя\n", "непредвиденная ошибка KeyError: '…-1'\n"))

    def test_an_interrupt_is_not_swallowed(self):
        def command():
            raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            self.call(command, ["ivanov"])


class MaskedFailureTest(Base):
    """A command that raises something unexpected exits with a masked message, not with a traceback the mask does not reach."""

    def run_patched(self, module, name, args):
        code = (f"import sys; sys.path.insert(0, {str(SCRIPT.parent)!r}); import {module}\n"
                f"def boom(*a, **k): raise KeyError('ivanov-1')\n"
                f"{module}.{name} = boom\n"
                f"sys.exit({module}.main({[*args, '--root', str(self.p.path)]!r}))")
        return subprocess.run([sys.executable, "-I", "-c", code], stdin=subprocess.DEVNULL, capture_output=True, text=True, cwd=self.p.path)

    def test_both_commands_print_a_masked_message_and_exit_with_two(self):
        self.p.write("docs/_local/seo/deny.txt", "ivanov\n")
        for module, name, args in (("seo_status", "build", ["--next"]), ("seo_article", "scan", ["scan", "-"])):
            with self.subTest(module=module):
                r = self.run_patched(module, name, args)
                self.assertEqual((r.returncode, r.stdout, r.stderr), (2, "", "непредвиденная ошибка KeyError: '…-1'\n"))


class NextFlagTest(Base):
    """`--next`: the next step of the chain as one line, for the modes that read it and for the neighbour."""

    def next_line(self):
        before = self.p.state()
        r = self.run_status("--next")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stderr, "")
        self.assertEqual(self.p.state(), before)
        self.assertTrue(r.stdout.endswith("\n"))
        lines = r.stdout.splitlines()
        self.assertEqual(len(lines), 1, r.stdout)
        return lines[0]

    def test_one_line_for_every_step_of_the_chain(self):
        p = self.p
        steps = [
            (None, None, "domain"),
            ("docs/seo/domain.md", DOMAIN_OK, "core"),
            ("docs/seo/core.csv", CORE_MAP, "map"),
            ("docs/seo/map.md", map_md(), "expert"),
            ("docs/seo/map.md", map_md(expert="draft"), "article service-a"),
            ("docs/seo/map.md", map_md(hub="draft", expert="draft"), "article service-a-pain"),
            ("docs/seo/map.md", map_md(hub="draft", pain="draft", expert="draft"), "positions"),
            ("docs/_local/seo/positions/2026-10-01-kyiv.csv", "q\n", "competitors"),
        ]
        for rel, text, expected in steps:
            if rel:
                p.write(rel, text)
            with self.subTest(expected):
                self.assertEqual(self.next_line(), f"/seo {expected}")
                self.assertIn(next_mode(expected), self.status())
        p.write("docs/seo/competitors.md", "# C\n")
        self.assertEqual(self.next_line(), "/seo: цепочка пройдена; links — по решению автора")
        self.assertIn(CHAIN_DONE, self.status())

    def test_the_words_the_chain_modes_stop_on_are_in_the_line(self):
        # core stops on `domain`, map on `domain` or `core`: both read this line instead of the last line of the full status.
        line = self.next_line()
        self.assertIn("domain", line)
        self.assertNotIn("core", line)
        self.p.write("docs/seo/domain.md", DOMAIN_OK)
        line = self.next_line()
        self.assertIn("core", line)
        self.assertNotIn("domain", line)

    def test_next_prints_no_warnings_or_notes(self):
        p = Project(self.tmp / "open", ignore_local=False)
        r = self.run_status("--next", root=p.path)
        self.assertEqual(r.stdout, "/seo domain\n")
        plain = Project(self.tmp / "plain", git=False)
        r = self.run_status("--next", root=False, cwd=plain.path)
        self.assertEqual(r.stdout, "/seo domain\n")


class ArgsTest(Base):
    def test_bad_today_and_missing_root_exit_2(self):
        self.assertEqual(self.run_status(today="2026-13-01").returncode, 2)
        self.assertEqual(self.run_status(root=self.tmp / "missing").returncode, 2)


if __name__ == "__main__":
    unittest.main()
