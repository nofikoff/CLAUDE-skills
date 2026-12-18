"""Tests for seo_map.py — run: python3 -m unittest discover -s ~/.claude/skills/seo/tests -v"""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "scripts" / "seo_map.py"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "scripts"))
from test_seo_status import CORE_MAP, DOMAIN_OK, HEADER, map_md  # noqa: E402

TODAY = "2026-10-07"


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.write("docs/seo/domain.md", DOMAIN_OK)
        self.write("docs/seo/core.csv", CORE_MAP)

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def run_map(self, *args, stdin=None):
        cmd = [sys.executable, str(SCRIPT), *args, "--root", str(self.root)]
        return subprocess.run(cmd, input=stdin, capture_output=True, text=True, cwd=self.root)

    def files(self):
        return sorted(str(p.relative_to(self.root)) for p in self.root.rglob("*") if p.is_file())


class CheckTest(Base):
    def test_clean_written_map(self):
        self.write("docs/seo/map.md", map_md())
        r = self.run_map("check", "--today", TODAY)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, "страниц: 4 (опубликовано: 1), связей: 5\n")

    def test_finding_in_status_format(self):
        text = map_md(service_link=False)
        self.write("docs/seo/map.md", text)
        line = next(n for n, l in enumerate(text.splitlines(), 1) if l.startswith("| service-a-pain | question"))
        r = self.run_map("check", "--today", TODAY)
        self.assertEqual(r.returncode, 1)
        self.assertIn(f"docs/seo/map.md:{line} page — нет связи на service\n", r.stdout)

    def test_draft_from_stdin_writes_nothing(self):
        before = self.files()
        r = self.run_map("check", "-", "--today", TODAY, stdin=map_md().replace("| service-a | hub |", "| service-a | topic |"))
        self.assertEqual(r.returncode, 1)
        self.assertIn("черновик:", r.stdout)
        self.assertIn("kind — не из словаря kind", r.stdout)
        self.assertEqual(self.files(), before)

    def test_missing_inputs_name_the_mode(self):
        os.remove(self.root / "docs/seo/core.csv")
        r = self.run_map("check", "-", stdin=map_md())
        self.assertEqual(r.returncode, 2)
        self.assertIn("`core`", r.stderr)
        os.remove(self.root / "docs/seo/domain.md")
        r = self.run_map("check", "-", stdin=map_md())
        self.assertEqual(r.returncode, 2)
        self.assertIn("`domain`", r.stderr)

    def test_missing_map_file(self):
        r = self.run_map("check")
        self.assertEqual(r.returncode, 2)


SNAP_HEADER = "source,fetched_at,geo,lang,from_url,http_status,to_url,anchor\n"


def snap_row(src, dst="", status="200"):
    u = "https://example.com"
    return f"site-crawl,2026-10-07T10:00:00+03:00,,uk,{u}{src},{status},{u + dst if dst else ''},a\n"


class ReconcileTest(Base):
    def setUp(self):
        super().setUp()
        self.write("docs/seo/map.md", map_md(hub="published", pain="published"))

    def test_latest_snapshot_and_findings(self):
        self.write("docs/_local/seo/site/2026-10-01-links.csv", SNAP_HEADER + snap_row("/", "/x/"))
        self.write("docs/_local/seo/site/2026-10-06-links.csv", SNAP_HEADER + snap_row("/wiki/service-a/", "/service-a/")
                   + snap_row("/wiki/service-a/question-a/") + snap_row("/service-a/", "/wiki/service-a/") + snap_row("/wiki/old/"))
        r = self.run_map("reconcile")
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = r.stdout.splitlines()
        self.assertEqual(lines[0], "Сверка с сайтом: docs/_local/seo/site/2026-10-06-links.csv")
        for expected in ("  нет на сайте: service-a → service-a-pain «чи боляче» (uk)",
                         "  нет на сайте: service-a-pain → service-a-price «записатися» (uk)",
                         "  вне карты: /wiki/old/",
                         "  сирота: /wiki/service-a/question-a/"):
            self.assertIn(expected, lines)

    def test_not_crawled_and_clean(self):
        rows = (snap_row("/wiki/service-a/", "/wiki/service-a/question-a/") + snap_row("/wiki/service-a/", "/service-a/")
                + snap_row("/wiki/service-a/question-a/", "/wiki/service-a/") + snap_row("/wiki/service-a/question-a/", "/service-a/")
                + snap_row("/service-a/", "/wiki/service-a/"))
        self.write("docs/_local/seo/site/2026-10-06-links.csv", SNAP_HEADER + rows)
        r = self.run_map("reconcile")
        self.assertEqual(r.stdout.splitlines()[1:], ["  расхождений нет"])
        r = self.run_map("reconcile", "--not-crawled", "37")
        self.assertEqual(r.stdout.splitlines()[1:], ["  сверка неполная: не обойдено адресов: 37"])

    def test_missing_map_or_snapshot(self):
        self.assertEqual(self.run_map("reconcile").returncode, 2)
        os.remove(self.root / "docs/seo/map.md")
        self.write("docs/_local/seo/site/2026-10-06-links.csv", SNAP_HEADER)
        self.assertEqual(self.run_map("reconcile").returncode, 2)


NX_CORE = HEADER + "".join(f"q {c},ru,kyiv,{c},{i},unknown,,,\n" for c, i in (
    ("home-c", "commercial"), ("usa-c", "commercial"), ("obzory-c", "informational"), ("iptv-c", "informational")))
NX_MAP = "\n".join([
    "# Map", "", "## Site", "| lang | base_url | kb_prefix | source |", "|---|---|---|---|",
    "| ru | https://nx-p.com | /obzory/ /kak-smotret/ | manual 2026-10-01 |",
    "| ru | https://usa.nx-p.com | | manual 2026-10-01 |", "",
    "## Pages", "| page | kind | parent | cluster | lang | url | status |", "|---|---|---|---|---|---|---|",
    "| home | service | | home-c | ru | / | published |",
    "| usa | service | | usa-c | ru | https://usa.nx-p.com/ | published |",
    "| obzory | hub | | obzory-c | ru | /obzory/ | published |",
    "| iptv | question | obzory | iptv-c | ru | /kak-smotret/iptv/ | published |",
    "| avtor | expert | | | ru | /o-proekte/ | published |", "",
    "## Links", "| from | to | anchor | lang | reason |", "|---|---|---|---|---|",
    "| obzory | iptv | как смотреть iptv | ru | вопрос под обзорной |",
    "| iptv | obzory | обзоры | ru | вверх |",
    "| obzory | home | тв за границей | ru | к услуге |",
    "| iptv | usa | тв в сша | ru | к услуге страны |",
    "| usa | iptv | как смотреть iptv | ru | страна отдаёт вес |",
]) + "\n"


def nx_row(src, dst=""):
    return f"site-crawl,2026-10-07T10:00:00+03:00,,ru,{src},200,{dst},a\n"


class MultiHostTest(Base):
    def setUp(self):
        super().setUp()
        self.write("docs/seo/core.csv", NX_CORE)
        self.write("docs/seo/map.md", NX_MAP)

    def test_roots_on_two_hosts_pass_check(self):
        r = self.run_map("check", "--today", TODAY)
        self.assertEqual((r.returncode, r.stdout), (0, "страниц: 5 (опубликовано: 5), связей: 5\n"), r.stderr)

    def test_reconcile_compares_host_and_path(self):
        nx, usa = "https://nx-p.com", "https://usa.nx-p.com"
        rows = (nx_row(nx + "/", nx + "/obzory/") + nx_row(nx + "/obzory/", nx + "/kak-smotret/iptv/")
                + nx_row(nx + "/obzory/", nx + "/") + nx_row(nx + "/obzory/", nx + "/o-proekte/")
                + nx_row(nx + "/kak-smotret/iptv/", nx + "/obzory/") + nx_row(nx + "/kak-smotret/iptv/", usa + "/")
                + nx_row(nx + "/kak-smotret/iptv/", nx + "/o-proekte/") + nx_row(nx + "/o-proekte/"))
        self.write("docs/_local/seo/site/2026-10-06-links.csv", SNAP_HEADER + rows)
        r = self.run_map("reconcile")
        self.assertEqual(r.stdout.splitlines()[1:], ["  нет на сайте: usa → iptv «как смотреть iptv» (ru)",
                                                     "  нет на сайте: https://usa.nx-p.com/ — статус published, сайт: нет в снимке"])
        self.write("docs/_local/seo/site/2026-10-06-links.csv",
                   SNAP_HEADER + rows + nx_row(usa + "/", nx + "/kak-smotret/iptv/"))
        self.assertEqual(self.run_map("reconcile").stdout.splitlines()[1:], ["  расхождений нет"])


if __name__ == "__main__":
    unittest.main()
