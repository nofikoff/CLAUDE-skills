"""Tests for seo_audit.py — run: python3 -m unittest discover -s ~/.claude/skills/seo/tests -v"""
import csv
import datetime
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
SCRIPT = SKILL / "scripts" / "seo_audit.py"
CRAWL = SKILL / "scripts" / "site_crawl.py"
TODAY = "2026-10-20"
BASE = "https://example.com"
CRAWL_COLUMNS = ("source", "fetched_at", "geo", "lang", "from_url", "http_status", "to_url", "anchor")
GSC_COLUMNS = ("source", "fetched_at", "geo", "lang", "query", "page", "clicks", "impressions", "position", "start_date",
               "end_date")
CORE_COLUMNS = ("query", "lang", "geo", "cluster", "intent", "volume", "volume_source", "volume_date", "target_url")

DOMAIN = """# Domain

## Geography
| geo | location | lat | lng | source |
|---|---|---|---|---|
| kyiv | Kyiv, Ukraine | 50.4501 | 30.5234 | manual 2026-10-07 |

## Languages
| lang | source |
|---|---|
| uk | manual 2026-10-07 |

## Offer seeds
| seed | lang | service | source |
|---|---|---|---|
| татуювання | uk | tattoo | manual 2026-10-07 |

## Project constraints
| constraint | source |
|---|---|
| нет | manual 2026-10-07 |
"""

MAP = """# Map

## Site
| lang | base_url | kb_prefix | source |
|---|---|---|---|
| uk | https://example.com | /wiki/ | manual 2026-10-10 |

## Pages
| page | kind | parent | cluster | lang | url | status |
|---|---|---|---|---|---|---|
| svc | service | | | uk | /svc/ | published |

## Links
| from | to | anchor | lang | reason |
|---|---|---|---|---|
"""


def link(src, dst, anchor="", status="200", lang="uk"):
    return {"source": "site-crawl", "fetched_at": "2026-10-20T10:00:00+03:00", "geo": "", "lang": lang,
            "from_url": BASE + src, "http_status": status, "to_url": BASE + dst if dst else "", "anchor": anchor}


def site_rows():
    """One planted violation per rule internal-links.1–7; /clean/ carries none."""
    rows = [
        link("/", "/old/", "прайс"), link("/", "/moved/", "нове"), link("/", "/a/", "Читати далі"),
        link("/", "/svc/", "Ціни"), link("/", "/b/", "ціни"), link("/", "/target/", "татуювання"),
        link("/", "/donor/", "донор"), link("/", "/clean/", "чиста сторінка"), link("/", "/big/", "каталог"),
        link("/old/", "", status="404", lang=""),
        {**link("/moved/", "/new/", status="301", lang=""), "anchor": ""},
        link("/new/", "/", "головна"), link("/a/", "/", "головна"), link("/svc/", "/", "головна"),
        link("/b/", "/", "головна"), link("/target/", "/", "головна"), link("/donor/", "/", "головна"),
        link("/clean/", "/", "головна"), link("/lonely/", "/", "головна"),
    ]
    rows += [link("/big/", f"/p{i}/", f"p{i}") for i in range(151)]
    return rows


def gsc_row(query, path, impressions, position):
    return {"source": "gsc", "fetched_at": "2026-10-20T10:00:00+03:00", "geo": "", "lang": "", "query": query,
            "page": BASE + path, "clicks": "0", "impressions": str(impressions), "position": str(position),
            "start_date": "2026-07-19", "end_date": "2026-10-17"}


def write_csv(path, columns, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columns)
        w.writeheader()
        w.writerows(rows)


class Project(unittest.TestCase):
    script = SCRIPT

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "project"
        (self.root / "docs/seo").mkdir(parents=True)
        (self.root / "docs/seo/domain.md").write_text(DOMAIN, encoding="utf-8")
        (self.root / "docs/seo/map.md").write_text(MAP, encoding="utf-8")
        write_csv(self.root / "docs/seo/core.csv", CORE_COLUMNS,
                  [{"query": "татуювання ціна", "lang": "uk", "geo": "kyiv", "cluster": "service-a-price",
                    "intent": "commercial", "volume": "unknown", "volume_source": "", "volume_date": "",
                    "target_url": ""}])
        self.crawl_snapshot(site_rows())
        self.gsc_snapshot([gsc_row("татуювання ціна", "/target/", 300, 11), gsc_row("татуювання ціна", "/donor/", 50, 4),
                           gsc_row("інше", "/a/", 40, 2)])

    def crawl_snapshot(self, rows, date=TODAY):
        write_csv(self.root / f"docs/_local/seo/site/{date}-links.csv", CRAWL_COLUMNS, rows)

    def gsc_snapshot(self, rows, date=TODAY, site="example-com"):
        write_csv(self.root / f"docs/_local/seo/gsc/{date}-{site}.csv", GSC_COLUMNS, rows)

    def cli(self, *args, stdin=None):
        return subprocess.run([sys.executable, str(self.script), *args, "--root", str(self.root), "--today", TODAY]
                              if args[0] not in ("check-catalog", "groups") else [sys.executable, str(self.script), *args],
                              capture_output=True, text=True, input=stdin, timeout=60)

    def run_json(self, *extra):
        return self.run_group("internal-links", *extra)

    def run_group(self, group, *extra):
        r = self.cli("run", "--group", group, *extra)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def actions(self, data, action_type="code"):
        return json.dumps([{"key": f["key"], "action_type": action_type, "action": f"исправить {f['page']}"}
                           for f in data["findings"]], ensure_ascii=False)

    def render(self, actions, *extra):
        return self.cli("render", "--group", "internal-links", "--actions", "-", *extra, stdin=actions)

    def audit_path(self):
        return self.root / f"docs/seo/audits/{TODAY}-internal-links.md"


class CatalogCommandsTest(unittest.TestCase):
    def test_check_catalog_on_the_shipped_catalog_is_clean(self):
        r = subprocess.run([sys.executable, str(SCRIPT), "check-catalog"], capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)

    def test_groups(self):
        r = subprocess.run([sys.executable, str(SCRIPT), "groups"], capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout), (0, "internal-links\nlink-preview\n"), r.stderr)

    def test_unknown_command_is_a_usage_error(self):
        self.assertEqual(subprocess.run([sys.executable, str(SCRIPT), "nope"], capture_output=True).returncode, 2)


class FreshnessTest(Project):
    def test_reports_both_snapshots(self):
        r = self.cli("freshness", "--group", "internal-links")
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        self.assertEqual(out["crawl"], {"path": f"docs/_local/seo/site/{TODAY}-links.csv", "date": TODAY, "fresh": True})
        self.assertEqual(out["gsc"]["path"], f"docs/_local/seo/gsc/{TODAY}-example-com.csv")
        self.assertTrue(out["gsc"]["fresh"])

    def test_missing_snapshots(self):
        shutil.rmtree(self.root / "docs/_local")
        out = json.loads(self.cli("freshness", "--group", "internal-links").stdout)
        self.assertEqual(out["crawl"], {"path": None, "date": None, "fresh": False})


class RunTest(Project):
    def by_rule(self, data):
        return {f["rule"]: f for f in data["findings"]}

    def test_one_finding_per_planted_violation(self):
        data = self.run_json()
        got = sorted((f["rule"], f["page"], f["detail"]) for f in data["findings"])
        self.assertEqual(got, [
            ("internal-links.1", "/", "/old/"),
            ("internal-links.2", "/", "/moved/"),
            ("internal-links.3", "/lonely/", ""),
            ("internal-links.4", "/", "«читати далі» → /a/"),
            ("internal-links.5", "/", "«ціни» (uk)"),
            ("internal-links.6", "/target/", ""),
            ("internal-links.7", "/big/", ""),
        ])

    def test_severity_is_capped_by_evidence(self):
        f = self.by_rule(self.run_json())
        self.assertEqual({r: (f[r]["severity"], f[r]["evidence"]) for r in f}, {
            "internal-links.1": ("high", "A"), "internal-links.2": ("low", "A"), "internal-links.3": ("high", "A"),
            "internal-links.4": ("medium", "A"), "internal-links.5": ("low", "D"), "internal-links.6": ("medium", "C"),
            "internal-links.7": ("low", "D")})
        self.assertTrue(f["internal-links.6"]["remeasure"])
        self.assertEqual(f["internal-links.6"]["sources"], ["BOBBINK-CASE"])

    def test_key_and_pagerank(self):
        data = self.run_json()
        for f in data["findings"]:
            self.assertEqual(f["key"], f"{f['rule']}|{f['page']}|{f['detail']}")
        target = [p for p in data["pagerank"] if p["page"] == "/target/"]
        self.assertTrue(target and target[0]["delta"] > 0)

    def test_scope(self):
        sources = [s["source"] for s in self.run_json()["scope"]]
        self.assertEqual(sources, ["site-crawl", "gsc", "core", "map"])

    def test_deterministic(self):
        a = self.cli("run", "--group", "internal-links")
        b = self.cli("run", "--group", "internal-links")
        self.assertEqual(a.stdout, b.stdout)

    def test_without_gsc(self):
        data = self.run_json("--no-gsc")
        self.assertIn({"rule": "internal-links.6", "reason": "нет снимка Search Console"}, data["skipped"])
        self.assertNotIn("internal-links.6", self.by_rule(data))
        self.assertIn("internal-links.1", self.by_rule(data))

    def test_stale_gsc_is_absent(self):
        (self.root / f"docs/_local/seo/gsc/{TODAY}-example-com.csv").unlink()
        self.gsc_snapshot([gsc_row("татуювання ціна", "/target/", 300, 11)], date="2026-10-01")
        self.assertIn({"rule": "internal-links.6", "reason": "нет снимка Search Console"}, self.run_json()["skipped"])

    def test_gsc_of_another_property_is_ignored(self):
        (self.root / f"docs/_local/seo/gsc/{TODAY}-example-com.csv").unlink()
        self.gsc_snapshot([gsc_row("татуювання ціна", "/target/", 300, 11)], site="other-com")
        self.assertIn({"rule": "internal-links.6", "reason": "нет снимка Search Console"}, self.run_json()["skipped"])

    def test_without_core(self):
        (self.root / "docs/seo/core.csv").unlink()
        self.assertIn({"rule": "internal-links.6", "reason": "нет core.csv"}, self.run_json()["skipped"])

    def test_without_map(self):
        (self.root / "docs/seo/map.md").unlink()
        data = self.run_json()
        self.assertIn("нет map.md: страницы услуг не отмечены", data["scope"][0]["note"])
        self.assertFalse(any(p["service_loses"] for p in data["pagerank"]))

    def test_without_domain_stops(self):
        (self.root / "docs/seo/domain.md").unlink()
        r = self.cli("run", "--group", "internal-links")
        self.assertEqual(r.returncode, 3)
        self.assertIn("/seo domain", r.stderr)

    def test_stale_crawl_stops(self):
        (self.root / f"docs/_local/seo/site/{TODAY}-links.csv").unlink()
        self.crawl_snapshot(site_rows(), date="2026-10-17")
        r = self.cli("run", "--group", "internal-links")
        self.assertEqual(r.returncode, 3)
        self.assertIn("site_crawl.py", r.stderr)

    def test_second_host_of_the_site_is_measured_with_its_address(self):
        usa = "https://usa.example.com"
        site = MAP.replace("| uk | https://example.com | /wiki/ | manual 2026-10-10 |",
                           "| uk | https://example.com | /wiki/ | manual 2026-10-10 |\n| uk | https://usa.example.com | | manual 2026-10-10 |")
        (self.root / "docs/seo/map.md").write_text(
            site.replace("| svc | service | | | uk | /svc/ | published |",
                         "| svc | service | | | uk | /svc/ | published |\n| usa | service | | | uk | https://usa.example.com/ | published |"),
            encoding="utf-8")
        rows = site_rows() + [{**link("/clean/", ""), "to_url": usa + "/"},
                              {**link("/", "/svc/", "послуги"), "from_url": usa + "/"},
                              {**link("/", "/gone/", "x"), "from_url": usa + "/lonely/", "to_url": usa + "/gone/"},
                              {**link("/", "", status="404", lang=""), "from_url": usa + "/gone/"}]
        self.crawl_snapshot(rows)
        data = self.run_json("--no-gsc")
        pages = {(f["rule"], f["page"]) for f in data["findings"]}
        self.assertIn(("internal-links.1", usa + "/lonely/"), pages)
        self.assertIn(("internal-links.3", usa + "/lonely/"), pages)
        self.assertNotIn(("internal-links.3", usa + "/"), pages)
        self.assertNotIn(("internal-links.1", "/lonely/"), pages)
        r = self.render(self.actions(data), "--no-gsc")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(f"| {usa}/lonely/ |", self.audit_path().read_text(encoding="utf-8"))

    def test_unknown_group_is_a_usage_error(self):
        r = self.cli("run", "--group", "links")
        self.assertEqual(r.returncode, 2)
        self.assertIn("группы: internal-links", r.stderr)

    def test_service_is_marked_across_a_trailing_slash_difference(self):
        (self.root / "docs/seo/map.md").write_text(MAP.replace("| /svc/ |", "| /svc |"), encoding="utf-8")
        # /donor/ is the service's only source of weight, and the audit proposes a second link from it.
        rows = [r for r in site_rows() if r["from_url"] != BASE + "/donor/"
                and not (r["from_url"] == BASE + "/" and r["to_url"] == BASE + "/svc/")]
        self.crawl_snapshot(rows + [link("/donor/", "/svc/", "послуги")])
        losing = [p for p in self.run_json()["pagerank"] if p["service_loses"]]
        self.assertTrue(losing, "the service page /svc/ lost no notable weight in this fixture")
        self.assertEqual({p["page"] for p in losing}, {"/svc/"})

    def test_broken_gsc_snapshot_is_named_and_not_fresh(self):
        bad = gsc_row("татуювання ціна", "/target/", 300, 11)
        bad["position"] = "0.5"
        self.gsc_snapshot([bad, gsc_row("татуювання ціна", "/donor/", 50, 4)])
        scope = {s["source"]: s for s in self.run_json()["scope"]}
        self.assertIn("отброшен: нарушений схемы 1", scope["gsc"]["note"])
        out = json.loads(self.cli("freshness", "--group", "internal-links").stdout)
        self.assertEqual((out["gsc"]["fresh"], out["gsc"]["violations"]), (False, 1))

    def test_unreadable_snapshot_stops_with_a_reason(self):
        (self.root / f"docs/_local/seo/site/{TODAY}-links.csv").write_bytes(b"\xff\xfe\x00broken")
        r = self.cli("run", "--group", "internal-links")
        self.assertEqual(r.returncode, 3)
        self.assertIn("нечитаем: не UTF-8", r.stderr)
        self.assertNotIn("Traceback", r.stderr)

    def test_deterministic_across_hash_seeds(self):
        outs = []
        for seed in ("1", "2"):
            env = dict(os.environ, PYTHONHASHSEED=seed)
            outs.append(subprocess.run([sys.executable, str(self.script), "run", "--group", "internal-links",
                                        "--root", str(self.root), "--today", TODAY], capture_output=True, text=True,
                                       env=env, timeout=60).stdout)
        self.assertEqual(outs[0], outs[1])

    def test_an_audit_dated_before_the_registry_reads_still_runs(self):
        # The catalog is judged by the real date; --today dates the audit and its snapshots only.
        day = "2026-09-01"
        self.crawl_snapshot(site_rows(), date=day)
        r = subprocess.run([sys.executable, str(self.script), "run", "--group", "internal-links", "--root", str(self.root),
                            "--today", day, "--no-gsc"], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["date"], day)


class BrokenCatalogTest(Project):
    """A copy of the skill with a broken catalog: the working catalog is never touched."""

    def setUp(self):
        super().setUp()
        skill = Path(self._tmp.name) / "skill"
        shutil.copytree(SKILL / "scripts", skill / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(SKILL / "references", skill / "references")
        checklist = skill / "references" / "checklist.md"
        checklist.write_text(checklist.read_text(encoding="utf-8").replace("| GSC-INDEXING |", "| NOPE |"),
                             encoding="utf-8")
        self.script = skill / "scripts" / "seo_audit.py"

    def test_run_refuses(self):
        r = self.cli("run", "--group", "internal-links")
        self.assertEqual(r.returncode, 1)
        self.assertIn("нет источника NOPE", r.stderr)


class RenderTest(Project):
    def test_writes_the_file_with_sources(self):
        data = self.run_json()
        r = self.render(self.actions(data))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), f"docs/seo/audits/{TODAY}-internal-links.md")
        text = self.audit_path().read_text(encoding="utf-8")
        self.assertIn("| GSC-INDEXING | Page indexing report | https://support.google.com/webmasters/answer/7440203", text)
        self.assertIn("| BOBBINK-CASE |", text)
        self.assertEqual(text.count("| open |"), 7)

    def test_refuses_missing_unknown_and_bad_actions(self):
        data = self.run_json()
        actions = json.loads(self.actions(data))
        for broken, reason in ((actions[1:], "нет действия"),
                               (actions + [{"key": "x|/|", "action_type": "code", "action": "a"}], "нет такой находки"),
                               ([dict(actions[0], action_type="manual")] + actions[1:], "action_type"),
                               ([dict(actions[0], action="  ")] + actions[1:], "пустое action")):
            r = self.render(json.dumps(broken, ensure_ascii=False))
            self.assertEqual(r.returncode, 1, reason)
            self.assertIn(reason, r.stderr)
            self.assertFalse(self.audit_path().exists())

    def test_a_dated_slug_does_not_block_the_file(self):
        rows = site_rows() + [link("/", "/blog/2024-01-15-post/", "новина"), link("/blog/2024-01-15-post/", "", status="404", lang="")]
        self.crawl_snapshot(rows)
        data = self.run_json()
        self.assertIn(("internal-links.1", "/blog/2024-01-15-post/"), {(f["rule"], f["detail"]) for f in data["findings"]})
        r = self.render(self.actions(data))
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_a_broken_row_in_the_same_date_file_refuses_instead_of_losing_its_status(self):
        data = self.run_json()
        self.assertEqual(self.render(self.actions(data)).returncode, 0)
        path = self.audit_path()
        text = path.read_text(encoding="utf-8").replace("| open |", "| rejected: дорого | лишняя |", 1)
        path.write_text(text, encoding="utf-8")
        r = self.render(self.actions(data))
        self.assertEqual(r.returncode, 1)
        self.assertIn("не читаются", r.stderr)
        self.assertEqual(path.read_text(encoding="utf-8"), text)

    def test_model_cannot_change_severity(self):
        data = self.run_json()
        actions = [dict(a, severity="high", evidence="A") for a in json.loads(self.actions(data))]
        self.assertEqual(self.render(json.dumps(actions, ensure_ascii=False)).returncode, 0)
        text = self.audit_path().read_text(encoding="utf-8")
        self.assertIn("| internal-links.6 | medium | C |", text)


class StatusLifecycleTest(Project):
    def edit_status(self, rule, status):
        path = self.audit_path()
        lines = path.read_text(encoding="utf-8").splitlines()
        for i, line in enumerate(lines):
            if f"| {rule} |" in line and line.endswith("| open |"):
                lines[i] = line[: -len("| open |")] + f"| {status} |"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def test_statuses_survive_a_same_date_render(self):
        data = self.run_json()
        self.assertEqual(self.render(self.actions(data)).returncode, 0)
        self.edit_status("internal-links.1", f"applied {TODAY}")
        self.edit_status("internal-links.6", "rejected: без причины")
        self.assertEqual(self.render(self.actions(data)).returncode, 0)
        text = self.audit_path().read_text(encoding="utf-8")
        self.assertIn(f"| applied {TODAY} |", text)
        self.assertIn("| rejected: без причины |", text)
        self.assertEqual(text.count("| open |"), 5)

    def test_applied_row_stays_when_its_finding_is_gone(self):
        data = self.run_json()
        self.assertEqual(self.render(self.actions(data)).returncode, 0)
        self.edit_status("internal-links.1", f"applied {TODAY}")
        fixed = [r for r in site_rows() if r["to_url"] != BASE + "/old/" and r["from_url"] != BASE + "/old/"]
        self.crawl_snapshot(fixed)
        data = self.run_json()
        self.assertNotIn("internal-links.1", {f["rule"] for f in data["findings"]})
        self.assertEqual(self.render(self.actions(data)).returncode, 0)
        rows = [l for l in self.audit_path().read_text(encoding="utf-8").splitlines() if "| internal-links." in l]
        self.assertTrue(rows[-1].startswith("| 7 | internal-links.1 |"), rows[-1])
        self.assertTrue(rows[-1].endswith(f"| applied {TODAY} |"))


class Server:
    def __init__(self, routes):
        server = self
        self.routes = routes

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                status, body, headers = server.routes.get(self.path, (404, "nope", {}))
                headers = dict(headers)
                data = body if isinstance(body, bytes) else body.encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", headers.pop("Content-Type", "text/html; charset=utf-8"))
                for k, v in headers.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class EndToEndTest(Project):
    """The real crawler against a local site, then the audit over its snapshot."""

    def test_crawler_snapshot_feeds_the_audit(self):
        def page(body):
            return 200, f'<!doctype html><html lang="uk"><body>{body}</body></html>', {}
        server = Server({
            "/": page('<a href="/old/">прайс</a><a href="/moved/">нове</a><a href="/clean/">чиста</a>'),
            "/old/": (404, "nope", {}),
            "/moved/": (301, "", {"Location": "/new/"}),
            "/new/": page('<a href="/">головна</a>'),
            "/clean/": page('<a href="/">головна</a>'),
        })
        self.addCleanup(server.close)
        shutil.rmtree(self.root / "docs/_local")
        r = subprocess.run([sys.executable, str(CRAWL), "--base-url", server.url, "--root", str(self.root),
                            "--today", TODAY, "--pause", "0"], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        rules = {(f["rule"], f["detail"]) for f in self.run_json()["findings"]}
        self.assertIn(("internal-links.1", "/old/"), rules)
        self.assertIn(("internal-links.2", "/moved/"), rules)
        self.assertNotIn("internal-links.3", {rule for rule, _ in rules})

    def test_link_preview_finds_one_page_per_rule(self):
        """SC-001 of package 020: no image, a 404 image, a narrow image, a foreign image — three findings."""
        def page(body, image=""):
            head = f'<meta property="og:image" content="{image}">' if image else ""
            return 200, f'<!doctype html><html lang="uk"><head>{head}</head><body>{body}</body></html>', {}
        server = Server({
            "/": page('<a href="/a/">a</a><a href="/b/">b</a><a href="/c/">c</a>'),
            "/a/": page("a", "/missing.png"),
            "/b/": page("b", "/small.png"),
            "/c/": page("c", "https://img.example.invalid/vi/x/0.jpg"),
            "/small.png": (200, png(600, 315), {"Content-Type": "image/png"}),
        })
        self.addCleanup(server.close)
        shutil.rmtree(self.root / "docs/_local")
        r = subprocess.run([sys.executable, str(CRAWL), "--base-url", server.url, "--root", str(self.root),
                            "--today", TODAY, "--pause", "0"], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        data = self.run_group("link-preview")
        got = sorted((f["rule"], f["page"], f["severity"]) for f in data["findings"])
        self.assertEqual(got, [("link-preview.1", "/", "high"), ("link-preview.2", "/a/", "high"),
                               ("link-preview.3", "/b/", "medium")])
        self.assertEqual(data["skipped"], [])
        self.assertEqual([s["source"] for s in data["scope"]][:2], ["site-crawl", "site-crawl-pages"])
        rendered = self.cli("render", "--group", "link-preview", "--actions", "-", stdin=self.actions(data))
        self.assertEqual(rendered.returncode, 0, rendered.stdout + rendered.stderr)


def png(width, height):
    return (b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR" + width.to_bytes(4, "big") + height.to_bytes(4, "big")
            + b"\x08\x02\x00\x00\x00\x00\x00\x00\x00")


PAGES_COLUMNS = ("source", "fetched_at", "geo", "lang", "url", "http_status", "og_image", "og_image_status",
                 "og_image_type", "og_image_width", "og_image_height", "og_image_location")


def facts_row(path, image="", status="", width=""):
    return {"source": "site-crawl", "fetched_at": "2026-10-20T10:00:00+03:00", "geo": "", "lang": "uk",
            "url": BASE + path, "http_status": "200", "og_image": image, "og_image_status": status,
            "og_image_type": "image/png" if status == "200" else "", "og_image_width": width,
            "og_image_height": "315" if width else "", "og_image_location": ""}


class PageFactsInputTest(Project):
    """The crawl's page facts as an input: same date as the links snapshot, used only by a group that reads it."""

    def pages_snapshot(self, rows, date=TODAY):
        write_csv(self.root / f"docs/_local/seo/site/{date}-pages.csv", PAGES_COLUMNS, rows)

    def test_snapshot_without_page_facts_skips_the_group_with_a_reason(self):
        data = self.run_group("link-preview")
        self.assertEqual(data["findings"], [])
        self.assertEqual({(s["rule"], s["reason"]) for s in data["skipped"]},
                         {(f"link-preview.{n}", "нет файла страниц обхода") for n in (1, 2, 3)})
        self.assertNotIn("site-crawl-pages", [s["source"] for s in data["scope"]])

    def test_internal_links_neither_reads_nor_lists_the_page_facts(self):
        before = self.run_json()
        self.pages_snapshot([facts_row("/")])
        after = self.run_json()
        self.assertEqual(after["findings"], before["findings"])
        self.assertEqual(after["scope"], before["scope"])

    def test_page_facts_of_another_date_are_another_crawl(self):
        self.pages_snapshot([facts_row("/")], date="2026-10-19")
        self.assertEqual(len(self.run_group("link-preview")["skipped"]), 3)

    def test_broken_page_facts_are_discarded_and_named(self):
        self.pages_snapshot([{**facts_row("/"), "http_status": "404"}])
        data = self.run_group("link-preview")
        self.assertEqual(len(data["skipped"]), 3)
        pages = next(s for s in data["scope"] if s["source"] == "site-crawl-pages")
        self.assertEqual(pages["note"], "отброшен: нарушений схемы 1 — правила файла страниц пропущены")

    def test_freshness_of_link_preview_requires_the_page_facts(self):
        out = json.loads(self.cli("freshness", "--group", "link-preview").stdout)
        self.assertEqual((out["crawl"]["fresh"], out["crawl"]["pages"]), (False, None))
        self.pages_snapshot([facts_row("/")])
        out = json.loads(self.cli("freshness", "--group", "link-preview").stdout)
        self.assertEqual((out["crawl"]["fresh"], out["crawl"]["pages"]),
                         (True, f"docs/_local/seo/site/{TODAY}-pages.csv"))
        self.assertNotIn("pages", json.loads(self.cli("freshness", "--group", "internal-links").stdout)["crawl"])


if __name__ == "__main__":
    unittest.main()
