"""templates/screens.html: a self-contained page per ~/.claude/rules/local-html-deliverables.md whose captions cite
real checklist items.

Run: pytest ~/.claude/skills/mobile-app/tests -q
"""
import re
import unittest

from common import CHECKLIST, TEMPLATE, read, tables

COMPONENTS = (".phone", ".sb", ".gest", ".tabs", ".badge", ".appbar", ".search", ".card", ".li", ".btn.p", ".btn.s",
              ".btn.g", ".btn.d", ".sheet", ".scrim", ".below", ".snack", ".banner", ".plan", ".center", ".splash")


class TemplateTest(unittest.TestCase):
    def setUp(self):
        self.text = read(TEMPLATE)

    def test_self_contained(self):
        self.assertTrue(self.text.startswith("<!doctype html>"))
        self.assertNotRegex(self.text, r"(src|href)=\"https?://")
        self.assertNotRegex(self.text, r"@import|url\(\s*['\"]?https?:")
        self.assertNotIn("fonts.googleapis", self.text)

    def test_header_carries_the_author_and_a_date(self):
        self.assertRegex(self.text, r"Автор: <b>Ruslan Novikov</b> · YYYY-MM-DD")
        self.assertIn('<meta name="author" content="Ruslan Novikov">', self.text)

    def test_tokens_and_both_themes(self):
        self.assertIn("replace from the project's visual system", self.text)
        for selector in (":root{", ':root:not([data-theme="light"])', ':root[data-theme="dark"]'):
            self.assertIn(selector, self.text)

    def test_theme_button_persists_in_try_catch_and_hides_in_print(self):
        head = self.text.split("</head>", 1)[0]
        self.assertIn("try{var t=localStorage.getItem('theme')", head)
        self.assertIn("try{localStorage.setItem('theme',n)}catch(e){}", self.text)
        self.assertIn('aria-label="Переключить тему"', self.text)
        self.assertIn("@media print{.btn-theme{display:none}}", self.text)

    def test_every_component_is_styled(self):
        css = self.text.split("<style>", 1)[1].split("</style>", 1)[0]
        for c in COMPONENTS:
            with self.subTest(component=c):
                self.assertIn(c + "{", css)

    def test_the_sheet_lives_below_the_media(self):
        for m in re.finditer(r'<div class="sheet"', self.text):
            before = self.text[:m.start()]
            self.assertGreater(before.rfind('<div class="below">'), before.rfind('<div class="phone">'),
                               "every sheet sits inside .below of its phone")

    def test_captions_cite_existing_items(self):
        ids = {r[0] for h, rows in tables(read(CHECKLIST)) if h[:1] == ["id"] for r in rows}
        cited = [i for span in re.findall(r'<span class="src">([^<]+)</span>', self.text)
                 for i in re.findall(r"[a-z-]+\.\d+", span)]
        self.assertTrue(cited)
        self.assertEqual([i for i in cited if i not in ids], [])

    def test_sample_content_is_marked_and_names_no_project(self):
        self.assertEqual(self.text.count('<span class="sample">пример</span>'), self.text.count("<figure>"))
        self.assertNotRegex(self.text.lower(), r"subglish|youtube|duolingo")


if __name__ == "__main__":
    unittest.main()
