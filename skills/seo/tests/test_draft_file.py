"""Tests for draft_file.py — run: python3 -m unittest discover -s ~/.claude/skills/seo/tests -v"""
import datetime
import re
import sys
import tempfile
import unittest
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "scripts"))
import article_fixtures as fx  # noqa: E402
import brief_file  # noqa: E402
import draft_file  # noqa: E402
import map_file  # noqa: E402

DRAFT = fx.draft_md()
INTRO = ("Русское телевидение на Smart TV LG и Samsung смотрят через приложение с плейлистом. "
         "Какой способ работает на вашей модели, зависит от каталога телевизора.")
PARAGRAPH = ("Приложение ставится из файла на флешке: файл копируется на накопитель, накопитель вставляется в телевизор, "
             "а установка запускается из меню.")
DESCRIPTION = "Какой способ работает на LG и Samsung, где каналы закрыты по IP и чем он отличается от списка бесплатных приложений."
TODAY = datetime.date.fromisoformat(fx.TODAY)


def line_of(text, start):
    return next(n for n, l in enumerate(text.splitlines(), 1) if l.startswith(start))


class FrontmatterTest(unittest.TestCase):
    def test_top_level_scalars_without_quotes_and_their_lines(self):
        draft = draft_file.parse(DRAFT)
        self.assertEqual(draft.frontmatter["title"], "Как смотреть русское телевидение на Smart TV LG и Samsung")
        self.assertEqual((draft.frontmatter["slug"], draft.frontmatter["description"]), ("smart-tv-lg-samsung", DESCRIPTION))
        self.assertEqual((draft.fm_where["title"], draft.fm_where["slug"], draft.fm_end), (2, 4, 6))

    def test_nested_keys_comments_and_single_quotes(self):
        text = "---\ntitle: 'Т'\nauthor:\n  name: \"Имя\"\n  url: \"/o-proekte/\"\n# note\nslug: x\n---\n\nтекст\n"
        draft = draft_file.parse(text)
        self.assertEqual(draft.frontmatter, {"title": "Т", "slug": "x"})

    def test_the_images_of_nested_lists_with_their_alt_and_the_line_of_the_src(self):
        text = ("---\ntitle: Т\nfirsthand:\n  - what: \"Шаг\"\n    how: \"Как\"\nscreens:\n"
                "  - src: ../../assets/a.png\n    alt: \"Альт A\"\n    caption: \"Подпись\"\n"
                "  - alt: 'Альт B'\n    src: ../../assets/b.png\n"
                "  - src: \"c.png\"\n    caption: x\nslug: x\n---\n\nтекст\n![Тело](d.png)\n")
        draft = draft_file.parse(text)
        self.assertEqual([(i.src, i.alt, i.line) for i in draft.images],
                         [("../../assets/a.png", "Альт A", 7), ("../../assets/b.png", "Альт B", 11), ("c.png", "", 12), ("d.png", "Тело", 18)])
        self.assertEqual(draft.frontmatter, {"title": "Т", "slug": "x"})

    def test_an_image_knows_whether_it_stands_in_a_list_of_the_frontmatter(self):
        text = "---\ntitle: Т\nscreens:\n  - src: a.png\n    alt: A\n---\n\n![Тело](b.png)\n"
        self.assertEqual([(i.src, i.frontmatter) for i in draft_file.parse(text).images], [("a.png", True), ("b.png", False)])

    def test_a_block_scalar_and_a_value_on_the_next_lines_are_read_whole_by_their_text(self):
        text = ("---\ntitle: >-\n  Первая строка\n  вторая строка\ndescription: |\n  Строка один\n\n  строка два\nslug: x\n"
                "summary:\n  Значение на следующей строке\n  и ещё одна\nnote: 'в кавычках\n  с продолжением'\n"
                "empty: >-\nnested:\n  - a: b\nlast: yes\n---\n\nтекст\n")
        draft = draft_file.parse(text)
        self.assertEqual(draft.frontmatter, {
            "title": "Первая строка вторая строка", "description": "Строка один\nстрока два", "slug": "x",
            "summary": "Значение на следующей строке и ещё одна", "note": "в кавычках с продолжением", "last": "yes"})
        self.assertEqual((draft.fm_where["title"], draft.fm_where["last"]), (2, 18))

    def test_a_list_without_src_and_a_list_item_at_the_margin_are_read_by_the_same_grammar(self):
        text = "---\nfirsthand:\n  - what: x\n    src_note: y\nscreens:\n- src: a.png\n  alt: A\n---\n\nтекст\n"
        self.assertEqual([(i.src, i.alt, i.line) for i in draft_file.parse(text).images], [("a.png", "A", 6)])

    def test_a_file_without_a_closed_frontmatter_has_none(self):
        for text in ("# просто текст\n", "---\ntitle: x\nтекст без закрытия\n"):
            with self.subTest(text=text[:12]):
                draft = draft_file.parse(text)
                self.assertEqual((draft.frontmatter, draft.fm_end), ({}, 0))


class HeadingTest(unittest.TestCase):
    def test_h2_h3_and_html_h3_in_document_order_with_lines(self):
        draft = draft_file.parse(DRAFT)
        self.assertEqual([(h.level, h.text) for h in draft.headings], [
            (2, "Частые вопросы"), (3, "Как смотреть русское ТВ на Samsung Smart TV?"), (3, "Как смотреть русское ТВ на смарт ТВ?"),
            (3, "Что делать, если приложения нет в каталоге телевизора?"), (2, "Установка приложения"),
            (3, "Samsung: установка"), (3, "Если приложения нет в каталоге"), (2, "Ссылки")])
        self.assertEqual(draft.headings[1].line, line_of(DRAFT, "<summary><h3>Как смотреть русское ТВ на Samsung"))
        self.assertEqual(draft.headings[4].line, line_of(DRAFT, "## Установка приложения"))

    def test_inline_markup_entities_and_closing_hashes_are_not_text(self):
        draft = draft_file.parse("## **Жирный** [ссылка](/x/) `код` &amp; всё ##\n\n#### Глубже\n")
        self.assertEqual([(h.level, h.text) for h in draft.headings], [(2, "Жирный ссылка код & всё"), (4, "Глубже")])

    def test_headings_in_code_fences_and_in_the_frontmatter_are_ignored(self):
        text = "---\ntitle: x\n# not a heading\n---\n\n```\n## код\n```\n\n~~~\n### тоже код\n~~~\n\n## Настоящий\n"
        self.assertEqual([h.text for h in draft_file.parse(text).headings], ["Настоящий"])

    def test_headings_of_one_and_other_depth(self):
        draft = draft_file.parse("# Один\n\n## Два\n\n<h4>Четыре</h4>\n\n<h2 id=\"x\">Ещё два</h2>\n")
        self.assertEqual([(h.level, h.text) for h in draft.headings], [(2, "Два"), (4, "Четыре"), (2, "Ещё два")])


class AnchorTest(unittest.TestCase):
    def test_anchors_of_the_published_articles_of_nx_p(self):
        cases = (("Кому адресован запрет в ЕС", "кому-адресован-запрет-в-ес"),
                 ("Тарелка в съёмной квартире в Германии", "тарелка-в-съёмной-квартире-в-германии"),
                 ("Samsung: установка", "samsung-установка"), ("C++ и 100% Python", "c-и-100-python"),
                 ("IPTV-подписка", "iptv-подписка"), ("Что выбрать в вашей стране", "что-выбрать-в-вашей-стране"))
        for text, expected in cases:
            with self.subTest(text=text):
                self.assertEqual(draft_file.anchor(text), expected)

    def test_a_repeated_heading_gets_a_numeric_suffix(self):
        seen = {}
        self.assertEqual([draft_file.anchor("Тест", seen) for _ in range(3)], ["тест", "тест-1", "тест-2"])
        self.assertEqual(draft_file.anchor("Тест 1", seen), "тест-1-1")

    def test_explicit_id_wins_and_takes_no_number(self):
        draft = draft_file.parse("## Раздел\n\n<h3 id=\"my-id\">Раздел</h3>\n\n## Раздел\n")
        self.assertEqual([h.anchor for h in draft.headings], ["раздел", "my-id", "раздел-1"])

    def test_anchors_of_the_fixture_headings(self):
        draft = draft_file.parse(DRAFT)
        self.assertEqual([h.anchor for h in draft.headings if h.level == 2], ["частые-вопросы", "установка-приложения", "ссылки"])
        self.assertIn("samsung-установка", [h.anchor for h in draft.headings])


class BibliographyTest(unittest.TestCase):
    def test_an_ol_item_has_its_id_address_and_line(self):
        draft = draft_file.parse(DRAFT)
        self.assertEqual(draft.items, [draft_file.Item("ist-1", line_of(DRAFT, "  <li id="), None, "https://example.org/lg-content-store")])

    def test_numbered_markdown_lines_have_a_number_and_no_id(self):
        text = "## Ссылки\n\nПроверено 2026-11-04.\n\n1. Орг. [Название](https://example.org/a). 2026\n2. Ещё https://example.org/b\n"
        draft = draft_file.parse("## Вопросы\n\n" + text)
        self.assertEqual([(i.id, i.number, i.address) for i in draft.items], [(None, 1, "https://example.org/a"), (None, 2, "https://example.org/b")])

    def test_items_are_those_of_the_last_section_only(self):
        draft = draft_file.parse("## Один\n\n1. не пункт\n\n## Два\n\n1. пункт\n")
        self.assertEqual([i.number for i in draft.items], [1])
        self.assertEqual(draft_file.parse("## Один\n\n1. не пункт\n").items, [])

    def test_the_check_date_is_a_line_above_the_list_in_any_of_the_forms(self):
        forms = (("Все ссылки проверены 4 ноября 2026 года.", datetime.date(2026, 11, 4)), ("Проверено 2026-11-04.", datetime.date(2026, 11, 4)),
                 ("Checked 04.11.2026.", datetime.date(2026, 11, 4)), ("Перевірено 1 січня 2026 року.", datetime.date(2026, 1, 1)),
                 ("Checked on 4 November 2026.", datetime.date(2026, 11, 4)), ("Checked November 4, 2026.", datetime.date(2026, 11, 4)))
        for line, date in forms:
            with self.subTest(line=line):
                draft = draft_file.parse(f"## Вопросы\n\n## Ссылки\n\n{line}\n\n<ol>\n<li id=\"a\">x</li>\n</ol>\n")
                self.assertEqual(draft.check_date, (5, date))

    def test_a_date_below_the_first_item_or_not_a_date_is_no_check_date(self):
        below = "## Вопросы\n\n## Ссылки\n\n<ol>\n<li id=\"a\">x</li>\n</ol>\n\nПроверено 2026-11-04.\n"
        self.assertIsNone(draft_file.parse(below).check_date)
        self.assertIsNone(draft_file.parse("## Вопросы\n\n## Ссылки\n\nПроверено 31 февраля 2026 года.\n\n1. x\n").check_date)
        self.assertIsNone(draft_file.parse("## Вопросы\n\n## Ссылки\n\nпроверено недавно\n\n1. x\n").check_date)


class LinkTest(unittest.TestCase):
    def test_links_of_both_kinds_with_text_and_line(self):
        text = "Смотри [обзоры](/obzory/) и <a href=\"/x/\" class=\"a\">  свой\n текст </a>, [[1]](#ist-1) и <a href=\"#ist-2\">[2]</a>.\n"
        links = draft_file.parse(text).links
        self.assertEqual([(l.href, l.text, l.line) for l in links], [
            ("/obzory/", "обзоры", 1), ("/x/", "свой текст", 1), ("#ist-1", "[1]", 2), ("#ist-2", "[2]", 2)])

    def test_links_in_code_and_the_frontmatter_are_not_links(self):
        text = "---\ntitle: \"[a](/b/)\"\n---\n\n```\n[c](/d/)\n```\n\nи [e](/f/)\n"
        self.assertEqual([l.href for l in draft_file.parse(text).links], ["/f/"])

    def test_images_of_both_kinds(self):
        text = "<img src=\"/a.jpg\" alt=\"Альт\" width=\"4\">\n\n![Другой](b.png)\n\n<img src=\"/c.webp\">\n"
        self.assertEqual([(i.src, i.alt, i.line) for i in draft_file.parse(text).images],
                         [("/a.jpg", "Альт", 1), ("b.png", "Другой", 3), ("/c.webp", "", 5)])

    def test_html_comments_by_line_and_not_in_code(self):
        text = "текст\n<!-- черновик -->\n\n```\n<!-- в коде -->\n```\n\nещё <!-- и тут\nмногострочный -->\n"
        self.assertEqual(draft_file.parse(text).comments, [2, 8])


class CheckBase(unittest.TestCase):
    """Parse and check a draft against the clean fixture brief (answered, with one confirmed claim) and the fixture map."""

    def check(self, draft=None, brief=None, others=(), deny=(), name=fx.DRAFT_NAME, today=TODAY, **files):
        parsed = draft_file.parse(DRAFT if draft is None else draft)
        b = brief_file.parse(fx.brief_md(answered=True, claims=True) if brief is None else brief)
        m = map_file.parse(fx.MAP_MD)
        row = next(r for r in m.valid_rows("Pages") if r.cells["page"] == "smart-tv")
        draft_file.check(parsed, name, b, m, row, list(others), None if deny is None else list(deny), today, **files)
        return parsed.findings

    def brief(self, *pairs, **kw):
        text = fx.brief_md(**{"answered": True, "claims": True, **kw})
        for old, new in pairs:
            self.assertIn(old, text)
            text = text.replace(old, new)
        return text

    def other(self, text, label="docs/seo/drafts/other.md", name="other.md"):
        return draft_file.Other(label, name, draft_file.parse(text))

    @staticmethod
    def page(body, description="Другое описание страницы."):
        return f"---\ntitle: Другая\ndescription: {description}\nslug: other\n---\n\nВступление.\n\n## Частые вопросы\n\n{body}\n"


class StructureTest(CheckBase):
    def test_the_clean_fixture_has_no_finding(self):
        self.assertEqual(self.check(), [])

    def test_no_intro(self):
        text = DRAFT.replace(INTRO + "\n\n", "")
        self.assertEqual(self.check(text), [(line_of(text, "## Частые вопросы"), "intro", "нет вступления")])

    def test_the_first_section_needs_a_question(self):
        head, rest = DRAFT.split("## Частые вопросы\n\n")
        text = head + "## Частые вопросы\n\n## Установка приложения" + rest.split("## Установка приложения", 1)[1]
        self.assertEqual(self.check(text), [(line_of(text, "## Частые вопросы"), "questions", "в первом разделе нет вопроса")])

    def test_history_is_there_exactly_when_the_brief_promises_it(self):
        history = "## История вопроса\n\nВ 2022 году каталог изменился.\n\n"
        with_history = DRAFT.replace("## Установка приложения", history + "## Установка приложения")
        self.assertEqual(self.check(with_history), [(line_of(with_history, "## История вопроса"), "history", "раздел истории при history = no")])
        promised = self.brief(("| history | no | хронологии нет: у темы нет событий с датой и источником |", "| history | yes | событие с датой |"))
        self.assertEqual(self.check(brief=promised), [(0, "history", "нет раздела истории при history = yes")])
        self.assertEqual(self.check(with_history, promised), [])

    def test_a_heading_with_a_topic_of_its_own_is_not_a_history_section(self):
        for heading in ("История установки приложения", "История Samsung Smart TV", "Установка: история и результат"):
            with self.subTest(heading=heading):
                self.assertEqual(self.check(DRAFT.replace("## Установка приложения", f"## {heading}")), [])
        for heading in ("История вопроса", "Краткая история", "История", "History of the question", "Історія питання"):
            with self.subTest(heading=heading):
                text = DRAFT.replace("## Установка приложения", f"## {heading}")
                self.assertEqual(self.check(text), [(line_of(text, "## "+ heading), "history", "раздел истории при history = no")])

    def test_a_substance_section_is_needed(self):
        text = re.sub(r" \[[^\]]*\]\(#[^)]*\)\.", "", DRAFT)
        text = text[:text.index("## Установка приложения")] + text[text.index("## Ссылки"):]
        self.assertIn((0, "substance", "нет раздела по существу"), self.check(text))

    def test_heading_levels_have_no_gaps(self):
        text = DRAFT.replace("### Samsung: установка", "#### Samsung: установка")
        self.assertEqual(self.check(text), [(line_of(text, "#### Samsung"), "headings", "пропуск уровня: H2 → H4")])
        first = DRAFT.replace("## Частые вопросы", "### Частые вопросы", 1)
        self.assertIn((line_of(first, "### Частые вопросы"), "headings", "пропуск уровня: H1 → H3"), self.check(first))

    def test_a_draft_without_any_h2_stops_at_one_finding(self):
        text = DRAFT.split("## Частые вопросы")[0]
        self.assertEqual(self.check(text), [(0, "headings", "нет ни одного раздела H2")])

    def test_no_bibliography_section(self):
        text = DRAFT.split("## Ссылки")[0]
        found = self.check(text)
        self.assertIn((line_of(text, "## Установка приложения"), "bibliography", "последний раздел — не библиография: нет нумерованного списка"), found)

    def test_a_last_section_without_a_list(self):
        text = DRAFT.replace("<ol>\n  <li id=\"ist-1\">Организация. <a href=\"https://example.org/lg-content-store\">Каталог приложений</a>. 04.11.2026.</li>\n</ol>\n",
                             "Просто текст.\n")
        self.assertIn((line_of(text, "## Ссылки"), "bibliography", "последний раздел — не библиография: нет нумерованного списка"), self.check(text))


class FrontmatterCheckTest(CheckBase):
    def test_frontmatter_is_needed_with_title_description_and_slug(self):
        self.assertEqual(self.check(DRAFT.split("---\n", 2)[2]), [(0, "frontmatter", "нет заголовка данных")])
        for key in ("title", "description", "slug"):
            with self.subTest(key=key):
                text = "".join(l for l in DRAFT.splitlines(keepends=True) if not l.startswith(f"{key}:"))
                self.assertEqual(self.check(text), [(0, "frontmatter", f"нет {key}")])

    def test_slug_is_the_file_name(self):
        text = DRAFT.replace("slug: smart-tv-lg-samsung", "slug: other")
        self.assertEqual(self.check(text), [(4, "slug", f"не равен имени файла ({fx.DRAFT_NAME})")])

    def test_description_differs_from_title_and_from_other_pages(self):
        title = "Как смотреть русское телевидение на Smart TV LG и Samsung"
        self.assertEqual(self.check(DRAFT.replace(DESCRIPTION, title)), [(3, "description", "равен title")])
        other = self.other(self.page("текст", DESCRIPTION.upper()))
        self.assertEqual(self.check(others=[other]), [(3, "description", "совпадает с описанием docs/seo/drafts/other.md")])
        self.assertEqual(self.check(others=[self.other(self.page("текст"))]), [])

    def test_a_description_written_as_a_block_is_compared_by_its_text_and_not_by_its_indicator(self):
        block = 'description: >-\n  Первая половина описания\n  вторая половина описания'
        ours = DRAFT.replace(f'description: "{DESCRIPTION}"', block)
        same = f"---\ntitle: Другая\n{block}\nslug: other\n---\n\nВступление.\n\n## Частые вопросы\n\nтекст\n"
        different = same.replace("Первая половина", "Совсем другая половина")
        self.assertEqual(self.check(ours, others=[self.other(different)]), [])
        self.assertEqual(self.check(ours, others=[self.other(same)]), [(3, "description", "совпадает с описанием docs/seo/drafts/other.md")])
        self.assertEqual(self.check(ours, others=[self.other(same.replace("\n  вторая половина описания", "").replace(
            "Первая половина описания", "Первая половина описания вторая половина описания"))]),
            [(3, "description", "совпадает с описанием docs/seo/drafts/other.md")])

    def test_a_title_and_a_description_written_as_blocks_are_equal_only_when_their_texts_are(self):
        titled = DRAFT.replace('title: "Как смотреть русское телевидение на Smart TV LG и Samsung"', "title: >-\n  Один\n  заголовок")
        described = titled.replace(f'description: "{DESCRIPTION}"', "description: >-\n  Другое\n  описание")
        self.assertEqual(self.check(described), [])
        same = titled.replace(f'description: "{DESCRIPTION}"', "description: |\n  Один заголовок")
        self.assertEqual(self.check(same), [(line_of(same, "description:"), "description", "равен title")])

    def test_a_description_on_the_lines_below_its_key_is_not_a_missing_one(self):
        text = DRAFT.replace(f'description: "{DESCRIPTION}"', "description:\n  Описание на\n  следующих строках")
        self.assertEqual(self.check(text), [])

    def test_a_html_comment_is_a_finding_in_the_body(self):
        text = DRAFT.replace("## Частые вопросы", "<!-- Черновик /seo -->\n\n## Частые вопросы")
        self.assertEqual(self.check(text), [(line_of(text, "<!--"), "comment", "HTML-комментарий")])


class QuestionTest(CheckBase):
    def test_a_question_is_one_of_the_brief(self):
        text = DRAFT.replace("Как смотреть русское ТВ на смарт ТВ?", "Совсем другой вопрос?")
        self.assertEqual(self.check(text), [(line_of(text, "<summary><h3>Совсем"), "questions", "вопроса нет в Questions")])
        self.assertEqual(self.check(DRAFT.replace("Как смотреть русское ТВ на смарт ТВ?", "как смотреть русское тв на  смарт тв")), [])

    def test_an_answer_leads_by_an_anchor_to_a_heading_of_the_substance(self):
        link = " [Что делать, если приложения нет](#если-приложения-нет-в-каталоге)."
        line = line_of(DRAFT, "<summary><h3>Что делать")
        self.assertIn(link, DRAFT)
        self.assertEqual(self.check(DRAFT.replace(link, ".")), [(line, "questions", "ответ без якоря на раздел «Сути»")])
        for anchor in ("#частые-вопросы", "#ссылки", "#nope"):
            with self.subTest(anchor=anchor):
                self.assertEqual(self.check(DRAFT.replace("(#если-приложения-нет-в-каталоге)", f"({anchor})")),
                                 [(line, "questions", "якорь не на заголовок «Сути»")])

    def test_an_anchor_may_be_percent_encoded(self):
        encoded = urllib.parse.quote("если-приложения-нет-в-каталоге")
        self.assertEqual(self.check(DRAFT.replace("(#если-приложения-нет-в-каталоге)", f"(#{encoded})")), [])

    def test_a_footnote_is_not_an_answer_anchor(self):
        text = DRAFT.replace(" [Что делать, если приложения нет](#если-приложения-нет-в-каталоге).", ' <a href="#ist-1">[1]</a>.')
        self.assertEqual(self.check(text), [(line_of(text, "<summary><h3>Что делать"), "questions", "ответ без якоря на раздел «Сути»")])


class LinkCheckTest(CheckBase):
    def test_a_link_to_a_page_of_the_map_that_links_does_not_list(self):
        text = DRAFT.replace("Другие способы", "Автор: [о проекте](/o-proekte/). Другие способы")
        self.assertEqual(self.check(text), [(line_of(text, "Каталог телевизора"), "links", "ссылка на страницу карты expert вне Links")])

    def test_a_link_of_the_brief_that_the_text_lacks(self):
        text = DRAFT.replace(" Другие способы за границей собраны в разделе [обзоры](/obzory/).", "")
        self.assertEqual(self.check(text), [(0, "links", "связь smart-tv → obzory без ссылки в тексте")])

    def test_a_link_with_another_anchor(self):
        text = DRAFT.replace("[обзоры](/obzory/)", "[разделе](/obzory/)")
        self.assertEqual(self.check(text), [(line_of(text, "Каталог телевизора"), "links", "анкор ссылки на obzory не «обзоры»")])

    def test_a_host_of_the_site_a_trailing_slash_and_the_case_of_the_anchor_do_not_matter(self):
        for href in ("https://nx-p.com/obzory/", "https://www.nx-p.com/obzory", "/obzory", "/obzory/#x"):
            with self.subTest(href=href):
                self.assertEqual(self.check(DRAFT.replace("[обзоры](/obzory/)", f"[Обзоры]({href})")), [])

    def test_go_links_anchors_foreign_hosts_and_pages_outside_the_map_are_not_internal(self):
        extra = " [партнёр](/go/x) [там](https://example.org/obzory/) [чужая](/obzory/other/) [вверх](#ссылки)."
        self.assertEqual(self.check(DRAFT.replace("Другие способы", extra.strip() + " Другие способы")), [])

    def test_the_directory_of_redirects_is_a_parameter_with_go_as_the_default(self):
        self.assertEqual(draft_file.DEFAULT_REDIRECTS, ("/go/",))
        m = map_file.parse(fx.MAP_MD)
        row = next(r for r in m.valid_rows("Pages") if r.cells["page"] == "smart-tv")
        draft = draft_file.parse(DRAFT)
        self.assertEqual([page for _, page in draft_file.internal_links(draft, m, row, ("/obzory/",))], ["main"])
        self.assertEqual(self.check(redirects=("/obzory/",)), [(0, "links", "связь smart-tv → obzory без ссылки в тексте")])
        self.assertEqual(self.check(redirects=("/go/", "/obzory/")), [(0, "links", "связь smart-tv → obzory без ссылки в тексте")])

    def test_internal_links_listed_for_the_summary(self):
        m = map_file.parse(fx.MAP_MD)
        row = next(r for r in m.valid_rows("Pages") if r.cells["page"] == "smart-tv")
        found = draft_file.internal_links(draft_file.parse(DRAFT), m, row)
        self.assertEqual([page for _, page in found], ["main", "obzory"])


class BibliographyCheckTest(CheckBase):
    def test_a_footnote_without_an_item(self):
        text = DRAFT.replace("Другие способы", 'Ещё <a href="#ist-9">[9]</a>. Другие способы')
        self.assertEqual(self.check(text), [(line_of(text, "Каталог телевизора"), "bibliography", "сноска на ist-9 без пункта")])

    def test_an_item_without_a_footnote(self):
        two = "  <li id=\"ist-2\">Организация. <a href=\"https://example.org/two\">Два</a>. 04.11.2026.</li>\n"
        text = DRAFT.replace("</ol>", two + "</ol>")
        brief = self.brief((fx.CLAIM_ROW, fx.CLAIM_ROW + "| c2 | Второе | «Вторая цитата» | https://example.org/two | | confirmed | 2026-11-04 | curl | no |\n"))
        self.assertEqual(self.check(text, brief), [(line_of(text, "  <li id=\"ist-2\""), "bibliography", "пункт ist-2 не процитирован")])

    def test_an_item_without_an_id_has_nowhere_to_be_cited_from(self):
        text = DRAFT.replace("</ol>", "  <li>Ещё. <a href=\"https://example.org/lg-content-store\">Каталог</a>.</li>\n</ol>")
        self.assertEqual(self.check(text), [(line_of(text, "  <li>Ещё"), "bibliography", "пункт без id: сноске некуда вести")])

    def test_no_check_date_above_the_list_or_one_in_the_future(self):
        line = "Все ссылки проверены 4 ноября 2026 года.\n\n"
        self.assertIn(line, DRAFT)
        self.assertEqual(self.check(DRAFT.replace(line, "")), [(line_of(DRAFT, "## Ссылки"), "bibliography", "нет строки с датой проверки над списком")])
        future = DRAFT.replace("4 ноября 2026", "5 ноября 2026")
        self.assertEqual(self.check(future), [(line_of(future, "Все ссылки проверены"), "bibliography", "дата проверки позже сегодня")])
        self.assertEqual(self.check(future, today=datetime.date(2026, 11, 5)), [])

    def test_the_address_of_an_item_is_one_of_a_confirmed_claim(self):
        text = DRAFT.replace('href="https://example.org/lg-content-store"', 'href="https://example.org/other"')
        self.assertEqual(self.check(text), [(line_of(text, "  <li id="), "bibliography", "адрес пункта ist-1 не из утверждений confirmed")])
        differs = self.brief(("| confirmed |", "| differs |"))
        self.assertEqual(self.check(brief=differs), [(line_of(DRAFT, "  <li id="), "bibliography", "адрес пункта ist-1 не из утверждений confirmed")])

    def test_an_archive_address_and_a_trailing_slash_are_the_same_claim(self):
        archived = self.brief(("lg-content-store | | confirmed", "lg-content-store/ | https://web.archive.org/web/2026/x | confirmed"))
        self.assertEqual(self.check(brief=archived), [])
        text = DRAFT.replace('href="https://example.org/lg-content-store"', 'href="https://web.archive.org/web/2026/x/"')
        self.assertEqual(self.check(text, archived), [])

    def test_an_item_without_an_address(self):
        text = DRAFT.replace('<a href="https://example.org/lg-content-store">Каталог приложений</a>', "Каталог приложений")
        self.assertEqual(self.check(text), [(line_of(text, "  <li id="), "bibliography", "адрес пункта ist-1 не из утверждений confirmed")])

    def test_a_legal_claim_needs_the_text_of_the_note_in_the_draft(self):
        brief = self.brief(("| webfetch | no |", "| webfetch | yes |"), ("| legal-note | no | |", "| legal-note | yes | Текст не проверял юрист. |"))
        self.assertEqual(self.check(brief=brief), [(0, "legal-note", "в черновике нет текста legal-note из brief")])
        noted = DRAFT.replace("зависит от каталога телевизора.", "зависит от каталога телевизора.\n\nТекст   не проверял\nюрист.", 1)
        self.assertEqual(self.check(noted, brief), [])


class BriefLinkTest(CheckBase):
    def test_a_required_block_without_an_answer_blocks_the_draft(self):
        brief = fx.brief_md(answered=False, claims=True)
        self.assertEqual(self.check(brief=brief), [(0, "interview", "обязательный блок «личный опыт автора» без ответа")])


class RepeatTest(CheckBase):
    def test_a_paragraph_repeated_by_another_draft(self):
        other = self.other(self.page(PARAGRAPH))
        found = self.check(others=[other])
        self.assertEqual(found, [(line_of(DRAFT, "Приложение ставится из файла на флешке"), "paragraph",
                                  f"повторяет абзац docs/seo/drafts/other.md:{line_of(self.page(PARAGRAPH), 'Приложение ставится')}")])

    def test_a_repeat_is_half_of_the_eight_word_shingles_or_more(self):
        words = [f"слово{i}" for i in range(1, 16)]  # 15 words, 8 shingles
        ours = DRAFT.replace(PARAGRAPH, " ".join(words))
        for shared, repeated in ((11, True), (10, False)):
            with self.subTest(shared=shared):
                other = self.other(self.page(" ".join(words[:shared] + [f"иное{i}" for i in range(15 - shared)])))
                self.assertEqual(len(self.check(ours, others=[other])), 1 if repeated else 0)

    def test_a_short_paragraph_is_not_compared(self):
        short = "Это совсем короткий абзац."
        self.assertEqual(self.check(DRAFT.replace(PARAGRAPH, short), others=[self.other(self.page(short))]), [])

    def test_a_quote_a_table_a_heading_and_a_bibliography_item_are_not_compared(self):
        for wrap in ("<blockquote>\n\n{}\n\n</blockquote>", "<table><tr><td>{}</td></tr></table>", "> {}", "| {} | x |"):
            with self.subTest(wrap=wrap):
                ours = DRAFT.replace(PARAGRAPH, wrap.format(PARAGRAPH))
                self.assertEqual(self.check(ours, others=[self.other(self.page(wrap.format(PARAGRAPH)))]), [])
        heading = "Очень длинный заголовок раздела из девяти слов подряд здесь"
        self.assertEqual(self.check(DRAFT.replace("Установка приложения", heading), others=[self.other(self.page("\n\n## " + heading))]), [])
        long_item = "Организация и ещё много слов для проверки длины пункта списка"
        ours = DRAFT.replace("Организация.", long_item + ".")
        other = self.page("текст") + f"\n## Ссылки\n\n<ol>\n<li id=\"x\">{long_item}. <a href=\"https://example.org/x\">Х</a>. 04.11.2026.</li>\n</ol>\n"
        self.assertEqual(self.check(ours, others=[self.other(other)]), [])

    def test_a_file_of_the_same_name_is_a_second_copy_and_is_not_compared_further(self):
        label = "src/content/articles/smart-tv-lg-samsung.md"
        copy = self.other(DRAFT, label, "smart-tv-lg-samsung.md")
        self.assertEqual(self.check(others=[copy]), [(0, "name", f"вторая копия текста: {label}")])
        mdx = self.other(DRAFT, "src/content/articles/smart-tv-lg-samsung.mdx", "smart-tv-lg-samsung.mdx")
        self.assertEqual(len(self.check(others=[mdx])), 1)


class ForbiddenTest(CheckBase):
    def test_email_phone_and_query_string_are_found_by_line(self):
        for added in ("user@example.com", "+7 916 123-45-67", "https://example.org/a?id=5"):
            with self.subTest(added=added):
                text = DRAFT.replace("зависит от каталога телевизора.", f"зависит от каталога телевизора. {added}")
                self.assertEqual(self.check(text), [(line_of(text, "Русское телевидение"), "personal",
                                                     "email, телефон или query-строка со значением: …")])

    def test_a_list_of_act_numbers_is_not_a_phone_number(self):
        for added in (fx.ACT_ITEM, f"«{fx.ACT_QUOTE}»"):
            with self.subTest(added=added[-30:]):
                self.assertEqual(self.check(DRAFT.replace("зависит от каталога телевизора.", f"зависит от каталога телевизора. {added}")), [])
        text = DRAFT.replace("зависит от каталога телевизора.", f"зависит от каталога телевизора. {fx.ACT_QUOTE}, +7 916 123-45-67")
        self.assertEqual(self.check(text), [(line_of(text, "Русское телевидение"), "personal",
                                             "email, телефон или query-строка со значением: …")])

    def test_a_query_string_in_the_address_of_a_bibliography_item_is_part_of_the_address(self):
        href = 'href="https://example.org/lg-content-store"'
        brief = self.brief((fx.CLAIM_URL, fx.EUR_LEX))
        self.assertEqual(self.check(DRAFT.replace(href, f'href="{fx.EUR_LEX}"'), brief), [])
        # an address written with &amp; in the attribute is the same address as the one of the claim
        amp = self.brief((fx.CLAIM_URL, "https://example.org/a?x=1&y=2"))
        self.assertEqual(self.check(DRAFT.replace(href, 'href="https://example.org/a?x=1&amp;y=2"'), amp), [])

    def test_an_email_in_the_address_of_a_bibliography_item_is_still_found(self):
        address = fx.EUR_LEX + "&email=a@b.co"
        text = DRAFT.replace('href="https://example.org/lg-content-store"', f'href="{address}"')
        self.assertEqual(self.check(text, self.brief((fx.CLAIM_URL, address))),
                         [(line_of(text, "  <li id="), "personal", "email, телефон или query-строка со значением: …")])

    def test_the_same_query_string_outside_the_bibliography_is_a_finding(self):
        text = DRAFT.replace('href="https://example.org/lg-content-store"', f'href="{fx.EUR_LEX}"').replace(
            "Другие способы", f"См. [закон]({fx.EUR_LEX}&id=5). Другие способы")
        found = self.check(text, self.brief((fx.CLAIM_URL, fx.EUR_LEX)))
        self.assertEqual([(line, field) for line, field, _ in found], [(line_of(text, "Каталог телевизора"), "personal")])

    def test_a_forbidden_string_is_found_and_never_printed(self):
        text = DRAFT.replace("зависит от каталога телевизора.", "зависит от каталога телевизора. Спасибо Иванову.")
        found = self.check(text, deny=["Иванов"])
        self.assertEqual(found, [(line_of(text, "Русское телевидение"), "deny.txt", "строка из deny.txt: …")])
        self.assertNotIn("Иванов", repr(found))

    def test_no_deny_file_is_a_finding_of_the_whole_file(self):
        self.assertEqual(self.check(deny=None), [(0, "deny.txt", "нет файла запретных строк")])


IMG_SRC = "/images/smart-tv/lg-menu.webp"
IMG = f'<img src="{IMG_SRC}" alt="Меню LG">'
SUBSTANCE = "### Если приложения нет в каталоге\n\n"
NO_FILE = "файла нет ни от корня проекта, ни от public/"
EXIF = "в файле блок метаданных EXIF: удалить до записи"


class ImageCheckTest(CheckBase):
    """Every image of the draft against the Images table of the brief and the files of the project."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name).resolve()
        self.root = self.tmp / "proj"
        fx.write(self.root, "public" + IMG_SRC, fx.webp())

    def tearDown(self):
        self._tmp.cleanup()

    def draft(self, tag=IMG, where=SUBSTANCE):
        return DRAFT.replace(where, where + tag + "\n\n")

    def brief_with(self, *rows):
        return fx.brief_md(answered=True, claims=True) + "".join(rows)

    def run_check(self, draft=None, rows=None, **kw):
        rows = [fx.image_row()] if rows is None else rows
        return self.check(self.draft() if draft is None else draft, self.brief_with(*rows), root=self.root, **kw)

    def row_line(self, *rows):
        return len(self.brief_with(*rows).splitlines())

    def test_an_image_with_a_row_a_file_an_alt_and_a_plain_name_is_clean(self):
        self.assertEqual(self.run_check(), [])
        self.assertEqual(self.run_check(self.draft("![Меню LG](" + IMG_SRC + ")")), [])

    def test_an_image_without_a_row_is_matched_by_file(self):
        text = self.draft()
        expected = [(line_of(text, "<img"), "images", "картинки нет в Images")]
        self.assertEqual(self.run_check(text, rows=[]), expected)
        self.assertEqual(self.run_check(text, rows=[fx.image_row(file="/images/other.webp", id="i2")]), expected)

    def test_the_file_of_a_row_may_name_the_static_directory_or_not(self):
        for file in ("public" + IMG_SRC, IMG_SRC.lstrip("/"), "./" + IMG_SRC.lstrip("/")):
            with self.subTest(file=file):
                self.assertEqual(self.run_check(rows=[fx.image_row(file=file)]), [])

    def test_a_missing_file_is_found_from_the_root_or_the_static_directory_only(self):
        text = self.draft()
        (self.root / "public" / IMG_SRC.lstrip("/")).unlink()
        self.assertEqual(self.run_check(text), [(line_of(text, "<img"), "images", NO_FILE)])
        fx.write(self.root, IMG_SRC.lstrip("/"), fx.webp())
        self.assertEqual(self.run_check(text), [])

    def test_the_static_directory_is_a_parameter(self):
        text = self.draft()
        (self.root / "public" / IMG_SRC.lstrip("/")).unlink()
        fx.write(self.root, "static" + IMG_SRC, fx.webp())
        self.assertEqual(self.run_check(text), [(line_of(text, "<img"), "images", NO_FILE)])
        self.assertEqual(self.run_check(text, static="static"), [])
        self.assertEqual(self.run_check(text, rows=[fx.image_row(file="static" + IMG_SRC)], static="static"), [])
        self.assertEqual(self.run_check(text, static="static/"), [])

    def test_a_relative_path_is_not_searched_in_the_static_directory_and_does_not_leave_the_project(self):
        fx.write(self.tmp, "outside.webp", fx.webp())
        fx.write(self.root, "public/near.webp", fx.webp())
        for src in ("../outside.webp", "near.webp", "https://example.org/near.webp"):
            with self.subTest(src=src):
                text = self.draft(f'<img src="{src}" alt="Меню LG">')
                self.assertEqual(self.run_check(text, rows=[fx.image_row(file=src)]), [(line_of(text, "<img"), "images", NO_FILE)])

    def test_a_relative_address_is_looked_up_from_the_content_directory_the_draft_moves_to(self):
        # nx-p writes ../../assets/x.png for src/assets/x.png from src/content/articles/: the draft moves there by copy
        src, content = "../../assets/x.png", "src/content/articles"
        fx.write(self.root, "src/assets/x.png", fx.png())
        body, front = self.draft(f'<img src="{src}" alt="Меню LG">'), self.screens((src, "Меню LG"))
        for text, marker in ((body, "<img"), (front, "  - src:")):
            with self.subTest(marker=marker):
                rows = [fx.image_row(file=src)]
                self.assertEqual(self.run_check(text, rows=rows, content=content), [])
                self.assertEqual(self.run_check(text, rows=rows), [(line_of(text, marker), "images", NO_FILE)])
                self.assertEqual(self.run_check(text, rows=rows, content=content + "/"), [])

    def test_an_address_that_leaves_the_project_is_not_found_and_the_finding_names_the_content_directory(self):
        content = "src/content/articles"
        fx.write(self.tmp, "outside.png", fx.png())
        text = self.draft('<img src="../../../../outside.png" alt="Меню LG">')
        rows = [fx.image_row(file="../../../../outside.png")]
        self.assertEqual(self.run_check(text, rows=rows, content=content), [(line_of(text, "<img"), "images", NO_FILE + f", ни от {content}/")])

    def test_a_site_absolute_address_is_not_looked_up_from_the_content_directory(self):
        content = "src/content/articles"
        fx.write(self.root, "src/content/articles/dot.webp", fx.webp())
        for src, found in (("./dot.webp", True), ("/dot.webp", False)):
            with self.subTest(src=src):
                text = self.draft(f'<img src="{src}" alt="Меню LG">')
                expected = [] if found else [(line_of(text, "<img"), "images", NO_FILE + (f", ни от {content}/" if src.startswith(".") else ""))]
                self.assertEqual(self.run_check(text, rows=[fx.image_row(file=src)], content=content), expected)

    def test_files_are_not_looked_for_without_a_root(self):
        self.assertEqual(self.check(self.draft(), self.brief_with(fx.image_row())), [])
        text = self.draft()
        self.assertEqual(self.check(text, self.brief_with()), [(line_of(text, "<img"), "images", "картинки нет в Images")])

    def test_an_empty_alt_is_one_finding(self):
        for tag in (f'<img src="{IMG_SRC}" alt="">', f'<img src="{IMG_SRC}" alt="  ">', f'<img src="{IMG_SRC}">', f"![]({IMG_SRC})"):
            with self.subTest(tag=tag):
                text = self.draft(tag)
                self.assertEqual(self.run_check(text), [(line_of(text, tag[:4]), "alt", "пусто")])

    def test_a_generic_file_name_is_one_finding(self):
        for name in ("image1.jpg", "IMG_1234.JPG", "screenshot.png", "фото2.webp", "photo-3.jpeg", "1.png",
                     "Screenshot 2026-11-04 at 12.00.00.png", "Снимок экрана 2026-11-04 в 12.00.00.png"):
            with self.subTest(name=name):
                src = f"/images/{name}"
                fx.write(self.root, "public" + src, fx.webp())
                text = self.draft(f'<img src="{src}" alt="Меню LG">')
                self.assertEqual(self.run_check(text, rows=[fx.image_row(file=src)]), [(line_of(text, "<img"), "images", f"общее имя файла: {name}")])

    def test_a_name_that_says_what_the_picture_shows_is_not_generic(self):
        for name in ("lg-menu.webp", "image-lg-menu.png", "ekran-2021.png"):
            with self.subTest(name=name):
                src = f"/images/{name}"
                fx.write(self.root, "public" + src, fx.webp())
                self.assertEqual(self.run_check(self.draft(f'<img src="{src}" alt="Меню LG">'), rows=[fx.image_row(file=src)]), [])

    def test_evidence_needs_a_manual_source(self):
        for source in ("", "layout", "generated", "manual 2026-11", "manual"):
            with self.subTest(source=source):
                row = fx.image_row(source=source)
                self.assertEqual(self.run_check(rows=[row]), [(line_of(self.draft(), "<img"), "images",
                                                               f"Images brief:{self.row_line(row)}: evidence без source вида manual YYYY-MM-DD")])

    def test_an_illustration_needs_a_prompt(self):
        intro = DRAFT.replace(INTRO + "\n\n", INTRO + "\n\n" + IMG + "\n\n")
        row = fx.image_row(kind="illustration", source="generated", section="intro", prompt="")
        self.assertEqual(self.run_check(intro, rows=[row]), [(line_of(intro, "<img"), "images", f"Images brief:{self.row_line(row)}: illustration без prompt")])
        self.assertEqual(self.run_check(intro, rows=[fx.image_row(kind="illustration", source="generated", section="intro", prompt="Тёплая гостиная вечером")]), [])

    def test_an_illustration_stands_in_the_intro_and_not_below_the_first_section(self):
        row = fx.image_row(kind="illustration", source="generated", section="intro", prompt="Тёплая гостиная вечером")
        reason = f"Images brief:{self.row_line(row)}: illustration ниже первого раздела — ей место во вступлении, на обложке или в превью"
        for where in ("## Частые вопросы\n\n", SUBSTANCE, "## Установка приложения\n\n"):
            with self.subTest(where=where.strip()):
                text = self.draft(where=where)
                self.assertEqual(self.run_check(text, rows=[row]), [(line_of(text, "<img"), "images", reason)])

    def test_a_kind_outside_the_three_is_one_finding(self):
        row = fx.image_row(kind="photo")
        self.assertEqual(self.run_check(rows=[row]), [(line_of(self.draft(), "<img"), "images",
                                                       f"Images brief:{self.row_line(row)}: kind не evidence, diagram или illustration")])

    def test_a_diagram_needs_neither_a_manual_source_nor_a_prompt(self):
        self.assertEqual(self.run_check(rows=[fx.image_row(kind="diagram", source="layout")]), [])

    def test_a_metadata_block_is_found_in_each_format_and_only_there(self):
        for ext, make in (("jpg", fx.jpeg), ("png", fx.png), ("webp", fx.webp)):
            src = f"/images/smart-tv/lg-menu-{ext}.{ext}"
            text = self.draft(f'<img src="{src}" alt="Меню LG">')
            rows = [fx.image_row(file=src)]
            with self.subTest(ext=ext):
                fx.write(self.root, "public" + src, make(exif=True))
                self.assertEqual(self.run_check(text, rows=rows), [(line_of(text, "<img"), "images", EXIF)])
                fx.write(self.root, "public" + src, make())
                self.assertEqual(self.run_check(text, rows=rows), [])

    def test_an_xmp_segment_is_not_the_exif_block(self):
        src = "/images/smart-tv/lg-menu.jpg"
        fx.write(self.root, "public" + src, fx.jpeg(xmp=True))
        self.assertEqual(self.run_check(self.draft(f'<img src="{src}" alt="Меню LG">'), rows=[fx.image_row(file=src)]), [])

    # The format of nx-p keeps the evidence of «Как сделано» in the frontmatter, `screens:`, and the body holds no picture.

    def screens(self, *items):
        """The draft with a `screens:` block; an item is (src, alt)."""
        block = "screens:\n" + "".join(f'  - src: {src}\n    alt: "{alt}"\n    caption: "Подпись"\n' for src, alt in items)
        return DRAFT.replace("kind: guide\n", "kind: guide\n" + block)

    def test_a_screen_of_the_frontmatter_with_a_row_a_file_an_alt_and_a_plain_name_is_clean(self):
        self.assertEqual(self.run_check(self.screens((IMG_SRC, "Меню LG"))), [])

    def test_a_screen_without_a_row_is_matched_by_the_address_written_in_the_frontmatter(self):
        text = self.screens((IMG_SRC, "Меню LG"))
        self.assertEqual(self.run_check(text, rows=[]), [(line_of(text, "  - src:"), "images", "картинки нет в Images")])
        self.assertEqual(self.run_check(text, rows=[fx.image_row(file="public" + IMG_SRC)]), [])

    def test_a_screen_with_an_empty_alt_is_one_finding(self):
        text = self.screens((IMG_SRC, ""))
        self.assertEqual(self.run_check(text), [(line_of(text, "  - src:"), "alt", "пусто")])

    def test_a_screen_with_a_generic_name_a_missing_file_or_a_metadata_block_is_one_finding_of_its_kind(self):
        generic = "/images/image1.jpg"
        fx.write(self.root, "public" + generic, fx.webp())
        text = self.screens((generic, "Меню LG"))
        self.assertEqual(self.run_check(text, rows=[fx.image_row(file=generic)]), [(line_of(text, "  - src:"), "images", "общее имя файла: image1.jpg")])
        absent = "/images/smart-tv/none.webp"
        text = self.screens((absent, "Меню LG"))
        self.assertEqual(self.run_check(text, rows=[fx.image_row(file=absent)]), [(line_of(text, "  - src:"), "images", NO_FILE)])
        fx.write(self.root, "public" + IMG_SRC, fx.webp(exif=True))
        text = self.screens((IMG_SRC, "Меню LG"))
        self.assertEqual(self.run_check(text), [(line_of(text, "  - src:"), "images", EXIF)])

    def test_every_screen_is_checked_on_the_line_of_its_own_src(self):
        second = "/images/smart-tv/second.webp"
        fx.write(self.root, "public" + second, fx.webp(exif=True))
        text = self.screens((IMG_SRC, "Меню LG"), (second, ""))
        src = [n for n, l in enumerate(text.splitlines(), 1) if l.startswith("  - src:")]
        rows = [fx.image_row(), fx.image_row(file=second, id="i2")]
        self.assertEqual(sorted(self.run_check(text, rows=rows)), [(src[1], "alt", "пусто"), (src[1], "images", EXIF)])

    def test_the_rules_of_the_kind_apply_to_a_screen(self):
        text = self.screens((IMG_SRC, "Меню LG"))
        row = fx.image_row(source="generated")
        self.assertEqual(self.run_check(text, rows=[row]), [(line_of(text, "  - src:"), "images",
                                                             f"Images brief:{self.row_line(row)}: evidence без source вида manual YYYY-MM-DD")])

    def test_a_generated_illustration_is_no_evidence_whatever_its_place_in_the_brief(self):
        text = self.screens((IMG_SRC, "Меню LG"))
        for section in ("cover", "social", "intro"):
            with self.subTest(section=section):
                row = fx.image_row(kind="illustration", source="generated", section=section, prompt="Тёплая гостиная вечером")
                self.assertEqual(self.run_check(text, rows=[row]), [(line_of(text, "  - src:"), "images",
                    f"Images brief:{self.row_line(row)}: illustration в списке заголовка данных — ей место во вступлении, на обложке или в превью")])

    def test_a_diagram_has_the_layout_source_in_the_draft_check_too(self):
        for source in ("", "generated", "manual 2026-11-04"):
            with self.subTest(source=source):
                row = fx.image_row(kind="diagram", source=source)
                self.assertEqual(self.run_check(rows=[row]), [(line_of(self.draft(), "<img"), "images",
                                                               f"Images brief:{self.row_line(row)}: diagram без source layout")])


class GenericNameTest(unittest.TestCase):
    """A name a camera, a phone or an operating system gives says nothing about what the picture shows."""

    def test_names_of_operating_systems_cameras_and_phones(self):
        for name in ("Screenshot 2026-11-04 at 12.00.00.png", "Screenshot 2026-11-04 at 12.00.00 PM.png", "Screen Shot 2026-11-04.png",
                     "Снимок экрана 2026-11-04 в 12.00.00.png", "IMG-20241104-WA0001.jpg", "DSC_0001.JPG", "PXL_20241104_120000.jpg",
                     "Untitled.png", "image (1).png"):
            with self.subTest(name=name):
                self.assertTrue(draft_file.is_generic_name(name))

    def test_numbers_only_or_a_bare_generic_word(self):
        for name in ("image1.jpg", "IMG_1234.JPG", "screenshot.png", "фото2.webp", "photo-3.jpeg", "1.png", "2026-11-04.png", "СНИМОК ЭКРАНА.png"):
            with self.subTest(name=name):
                self.assertTrue(draft_file.is_generic_name(name))

    def test_a_name_with_a_word_of_its_own_is_not_generic(self):
        for name in ("02-pricing-constructor-packages.png", "smart-tv-samsung-menu.png", "lg-menu.webp", "image-lg-menu.png", "ekran-2021.png",
                     "Screenshot 2026-11-04 kabinet.png"):
            with self.subTest(name=name):
                self.assertFalse(draft_file.is_generic_name(name))


class MetadataTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def has(self, data, name="a.bin"):
        path = fx.write(self.tmp, name, data)
        return draft_file.has_metadata(path)

    def test_jpeg_png_and_webp_with_the_block(self):
        self.assertTrue(self.has(fx.jpeg(exif=True)))
        self.assertTrue(self.has(fx.png(exif=True)))
        self.assertTrue(self.has(fx.webp(exif=True)))

    def test_the_same_files_without_it(self):
        self.assertFalse(self.has(fx.jpeg()))
        self.assertFalse(self.has(fx.jpeg(xmp=True)))
        self.assertFalse(self.has(fx.png()))
        self.assertFalse(self.has(fx.webp()))

    def test_the_format_is_the_signature_not_the_extension(self):
        self.assertTrue(self.has(fx.png(exif=True), "a.jpg"))
        self.assertTrue(self.has(fx.jpeg(exif=True), "a.png"))
        self.assertFalse(self.has(fx.png(), "a.exif.jpg"))

    def test_a_cut_file_a_foreign_format_and_a_missing_file_have_no_block(self):
        for data in (fx.jpeg(exif=True)[:15], fx.jpeg(exif=True)[:26], fx.png(exif=True)[:20], fx.webp(exif=True)[:14],
                     b"GIF89a" + b"\x00" * 20, b"plain text", b""):
            with self.subTest(data=data[:12]):
                self.assertFalse(self.has(data))
        self.assertFalse(draft_file.has_metadata(self.tmp / "nope.jpg"))

    def test_the_block_after_a_large_chunk_is_found(self):
        for make in (fx.jpeg, fx.png, fx.webp):
            with self.subTest(make=make.__name__):
                self.assertTrue(self.has(make(exif=True, pad=60000)))
                self.assertFalse(self.has(make(pad=60000)))


class SummaryTest(unittest.TestCase):
    def test_counts_of_the_summary_line(self):
        draft = draft_file.parse(DRAFT)
        self.assertEqual(draft_file.summary(draft), (3, 1))


if __name__ == "__main__":
    unittest.main()
