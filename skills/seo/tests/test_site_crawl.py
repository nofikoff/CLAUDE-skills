"""Tests for site_crawl.py against a local HTTP server — run: python3 -m unittest discover -s ~/.claude/skills/seo/tests -v"""
import csv
import gzip
import http.server
import subprocess
import sys
import tempfile
import struct
import threading
import time
import unittest
import urllib.parse
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "site_crawl.py"
TODAY = "2026-10-10"
SNAPSHOT = f"docs/_local/seo/site/{TODAY}-links.csv"
PAGES = f"docs/_local/seo/site/{TODAY}-pages.csv"


def html(body, lang="uk", head=""):
    return f'<!doctype html><html lang="{lang}"><head>{head}</head><body>{body}</body></html>'


def og(content, attr="property"):
    return f'<meta {attr}="og:image" content="{content}">'


def png(width, height):
    ihdr = struct.pack(">II", width, height) + b"\x08\x02\x00\x00\x00"
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + ihdr + b"\x00\x00\x00\x00"


def gif(width, height):
    return b"GIF89a" + struct.pack("<HH", width, height) + b"\x00\x00\x00"


def webp(kind, width, height):
    if kind == "VP8 ":
        data = b"\x00\x00\x00" + b"\x9d\x01\x2a" + struct.pack("<HH", width, height)
    elif kind == "VP8L":
        bits = (width - 1) | ((height - 1) << 14)
        data = b"\x2f" + struct.pack("<I", bits)
    else:
        data = b"\x00\x00\x00\x00" + (width - 1).to_bytes(3, "little") + (height - 1).to_bytes(3, "little")
    chunk = kind.encode() + struct.pack("<I", len(data)) + data
    return b"RIFF" + struct.pack("<I", 4 + len(chunk)) + b"WEBP" + chunk


def jpeg(width, height, sof=0xC0, app=b"Exif\x00\x00" + b"\x00" * 2000):
    app1 = b"\xff\xe1" + struct.pack(">H", len(app) + 2) + app
    frame = b"\x08" + struct.pack(">HH", height, width) + b"\x03\x01\x22\x00"
    return b"\xff\xd8" + app1 + bytes([0xFF, sof]) + struct.pack(">H", len(frame) + 2) + frame + b"\xff\xd9"


class Server:
    """Routes: path → (status, body[, headers]) or a callable(handler) for slow / stateful answers."""

    def __init__(self, routes):
        self.routes = routes
        self.requests = []
        server = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                server.requests.append(self.path)
                route = server.routes.get(self.path, (404, "not found"))
                if callable(route):
                    route = route(self)
                    if route is None:
                        return
                status, body = route[0], route[1]
                headers = route[2] if len(route) > 2 else {}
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


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.server = None

    def tearDown(self):
        if self.server:
            self.server.close()
        self._tmp.cleanup()

    def serve(self, routes):
        self.server = Server(routes)
        return self.server.url

    def crawl(self, *args, base=None):
        cmd = [sys.executable, str(SCRIPT), "--base-url", base or self.server.url, "--root", str(self.root),
               "--today", TODAY, "--pause", "0", *args]
        return subprocess.run(cmd, capture_output=True, text=True, timeout=60)

    def rows(self, rel=SNAPSHOT):
        with (self.root / rel).open(encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))

    def pages(self):
        """Page facts keyed by the page's path on the test server."""
        u = self.server.url
        return {r["url"].replace(u, ""): r for r in self.rows(PAGES)}

    def edges(self):
        u = self.server.url
        return {(r["from_url"].replace(u, ""), r["to_url"].replace(u, "")) for r in self.rows()}


class CrawlTest(Base):
    def test_robots_sitemap_links_and_snapshot_columns(self):
        u = self.serve({})
        self.server.routes.update({
            "/robots.txt": (200, f"User-agent: *\nDisallow: /private/\nSitemap: {u}/sitemap.xml\n", {"Content-Type": "text/plain"}),
            "/sitemap.xml": (200, f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>{u}/wiki/</loc></url>'
                                  f'<url><loc>{u}/private/x</loc></url></urlset>', {"Content-Type": "application/xml"}),
            "/": (200, html('<a href="/service-a/">Татуювання <b>ціни</b></a> <a href="https://other.example/x">out</a>')),
            "/wiki/": (200, html('<a href="/service-a/?utm=1#top">  ціни   на татуювання </a><a href="/private/x">p</a>')),
            "/service-a/": (200, html('<a href="/wiki/"><img src="i.png" alt="база знань"></a>')),
        })
        r = self.crawl()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, f"снимок: {SNAPSHOT}\nфакты страниц: {PAGES}\nстраниц: 3\nне обойдено: 0\n"
                                   "картинок превью: 0\n")
        self.assertNotIn("/private/x", self.server.requests)
        rows = self.rows()
        self.assertEqual(list(rows[0].keys()), ["source", "fetched_at", "geo", "lang", "from_url", "http_status", "to_url", "anchor"])
        self.assertTrue(all(r["source"] == "site-crawl" and r["geo"] == "" and r["lang"] == "uk" for r in rows))
        self.assertRegex(rows[0]["fetched_at"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{2}:\d{2}$")
        self.assertEqual(self.edges(), {("/", "/service-a/"), ("/wiki/", "/service-a/"), ("/wiki/", "/private/x"), ("/service-a/", "/wiki/")})
        anchors = {r["anchor"] for r in rows}
        self.assertEqual(anchors, {"Татуювання ціни", "ціни на татуювання", "p", "база знань"})

    def test_cyrillic_path_goes_out_percent_encoded_and_is_one_address(self):
        # delta.example 2026-11-22: Yoast lists raw Cyrillic paths, page links carry the lowercase-escaped form.
        u = self.serve({})
        wire = urllib.parse.quote("/послуга-б/")
        self.server.routes.update({
            "/sitemap.xml": (200, f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>{u}/послуга-б/</loc></url></urlset>',
                             {"Content-Type": "application/xml"}),
            "/": (200, html(f'<a href="{wire.lower()}">послуга</a>')),
            wire: (200, html('<a href="/">головна</a>')),
        })
        r = self.crawl()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.server.requests.count(wire), 1)
        self.assertEqual(self.edges(), {("/", "/послуга-б/"), ("/послуга-б/", "/")})

    def test_no_robots_no_sitemap_follows_links_from_home(self):
        self.serve({"/": (200, html('<a href="/a/">a</a>')), "/a/": (200, html('<a href="/b/">b</a>')), "/b/": (200, html("x"))})
        r = self.crawl()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.edges(), {("/", "/a/"), ("/a/", "/b/"), ("/b/", "")})

    def test_sitemap_index_with_gzipped_child(self):
        u = self.serve({})
        child = f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>{u}/deep/</loc></url></urlset>'
        self.server.routes.update({
            "/sitemap.xml": (200, f'<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><sitemap><loc>{u}/s1.xml.gz</loc></sitemap></sitemapindex>',
                             {"Content-Type": "application/xml"}),
            "/s1.xml.gz": (200, gzip.compress(child.encode()), {"Content-Type": "application/gzip"}),
            "/": (200, html("home")),
            "/deep/": (200, html("deep")),
        })
        r = self.crawl()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("/deep/", self.server.requests)

    def test_404_page_foreign_redirect_www_and_non_html(self):
        u = self.serve({})
        www = u.replace("127.0.0.1", "www.127.0.0.1")
        self.server.routes.update({
            "/": (200, html(f'<a href="/gone/">g</a><a href="/out/">o</a><a href="{www}/same/">w</a><a href="/doc.pdf">d</a>')),
            "/gone/": (404, "nope"),
            "/out/": (301, "", {"Location": "https://other.example/landing"}),
            "/same/": (200, html("same")),
            "/doc.pdf": (200, b"%PDF", {"Content-Type": "application/pdf"}),
        })
        r = self.crawl()
        self.assertEqual(r.returncode, 0, r.stderr)
        status = {r["from_url"].replace(u, ""): r["http_status"] for r in self.rows()}
        self.assertEqual(status["/gone/"], "404")
        self.assertEqual(status["/out/"], "301")
        self.assertEqual(status["/doc.pdf"], "200")
        self.assertIn(("/", "/same/"), self.edges())
        self.assertNotIn("/landing", self.server.requests)

    def test_limit_is_a_finished_pass(self):
        self.serve({"/": (200, html("".join(f'<a href="/p{i}/">{i}</a>' for i in range(6))))})
        r = self.crawl("--limit", "3")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("страниц: 3\nне обойдено: 4\n", r.stdout)
        self.assertTrue((self.root / SNAPSHOT).is_file())

    def test_internal_redirect_is_a_3xx_row_and_its_target_is_crawled(self):
        self.serve({
            "/": (200, html('<a href="/old/">стара</a>')),
            "/old/": (301, "", {"Location": "/new/"}),
            "/new/": (200, html("нова")),
        })
        r = self.crawl()
        self.assertEqual(r.returncode, 0, r.stderr)
        u = self.server.url
        rows = {(x["from_url"].replace(u, ""), x["to_url"].replace(u, "")): x for x in self.rows()}
        self.assertIn(("/", "/old/"), rows)
        redirect = rows[("/old/", "/new/")]
        self.assertEqual((redirect["http_status"], redirect["anchor"], redirect["lang"]), ("301", "", ""))
        self.assertIn("/new/", self.server.requests)
        self.assertEqual(self.server.requests.count("/new/"), 1)

    def test_redirect_without_location_is_one_row(self):
        self.serve({"/": (200, html('<a href="/odd/">o</a>')), "/odd/": (302, "")})
        r = self.crawl()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(("/odd/", ""), self.edges())

    def test_robots_behind_a_redirect_is_still_read(self):
        self.serve({
            "/robots.txt": (301, "", {"Location": "/robots2.txt"}),
            "/robots2.txt": (200, "User-agent: *\nDisallow: /private/\n", {"Content-Type": "text/plain"}),
            "/": (200, html('<a href="/private/x">p</a>')),
        })
        r = self.crawl()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("/robots2.txt", self.server.requests)
        self.assertNotIn("/private/x", self.server.requests)

    def test_two_base_urls_of_one_host_crawled_once(self):
        u = self.serve({"/": (200, html("x"))})
        r = self.crawl("--base-url", u.replace("127.0.0.1", "www.127.0.0.1"), base=u)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.server.requests.count("/"), 1)


MAIN, USA = "https://main.example.test", "https://usa.example.test"


class HostMapTest(Base):
    """A build not yet deployed: requests go to local servers, the snapshot keeps production addresses."""

    def setUp(self):
        super().setUp()
        self.main = Server({
            "/robots.txt": (200, f"User-agent: *\nDisallow: /go/\nSitemap: {MAIN}/sitemap.xml\n", {"Content-Type": "text/plain"}),
            "/sitemap.xml": (200, f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>{MAIN}/obzory/</loc></url></urlset>',
                             {"Content-Type": "application/xml"}),
            "/": (200, html(f'<a href="/kontakty">контакты</a><a href="{USA}/">США</a>'
                            '<a href="https://france.example.test/">Франция</a><a href="/go/?to=trial">trial</a>', "ru")),
            "/obzory/": (200, html(f'<a href="{MAIN}/">главная</a>', "ru")),
            "/kontakty": (301, "", {"Location": "/kontakty/"}),
            "/kontakty/": (200, html("контакты", "ru")),
        })
        self.usa = Server({
            "/robots.txt": (200, f"User-agent: *\nDisallow: /go/\nSitemap: {USA}/sitemap.xml\n", {"Content-Type": "text/plain"}),
            "/sitemap.xml": (200, f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>{USA}/</loc></url></urlset>',
                             {"Content-Type": "application/xml"}),
            "/": (200, html(f'<a href="{MAIN}/obzory/">обзоры</a><a href="/">домой</a>', "ru")),
        })

    def tearDown(self):
        self.main.close()
        self.usa.close()
        super().tearDown()

    def crawl_both(self, *extra):
        cmd = [sys.executable, str(SCRIPT), "--base-url", MAIN, "--base-url", USA,
               "--host-map", f"{MAIN}={self.main.url}", "--host-map", f"{USA}={self.usa.url}",
               "--root", str(self.root), "--today", TODAY, "--pause", "0", *extra]
        return subprocess.run(cmd, capture_output=True, text=True, timeout=60)

    def test_snapshot_keeps_production_addresses(self):
        r = self.crawl_both()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("страниц: 5\n", r.stdout)
        rows = self.rows()
        addresses = [r["from_url"] for r in rows] + [r["to_url"] for r in rows if r["to_url"]]
        self.assertTrue(all(a.startswith((MAIN + "/", USA + "/")) for a in addresses), addresses)
        edges = {(r["from_url"], r["to_url"]) for r in rows}
        self.assertIn((MAIN + "/", USA + "/"), edges)
        self.assertIn((USA + "/", MAIN + "/obzory/"), edges)
        self.assertIn((MAIN + "/kontakty", MAIN + "/kontakty/"), edges)
        self.assertEqual(rows[0]["from_url"], MAIN + "/")

    def test_robots_and_sitemaps_come_from_the_local_build(self):
        self.assertEqual(self.crawl_both().returncode, 0)
        for server in (self.main, self.usa):
            self.assertIn("/robots.txt", server.requests)
            self.assertIn("/sitemap.xml", server.requests)
        self.assertNotIn("/go/?to=trial", self.main.requests)
        self.assertEqual(self.main.requests.count("/obzory/"), 1)

    def test_preview_image_comes_from_the_local_build_and_keeps_its_production_address(self):
        self.main.routes["/obzory/"] = (200, html("обзоры", "ru", og(f"{MAIN}/og.png")))
        self.main.routes["/og.png"] = (200, png(1200, 630), {"Content-Type": "image/png"})
        self.assertEqual(self.crawl_both().returncode, 0)
        facts = {r["url"]: r for r in self.rows(PAGES)}
        self.assertTrue(all(url.startswith((MAIN + "/", USA + "/")) for url in facts), list(facts))
        row = facts[MAIN + "/obzory/"]
        self.assertEqual((row["og_image"], row["og_image_status"], row["og_image_width"]), (f"{MAIN}/og.png", "200", "1200"))
        self.assertEqual(self.main.requests.count("/og.png"), 1)

    def test_mapping_must_name_a_base_url_host(self):
        for value in (f"https://france.example.test={self.main.url}", f"{MAIN}", f"{MAIN}=127.0.0.1:1"):
            with self.subTest(value=value):
                r = subprocess.run([sys.executable, str(SCRIPT), "--base-url", MAIN, "--host-map", value,
                                    "--root", str(self.root)], capture_output=True, text=True)
                self.assertEqual(r.returncode, 2, r.stderr)

    def test_two_hosts_on_one_local_address_refused(self):
        r = subprocess.run([sys.executable, str(SCRIPT), "--base-url", MAIN, "--base-url", USA,
                            "--host-map", f"{MAIN}={self.main.url}", "--host-map", f"{USA}={self.main.url}",
                            "--root", str(self.root)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2, r.stderr)


class StopTest(Base):
    def assertStopped(self, routes, what, *args):
        self.serve(routes)
        r = self.crawl(*args)
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn("остановка:", r.stderr)
        self.assertIn(what, r.stderr)
        self.assertIn("нужно от автора:", r.stderr)
        self.assertFalse((self.root / SNAPSHOT).exists())
        self.assertFalse((self.root / PAGES).exists())

    def test_429_on_second_page(self):
        self.assertStopped({"/": (200, html('<a href="/a/">a</a>')), "/a/": (429, "slow down")}, "429")

    def test_500(self):
        self.assertStopped({"/": (500, "boom")}, "500")

    def test_401_on_home(self):
        self.assertStopped({"/": (401, "auth")}, "401")

    def test_403_on_robots(self):
        self.assertStopped({"/robots.txt": (403, "no"), "/": (200, html("x"))}, "403")

    def test_timeout(self):
        def slow(handler):
            time.sleep(2)
            return 200, html("late")
        self.assertStopped({"/": slow}, "нет ответа", "--timeout", "0.5")


class PageFactsTest(Base):
    """The second file of the pass (ADR-061): one row per 200 HTML page, its first og:image and that image's facts."""

    def test_rows_only_for_200_html_pages_and_links_snapshot_untouched(self):
        u = self.serve({
            "/": (200, html('<a href="/a">a</a><a href="/r">r</a><a href="/gone">g</a><a href="/f.pdf">f</a>',
                            head=og("/img/og.png"))),
            "/a": (200, html('<a href="/">home</a>', "en")),
            "/r": (301, "", {"Location": "/a"}),
            "/gone": (404, "no"),
            "/f.pdf": (200, "%PDF", {"Content-Type": "application/pdf"}),
            "/img/og.png": (200, png(1200, 630), {"Content-Type": "image/png"}),
        })
        r = self.crawl()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("картинок превью: 1\n", r.stdout)
        facts = self.pages()
        self.assertEqual(set(facts), {"/", "/a"})
        home = facts["/"]
        self.assertEqual(list(home.keys()), ["source", "fetched_at", "geo", "lang", "url", "http_status", "og_image",
                                             "og_image_status", "og_image_type", "og_image_width", "og_image_height",
                                             "og_image_location"])
        self.assertEqual({k: home[k] for k in ("source", "geo", "lang", "http_status", "og_image", "og_image_status",
                                               "og_image_type", "og_image_width", "og_image_height", "og_image_location")},
                         {"source": "site-crawl", "geo": "", "lang": "uk", "http_status": "200",
                          "og_image": f"{u}/img/og.png", "og_image_status": "200", "og_image_type": "image/png",
                          "og_image_width": "1200", "og_image_height": "630", "og_image_location": ""})
        self.assertEqual(facts["/a"]["og_image"], "")
        self.assertEqual(facts["/a"]["lang"], "en")
        links = self.rows()
        self.assertEqual(list(links[0].keys()), ["source", "fetched_at", "geo", "lang", "from_url", "http_status", "to_url", "anchor"])
        self.assertFalse(any("/img/" in row["from_url"] + row["to_url"] for row in links))

    def test_first_declaration_counts_and_name_attribute_is_read(self):
        u = self.serve({"/": (200, html("x", head=og(" ", "property") + og(" /a.png ", "name").replace("og:image", "OG:Image")
                                                  + og("/b.png"))),
                        "/a.png": (200, gif(1200, 630), {"Content-Type": "image/gif"})})
        self.assertEqual(self.crawl().returncode, 0)
        self.assertEqual(self.pages()["/"]["og_image"], f"{u}/a.png")
        self.assertNotIn("/b.png", self.server.requests)

    def test_data_uri_is_no_preview_image(self):
        self.serve({"/": (200, html("x", head=og("data:image/png;base64,AAAA")))})
        self.assertEqual(self.crawl().returncode, 0)
        self.assertEqual(self.pages()["/"]["og_image"], "")

    def test_shared_image_is_fetched_once(self):
        self.serve({
            "/": (200, html('<a href="/a">a</a><a href="/b">b</a>', head=og("/og.png"))),
            "/a": (200, html("a", head=og("/og.png"))),
            "/b": (200, html("b", head=og("/og.png"))),
            "/og.png": (200, png(1200, 630), {"Content-Type": "image/png"}),
        })
        r = self.crawl()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.server.requests.count("/og.png"), 1)
        self.assertEqual({row["og_image_width"] for row in self.pages().values()}, {"1200"})

    def test_failed_images_are_facts_not_stops(self):
        self.serve({
            "/": (200, html('<a href="/a">a</a><a href="/b">b</a>', head=og("/missing.png"))),
            "/a": (200, html("a", head=og("/boom.png"))),
            "/b": (200, html("b", head=og("/page.png"))),
            "/missing.png": (404, "no"),
            "/boom.png": (500, "boom"),
            "/page.png": (200, html("not an image")),
        })
        r = self.crawl()
        self.assertEqual(r.returncode, 0, r.stderr)
        facts = self.pages()
        self.assertEqual((facts["/"]["og_image_status"], facts["/"]["og_image_type"]), ("404", ""))
        self.assertEqual(facts["/a"]["og_image_status"], "500")
        self.assertEqual((facts["/b"]["og_image_status"], facts["/b"]["og_image_type"], facts["/b"]["og_image_width"]),
                         ("200", "text/html", ""))

    def test_image_429_stops_the_crawl(self):
        self.serve({"/": (200, html("x", head=og("/og.png"))), "/og.png": (429, "slow down")})
        r = self.crawl()
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn("429", r.stderr)
        self.assertFalse((self.root / SNAPSHOT).exists())
        self.assertFalse((self.root / PAGES).exists())

    def test_foreign_image_is_recorded_not_requested(self):
        self.serve({"/": (200, html("x", head=og("https://img.example.invalid/vi/x/0.jpg")))})
        r = self.crawl()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("картинок превью: 0\n", r.stdout)
        row = self.pages()["/"]
        self.assertEqual((row["og_image"], row["og_image_status"]), ("https://img.example.invalid/vi/x/0.jpg", ""))

    def test_redirects_inside_the_site_are_followed_and_off_site_ones_recorded(self):
        u = self.serve({
            "/": (200, html('<a href="/a">a</a>', head=og("/moved.png"))),
            "/a": (200, html("a", head=og("/cdn.png"))),
            "/moved.png": (302, "", {"Location": "/og.png"}),
            "/og.png": (200, png(1200, 630), {"Content-Type": "image/png"}),
            "/cdn.png": (302, "", {"Location": "https://cdn.example.invalid/og.png"}),
        })
        self.assertEqual(self.crawl().returncode, 0)
        facts = self.pages()
        self.assertEqual((facts["/"]["og_image"], facts["/"]["og_image_status"], facts["/"]["og_image_width"]),
                         (f"{u}/moved.png", "200", "1200"))
        self.assertEqual((facts["/a"]["og_image_status"], facts["/a"]["og_image_location"]),
                         ("302", "https://cdn.example.invalid/og.png"))


class ImageSizeTest(Base):
    """Width and height come from the head of the file; an unknown format leaves them empty (`IMAGE_HEAD_BYTES`)."""

    def size_of(self, body, ctype):
        self.serve({"/": (200, html("x", head=og("/img"))), "/img": (200, body, {"Content-Type": ctype})})
        self.assertEqual(self.crawl().returncode, 0)
        row = self.pages()["/"]
        return row["og_image_width"], row["og_image_height"]

    def test_formats(self):
        cases = [
            (png(600, 315), "image/png", ("600", "315")),
            (gif(1200, 630), "image/gif", ("1200", "630")),
            (webp("VP8 ", 1200, 630), "image/webp", ("1200", "630")),
            (webp("VP8L", 1201, 631), "image/webp", ("1201", "631")),
            (webp("VP8X", 2400, 1260), "image/webp", ("2400", "1260")),
            (jpeg(1200, 630), "image/jpeg", ("1200", "630")),
            (jpeg(1600, 900, sof=0xC2), "image/jpeg", ("1600", "900")),
        ]
        for body, ctype, want in cases:
            with self.subTest(ctype=ctype, want=want):
                self.assertEqual(self.size_of(body, ctype), want)
                self.server.close()
                self.server = None

    def test_unknown_or_truncated_leaves_size_empty(self):
        for body, ctype in ((b"<svg xmlns='http://www.w3.org/2000/svg'/>", "image/svg+xml"),
                            (b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00", "image/jpeg")):
            with self.subTest(ctype=ctype):
                self.assertEqual(self.size_of(body, ctype), ("", ""))
                self.server.close()
                self.server = None


class SameAddressTest(unittest.TestCase):
    """A redirect that only changes scheme or `www.` points at itself once normalized, so it is followed, not recorded."""

    def setUp(self):
        sys.path.insert(0, str(SCRIPT.parent))
        import site_crawl
        self.mod = site_crawl
        self.site = site_crawl.Site("https://example.com")

    def test_www_and_scheme_changes_are_the_same_address(self):
        for new in ("https://www.example.com/a/", "http://example.com/a/", "http://www.example.com/a/"):
            self.assertTrue(self.mod.same_address(self.site, "https://example.com/a/", new), new)

    def test_other_path_or_host_is_not(self):
        self.assertFalse(self.mod.same_address(self.site, "https://example.com/a/", "https://example.com/b/"))
        self.assertFalse(self.mod.same_address(self.site, "https://example.com/a/", "https://other.com/a/"))


class ArgsTest(Base):
    def test_bad_base_url_is_usage_error(self):
        r = subprocess.run([sys.executable, str(SCRIPT), "--base-url", "example.com", "--root", str(self.root)],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main()
