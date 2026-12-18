"""Tests for brief_file.py — run: python3 -m unittest discover -s ~/.claude/skills/seo/tests -v"""
import csv
import datetime
import io
import os
import sys
import tempfile
import unicodedata
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "scripts"))
import article_fixtures as fx  # noqa: E402
import brief_file  # noqa: E402
import core_file  # noqa: E402
import map_file  # noqa: E402
import serp_file  # noqa: E402
from test_seo_status import Project  # noqa: E402

SECTIONS = ("Queries", "Serp", "Questions", "Links", "Genre", "Form", "Interview", "Claims", "Images")


class ParseTest(unittest.TestCase):
    def test_header_lines_and_every_section(self):
        brief = brief_file.parse(fx.brief_md())
        self.assertEqual(brief.findings, [])
        self.assertEqual((brief.cluster, brief.date), ("smart-tv", datetime.date(2026, 11, 4)))
        self.assertEqual(brief.page, ("smart-tv", "ru", "/kak-smotret/smart-tv-lg-samsung/"))
        self.assertEqual(sorted(brief.sections), sorted(SECTIONS))
        self.assertEqual(sorted(brief_file.SECTIONS), sorted(SECTIONS))

    def test_tables_come_through_md_tables_with_their_lines(self):
        text = fx.brief_md(answered=True, claims=True)
        brief = brief_file.parse(text)
        lines = text.splitlines()
        queries = brief.valid_rows("Queries")
        self.assertEqual([r.cells["query"] for r in queries], [fx.MAIN_QUERY, "русское тв на samsung smart tv"])
        self.assertEqual(queries[0].cells["volume_range"], "10–100")
        self.assertTrue(lines[queries[0].line - 1].startswith("| как смотреть русское тв на смарт тв"))
        self.assertEqual(brief.valid_rows("Interview")[0].cells["required"], "yes")
        self.assertEqual(brief.valid_rows("Claims")[0].cells["status"], "confirmed")
        self.assertEqual(brief.valid_rows("Images"), [])

    def test_a_missing_section_is_a_finding_of_the_whole_file(self):
        brief = brief_file.parse(fx.brief_md().replace("## Genre", "## Style"))
        self.assertEqual(brief.findings, [(0, "## Genre", "нет раздела")])

    def test_a_missing_column_is_a_finding_and_an_optional_one_is_not(self):
        text = fx.brief_md()
        no_range = "## Queries\n\n| query | geo | volume | volume_source |\n|---|---|---|---|\n| q | usa | unknown | источник |\n\n"
        self.assertEqual(brief_file.parse(text[:text.index("## Queries")] + no_range + text[text.index("## Serp"):]).findings, [])
        found = brief_file.parse(text.replace("| top_promises |", "| promises |")).findings
        self.assertEqual([(f, r) for _, f, r in found], [("top_promises", "нет колонки")])

    def test_header_lines_must_be_there_and_well_formed(self):
        text = fx.brief_md()
        self.assertEqual(brief_file.parse(text.replace("**Date:** 2026-11-04\n", "")).findings,
                         [(0, "**Date:**", "нет строки `**Date:** YYYY-MM-DD`")])
        self.assertEqual(brief_file.parse(text.replace("2026-11-04\n**Page", "2026-13-45\n**Page")).findings,
                         [(3, "**Date:**", "не дата YYYY-MM-DD")])
        self.assertEqual(brief_file.parse(text.replace("**Page:** smart-tv · ru · ", "**Page:** smart-tv · ru")).findings,
                         [(4, "**Page:**", "не вида `<page> · <lang> · <url>`")])
        self.assertEqual(brief_file.parse(text.replace("**Page:** smart-tv · ru · /kak-smotret/smart-tv-lg-samsung/\n", "")).findings,
                         [(0, "**Page:**", "нет строки `**Page:** <page> · <lang> · <url>`")])
        self.assertEqual(brief_file.parse(text.replace("# Brief: smart-tv", "# Требования")).findings,
                         [(0, "# Brief", "нет заголовка `# Brief: <cluster>`")])

    def test_header_lines_past_the_scan_window_are_not_read(self):
        text = fx.brief_md().replace("\n\n**Date:**", "\n" * (brief_file.BRIEF_DATE_SCAN_LINES + 1) + "**Date:**", 1)
        self.assertIn((0, "**Date:**", "нет строки `**Date:** YYYY-MM-DD`"), brief_file.parse(text).findings)

    def test_text_is_kept_by_line_for_the_scans(self):
        brief = brief_file.parse(fx.brief_md())
        self.assertEqual(brief.lines[0], "# Brief: smart-tv")


class DenyTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def deny(self, text):
        fx.write(self.root, brief_file.DENY_REL, text)
        return brief_file.read_deny(self.root)

    def test_no_file_is_none_and_a_finding_of_the_whole_file(self):
        self.assertIsNone(brief_file.read_deny(self.root))
        self.assertEqual(brief_file.deny_findings("текст", None, "deny.txt"), [(0, "deny.txt", "нет файла запретных строк")])

    def test_an_empty_file_means_no_forbidden_strings(self):
        self.assertEqual(self.deny(""), [])
        self.assertEqual(brief_file.deny_findings("любой текст", [], "deny.txt"), [])

    def test_comments_and_blank_lines_are_not_entries(self):
        self.assertEqual(self.deny("# Иванов\n\n   \n  Петров  \n"), ["Петров"])
        self.assertEqual(brief_file.deny_findings("# Иванов\nтут Иванов", ["Петров"], "deny.txt"), [])

    def test_a_substring_without_case_and_with_yo_equal_to_ye(self):
        entries = self.deny("федоров\n")
        text = "первая\nавтор — ФЁДОРОВ Иван\nтретья"
        self.assertEqual([line for line, _, _ in brief_file.deny_findings(text, entries, "deny.txt")], [2])
        self.assertEqual([line for line, _, _ in brief_file.deny_findings("Федоров", self.deny("Фёдоров"), "deny.txt")], [1])

    def test_a_comment_after_an_entry_is_cut_off_and_a_hash_inside_a_word_is_not_a_comment(self):
        entries = self.deny("Иванов  # настоящее имя\nПетров\t#без пробела после\n  # отступ и комментарий\nC#\nСидоров #\n")
        self.assertEqual(entries, ["Иванов", "Петров", "C#", "Сидоров"])
        text = "письмо Иванову\nответ Петрову\nпро C# и Сидорова\nбез имени"
        self.assertEqual([line for line, _, _ in brief_file.deny_findings(text, entries, "deny.txt")], [1, 2, 3])

    def test_the_unicode_form_of_the_entry_and_of_the_text_do_not_matter(self):
        def decomposed(text):
            self.assertNotEqual(unicodedata.normalize("NFD", text), text)  # the case is a real one: the forms differ
            return unicodedata.normalize("NFD", text)
        for entry, text in ((decomposed("Фёдоров"), "автор Фёдоров"), ("Фёдоров", decomposed("автор Фёдоров")),
                            (decomposed("Фёдоров"), decomposed("автор ФЁДОРОВ")), (decomposed("Фёдоров"), "автор Федоров"),
                            ("Йорк", decomposed("письмо Йорку")), (decomposed("Йорк"), "письмо Йорку")):
            with self.subTest(entry=entry, text=text):
                self.assertEqual([line for line, _, _ in brief_file.deny_findings(text, [entry], "deny.txt")], [1])

    def test_mask_replaces_every_place_an_entry_matches_the_way_the_check_matches_it(self):
        mask = brief_file.mask_deny
        self.assertEqual(mask("пункт ivanov-1 и IVANOV-2", ["Ivanov"]), "пункт …-1 и …-2")
        self.assertEqual(mask("автор Фёдоров, ФЕДОРОВ", ["федоров"]), "автор …, …")
        self.assertEqual(mask(unicodedata.normalize("NFD", "Фёдоров и Йорк"), [unicodedata.normalize("NFD", "фёдоров"), "йорк"]), "… и …")
        self.assertEqual(mask("ab", ["a", "b"]), "…")  # neighbours do not double the mark
        self.assertEqual(mask("Иванов и Петров", ["Иванов", "Петров"]), "… и …")

    def test_mask_leaves_a_text_alone_without_an_entry(self):
        self.assertEqual(brief_file.mask_deny("пункт ivanov-1", []), "пункт ivanov-1")
        self.assertEqual(brief_file.mask_deny("пункт ivanov-1", None), "пункт ivanov-1")
        self.assertEqual(brief_file.mask_deny("пункт ivanov-1", ["петров"]), "пункт ivanov-1")

    def test_a_stem_catches_the_cases_of_a_surname(self):
        text = "\n".join(["письмо Иванову", "ответ Ивановой", "про Иванова", "без имени"])
        found = brief_file.deny_findings(text, self.deny("Иванов"), "deny.txt")
        self.assertEqual([line for line, _, _ in found], [1, 2, 3])

    def test_a_finding_never_holds_the_string(self):
        found = brief_file.deny_findings("секретный Иванов тут", ["Иванов"], "deny.txt")
        self.assertEqual(len(found), 1)
        line, field, reason = found[0]
        self.assertEqual((line, field), (1, "deny.txt"))
        self.assertNotIn("Иванов", reason)
        self.assertIn("…", reason)

    def test_a_line_is_folded_once_however_many_entries_there_are(self):
        text = "\n".join(["первая", "вторая Иванов", "третья", "четвёртая"])
        with mock.patch.object(brief_file, "fold", wraps=brief_file.fold) as fold:
            found = brief_file.deny_findings(text, ["Иванов", "Петров", "Сидоров"], "deny.txt")
        self.assertEqual([line for line, _, _ in found], [2])
        self.assertEqual(fold.call_count, 3 + 4)  # the entries once, each line once

    def test_two_entries_on_one_line_are_one_finding(self):
        self.assertEqual(len(brief_file.deny_findings("Иванов и Петров", ["Иванов", "Петров"], "deny.txt")), 1)

    def test_email_and_phone_are_found_by_line_without_being_printed(self):
        text = "чисто\nписьмо: user@example.com\nтелефон +7 916 123-45-67\nещё чисто"
        found = brief_file.personal_findings(text)
        self.assertEqual([(line, field) for line, field, _ in found], [(2, "personal"), (3, "personal")])
        for _, _, reason in found:
            self.assertNotIn("example.com", reason)
            self.assertNotIn("916", reason)
            self.assertIn("…", reason)

    def test_dates_and_snapshot_names_are_not_phone_numbers(self):
        clean = ("**Date:** 2026-11-04\n| c1 | текст | 2026-11-04 | manual 2026-11-04 |\n"
                 f"| {fx.SNAPSHOT} | usa |\nобъём 1 000 000 запросов\n")
        self.assertEqual(brief_file.personal_findings(clean), [])
        self.assertEqual(brief_file.personal_findings(fx.brief_md(answered=True, claims=True)), [])

    def test_the_text_of_a_project_file_is_masked_the_same_way(self):
        self.assertEqual(len(brief_file.personal_findings("номер 2026-11-04 8 800 555 35 35")), 1)

    def test_a_git_index_line_is_not_a_phone_number(self):
        # The digits ending a hash plus the mode read as ten digits and a space: a quarter of real diffs would fail.
        index = "index 3f2a875..9c1d246 100644"
        self.assertEqual(brief_file.personal_findings(index + "\nindex 3f2a875..9c1d246\n"), [])
        # a phone number next to it is still found, and so is the same text as a context line of the diff (leading space)
        self.assertEqual([n for n, _, _ in brief_file.personal_findings(index + "\n+8 800 555 35 35\n index 3f2a875..9c1d246 100644")], [2, 3])

    def test_a_query_string_is_a_finding_unless_it_is_part_of_a_source_address(self):
        row = f"| c1 | текст | «цитата» | {fx.EUR_LEX} | | confirmed |"
        self.assertEqual([line for line, _, _ in brief_file.personal_findings(row)], [1])
        self.assertEqual(brief_file.personal_findings(row, [fx.EUR_LEX]), [])
        # another address with a query string on the same line, and the tail of a longer address, are not the source address
        for text in (f"{row} https://example.org/a?id=5", f"{row[:-1]}&utm=1 |"):
            with self.subTest(text=text[-20:]):
                self.assertEqual([line for line, _, _ in brief_file.personal_findings(text, [fx.EUR_LEX])], [1])

    def test_a_run_of_ten_to_fifteen_digits_is_a_phone_in_a_path_a_query_or_a_branch_name(self):
        for text in ("https://wa.me/79991234567", "https://api.whatsapp.com/send/?phone=79991234567", "seo/article-79991234567",
                     "https://wa.me/+79991234567", "https://example.org/p/1234567890", "https://example.org/p/123456789012345"):
            with self.subTest(text=text):
                self.assertEqual(brief_file.personal_findings(text), [(1, "personal", "email, телефон или query-строка со значением: …")])

    def test_other_numbers_of_the_domain_are_not_phones(self):
        clean = ("arxiv.org/abs/2311.09735", "2026-11-03-usa-kak-smotret-2981da.json", fx.SNAPSHOT, "index abc1234..def5678 100644",
                 "https://example.org/p/123456789", "https://example.org/p/1234567890123456", "https://example.org/abc1234567890",
                 "https://example.org/12345678901x", "https://web.archive.org/web/20261104120000/https://example.org/a")
        for text in clean:
            with self.subTest(text=text):
                self.assertEqual(brief_file.personal_findings(text), [])
        self.assertEqual(brief_file.personal_findings(fx.EUR_LEX, [fx.EUR_LEX]), [])
        self.assertEqual(brief_file.personal_findings(fx.EUR_LEX_ARCHIVE, [fx.EUR_LEX_ARCHIVE]), [])

    def test_a_calendar_timestamp_is_a_date_and_any_other_fourteen_digits_are_not(self):
        self.assertEqual(brief_file.personal_findings("https://example.org/20261104120000"), [])
        self.assertEqual(len(brief_file.personal_findings("https://example.org/79991234567890")), 1)
        self.assertEqual(len(brief_file.personal_findings("https://example.org/20261304120000")), 1)  # month 13

    def test_a_phone_number_inside_a_source_address_is_still_a_finding(self):
        for address in ("https://wa.me/79991234567", "https://example.org/send?phone=79991234567"):
            with self.subTest(address=address):
                self.assertEqual(len(brief_file.personal_findings(f"| {address} |", [address])), 1)

    def test_an_email_inside_a_source_address_is_still_a_finding(self):
        for address in (fx.EUR_LEX + "&email=a@b.co", "https://example.org/a/user@example.com/"):
            with self.subTest(address=address):
                found = brief_file.personal_findings(f"| {address} |", [address])
                self.assertEqual(found, [(1, "personal", "email, телефон или query-строка со значением: …")])

    def test_an_address_is_judged_wherever_a_line_holds_it_and_html_escaping_is_the_callers_business(self):
        address = "https://example.org/a?x=1&y=2"
        escaped = "https://example.org/a?x=1&amp;y=2"
        self.assertEqual(brief_file.personal_findings(f'<a href="{address}">', [address]), [])
        self.assertEqual(len(brief_file.personal_findings(f'<a href="{escaped}">', [address])), 1)
        self.assertEqual(brief_file.personal_findings(f'<a href="{escaped}">', [address, escaped]), [])

    def test_a_list_of_act_numbers_is_not_a_phone_number(self):
        # the rule of audit_measures cuts each `/…` token and joins the numbers left of it: `2022  2022  2022`
        for text in (fx.ACT_ITEM, fx.ACT_QUOTE, "Регламент № 833/2014, 2022/350,2022/879 и «2022/2474»", "(2022/350, 2022/879, 2022/2474)",
                     "2022/350, 833/2014, 2022/2474, 2022/879"):
            with self.subTest(text=text[-30:]):
                self.assertEqual(brief_file.personal_findings(text), [])

    def test_digits_split_by_dots_slashes_or_dashes_around_a_date_like_group_are_a_phone(self):
        reason = "email, телефон или query-строка со значением: …"
        numbers = ("тел. 01.23.45.67.89", "тел. +33 1.23.45.67.89", "моб. 0171/1234567", "тел. 8-4012-12-34-56",
                   "(0171) 1234567", "+49 171 1234567")
        for text in numbers:
            with self.subTest(text=text):
                self.assertEqual(brief_file.personal_findings(text), [(1, "personal", reason)])
        self.assertEqual([n for n, _, _ in brief_file.personal_findings("\n".join(numbers[:4]))], [1, 2, 3, 4])

    def test_dates_versions_and_identifiers_stay_clean_beside_the_split_number_rule(self):
        clean = ("2026-11-04", "04.11.2026", "с 04.11.2026 по 10.11.2026", "версия 3.11.4 от 2026-11-03", "2022/350", "833/2014",
                 "https://example.org/p/1234567890123456", "https://example.org/p/123456789/", "arxiv.org/abs/2311.09735",
                 "2026-11-03-usa-kak-smotret-2981da.json", "docs/_local/seo/serp/2026-11-03-usa-q-2981da.json", "x 2026-11-04-usa.csv",
                 "168292/03.04.05.01/2023", "doi 10.1234/abcd.5678", "1 000 000 запросов", "10–100")
        for text in clean:
            with self.subTest(text=text):
                self.assertEqual(brief_file.personal_findings(text), [])

    def test_a_dotted_date_followed_by_a_number_and_an_ip_address_are_not_phone_numbers(self):
        clean = ("Проверено 04.11.2026 10 сервисов", "04.11.2026 10:30", "04.11.2026 12:30", "обновлено 14.11.2026 12 раз",
                 "проверено 4.1.2026 1234 раза", "DNS 176.103.130.130", "шлюз 192.168.1.100", "Comss DNS: 83.220.169.155.",
                 "`192.168.1.100:8080`", "подсеть 192.168.1.0/24", "DNS 176.103.130.130 и 176.103.130.131", "| 04.11.2026 | 192.168.1.100 |")
        for text in clean:
            with self.subTest(text=text):
                self.assertEqual(brief_file.personal_findings(text), [])

    def test_a_phone_number_beside_a_dotted_date_or_an_ip_address_is_still_found(self):
        reason = "email, телефон или query-строка со значением: …"
        found = ("Проверено 04.11.2026, тел. 8 800 555 35 35", "04.11.2026 01.23.45.67.89", "DNS 176.103.130.130, тел. 01.23.45.67.89",
                 "тел. +33 1.23.45.67.89 от 04.11.2026", "шлюз 192.168.1.100 тел. 0171/1234567")
        for text in found:
            with self.subTest(text=text):
                self.assertEqual(brief_file.personal_findings(text), [(1, "personal", reason)])

    def test_a_dotted_group_that_is_no_date_and_no_ip_address_stays_a_phone_number(self):
        # an octet above 255, a fifth group, a digit running on and a month above 12 each leave the chain as it was
        for text in ("тел. 495.123.45.67", "тел. 812.345.67.89", "тел. 1.192.168.1.100", "192.168.1.1000", "04.11.202610",
                     "7.04.11.2026 1234", "04.13.2026 123"):
            with self.subTest(text=text):
                self.assertEqual(len(brief_file.personal_findings(text)), 1)

    def test_a_date_inside_a_longer_chain_of_digits_is_no_date_and_a_lone_one_is(self):
        mask = brief_file.DATE_MASK
        self.assertEqual(mask.sub("_", "с 2026-11-04 по 2026-11-05, 2026-11-03-usa"), "с _ по _, _-usa")
        for kept in ("8-4012-12-34-56", "20261-11-04", "2026-11-045", "2026-11-04-12-30"):
            with self.subTest(text=kept):
                self.assertEqual(mask.sub("_", kept), kept)

    def test_a_phone_number_is_still_found_beside_act_numbers_and_inside_a_longer_token(self):
        reason = "email, телефон или query-строка со значением: …"
        for text in ("+7 999 123-45-67", "wa.me/79991234567", "?phone=79991234567", "seo/article-79991234567",
                     f"{fx.ACT_QUOTE}, +7 999 123-45-67", f"{fx.ACT_QUOTE}, телефон 79991234567",
                     "+7 999 123-45/2014"):
            with self.subTest(text=text):
                self.assertEqual(brief_file.personal_findings(text), [(1, "personal", reason)])

    def test_an_act_number_is_masked_only_as_a_token_of_its_own(self):
        def mask(text):
            return brief_file.ACT_NUMBER.sub("_", text)
        self.assertEqual(mask("(2022/350, 833/2014 и «2022/2474». 2022/879."), "(_, _ и «_». _.")
        for kept in ("+7 999 123-45/2014", "wa.me/2022/350", "x2022/350", "2022/350/CFSP", "2022/350.5", "2022/350-45", "2022/3504567",
                     "12345/2022", "7999/1234567", "79991234567/2022", "12/34"):
            with self.subTest(text=kept):
                self.assertEqual(mask(kept), kept)


class WorktreesTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name).resolve()
        self.p = Project(self.tmp / "proj")
        self.second = self.tmp / "second"
        self.p.git("worktree", "add", "-q", "-b", "seo/article-smart-tv", str(self.second))
        self.roots = brief_file.worktree_roots(self.p.git("worktree", "list", "--porcelain"))

    def tearDown(self):
        self._tmp.cleanup()

    def test_roots_of_the_porcelain_listing_skip_a_bare_entry(self):
        out = ("worktree /a/proj\nHEAD 1111\nbranch refs/heads/main\n\n"
               "worktree /a/with space\nHEAD 2222\nbranch refs/heads/seo/x\n\n"
               "worktree /a/bare.git\nbare\n\n")
        self.assertEqual(brief_file.worktree_roots(out), [Path("/a/proj"), Path("/a/with space")])
        self.assertEqual(brief_file.worktree_roots(""), [])
        self.assertEqual(self.roots, [self.p.path, self.second])

    def test_a_brief_and_a_draft_of_the_second_copy_are_found_with_its_path(self):
        fx.write(self.second, "docs/seo/briefs/smart-tv.md", fx.brief_md())
        fx.write(self.second, f"docs/seo/drafts/{fx.DRAFT_NAME}", fx.draft_md())
        found = brief_file.locate(self.p.path, self.roots)
        self.assertEqual(found.briefs, {"smart-tv": [brief_file.Found(self.second, self.second / "docs/seo/briefs/smart-tv.md")]})
        self.assertEqual(found.drafts, {"smart-tv-lg-samsung": [brief_file.Found(self.second, self.second / f"docs/seo/drafts/{fx.DRAFT_NAME}")]})
        self.assertEqual(found.findings, [])

    def test_the_current_copy_is_listed_once_and_first(self):
        fx.write(self.p.path, "docs/seo/briefs/smart-tv.md", fx.brief_md())
        found = brief_file.locate(self.p.path, self.roots)
        self.assertEqual(found.briefs, {"smart-tv": [brief_file.Found(self.p.path, self.p.path / "docs/seo/briefs/smart-tv.md")]})

    def test_one_page_in_two_copies_is_a_finding_naming_both(self):
        fx.write(self.p.path, "docs/seo/briefs/smart-tv.md", fx.brief_md())
        fx.write(self.second, "docs/seo/briefs/smart-tv.md", fx.brief_md())
        found = brief_file.locate(self.p.path, self.roots)
        self.assertEqual([f.root for f in found.briefs["smart-tv"]], [self.p.path, self.second])
        self.assertEqual(len(found.findings), 1)
        rel, reason = found.findings[0]
        self.assertEqual(rel, "docs/seo/briefs/smart-tv.md")
        self.assertIn(str(self.p.path), reason)
        self.assertIn(str(self.second), reason)

    def test_an_empty_list_reads_the_root_only(self):
        fx.write(self.second, "docs/seo/briefs/smart-tv.md", fx.brief_md())
        fx.write(self.p.path, "docs/seo/briefs/other.md", fx.brief_md())
        found = brief_file.locate(self.p.path, [])
        self.assertEqual(sorted(found.briefs), ["other"])

    def test_a_listed_copy_that_is_gone_is_skipped(self):
        found = brief_file.locate(self.p.path, [self.p.path, self.tmp / "vanished"])
        self.assertEqual((found.briefs, found.drafts, found.findings), ({}, {}, []))

    @unittest.skipIf(os.geteuid() == 0, "root lists any folder")
    def test_a_folder_nobody_may_list_holds_no_page_for_this_run(self):
        fx.write(self.p.path, "docs/seo/briefs/smart-tv.md", fx.brief_md())
        fx.write(self.p.path, f"docs/seo/drafts/{fx.DRAFT_NAME}", fx.draft_md())
        folder = self.p.path / "docs/seo/briefs"
        folder.chmod(0)
        try:
            found = brief_file.locate(self.p.path, [])
        finally:
            folder.chmod(0o755)
        self.assertEqual((found.briefs, sorted(found.drafts)), ({}, ["smart-tv-lg-samsung"]))

    def test_files_that_are_not_slug_md_are_not_pages(self):
        fx.write(self.p.path, "docs/seo/briefs/Notes.md", "x")
        fx.write(self.p.path, "docs/seo/briefs/.DS_Store", "x")
        fx.write(self.p.path, "docs/seo/drafts/readme.txt", "x")
        found = brief_file.locate(self.p.path, [])
        self.assertEqual((found.briefs, found.drafts), ({}, {}))


def line_of(text, start):
    return next(n for n, l in enumerate(text.splitlines(), 1) if l.startswith(start))


def core_without_range():
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(fx.CORE_HEADER[:-1])
    writer.writerows(row[:-1] for row in fx.CORE_ROWS)
    return out.getvalue()


class CheckBase(unittest.TestCase):
    """The clean fixture project and the call of parse and check on a brief text."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        fx.make_project(self.root)

    def tearDown(self):
        self._tmp.cleanup()

    def check(self, text=None, map_text=None, core_text=None, deny=(), name="smart-tv.md", today=fx.TODAY, page="smart-tv"):
        """The findings of parse and check together; `deny` None stands for a project without deny.txt."""
        if map_text is not None:
            fx.write(self.root, "docs/seo/map.md", map_text)
        if core_text is not None:
            fx.write(self.root, "docs/seo/core.csv", core_text)
        brief = brief_file.parse(fx.brief_md() if text is None else text)
        m = map_file.parse((self.root / "docs/seo/map.md").read_text(encoding="utf-8"))
        row = next((r for r in m.valid_rows("Pages") if r.cells["page"] == page), None)
        brief_file.check(brief, row, m, core_file.read(self.root), self.root, datetime.date.fromisoformat(today),
                         None if deny is None else list(deny), name)
        return brief.findings


class CheckTest(CheckBase):
    """One finding per kind on the clean fixture; the fixture itself is clean."""

    def test_the_clean_fixture_has_no_finding_and_counts(self):
        self.assertEqual(self.check(), [])
        self.assertEqual(self.check(fx.brief_md(answered=True, claims=True)), [])
        self.assertEqual(brief_file.summary(brief_file.parse(fx.brief_md())), (3, 2, 0, 0))
        self.assertEqual(brief_file.summary(brief_file.parse(fx.brief_md(answered=True, claims=True))), (3, 2, 1, 1))

    def test_a_page_outside_the_map_stops_the_checks_that_need_its_row(self):
        text = fx.brief_md()
        self.assertEqual(self.check(page="no-such"), [(line_of(text, "**Page:**"), "**Page:**", "страницы нет в карте")])

    def test_a_page_outside_the_knowledge_base_kinds(self):
        map_text = fx.MAP_MD.replace("| smart-tv | question | obzory |", "| smart-tv | service | |")
        self.assertEqual(self.check(map_text=map_text),
                         [(line_of(fx.brief_md(), "**Page:**"), "kind", "не hub, entity или question")])

    def test_the_title_names_the_cluster_of_the_page_and_the_file(self):
        text = fx.brief_md().replace("# Brief: smart-tv", "# Brief: other")
        self.assertEqual(self.check(text), [(1, "# Brief", "не равен кластеру страницы (smart-tv)")])
        self.assertEqual(self.check(name="other.md"), [(1, "# Brief", "не равен имени файла (other.md)")])
        self.assertEqual(self.check(name=None), [])

    def test_the_page_line_follows_the_row_of_the_map(self):
        text = fx.brief_md().replace("/kak-smotret/smart-tv-lg-samsung/\n", "/kak-smotret/other/\n", 1)
        self.assertEqual(self.check(text), [(4, "**Page:**", f"расходится со строкой карты: smart-tv · ru · {fx.URL}")])

    def test_the_date_is_not_later_than_today(self):
        self.assertEqual(self.check(fx.brief_md(date="2026-11-05")), [(3, "**Date:**", "позже сегодня")])
        self.assertEqual(self.check(fx.brief_md(date="2026-11-05"), today="2026-11-05"), [])

    def test_queries_repeat_the_cluster_rows_of_the_core(self):
        text = fx.brief_md()
        second = "| русское тв на samsung smart tv | usa | 50 | Google Keyword Planner | |\n"
        self.assertEqual(self.check(text.replace(second, "")),
                         [(line_of(text, "| query | geo"), "Queries", "нет строки ядра: русское тв на samsung smart tv")])
        extra = text.replace(second, second + "| лишний запрос | usa | unknown | | |\n")
        self.assertEqual(self.check(extra), [(line_of(extra, "| лишний запрос"), "query", "нет в ядре кластера")])

    def test_a_value_of_a_query_row_differing_from_the_core(self):
        text = fx.brief_md()
        row2, row1 = line_of(text, "| русское тв на samsung"), line_of(text, "| как смотреть русское тв на смарт тв |")
        cases = (("| usa | 50 | Google", "| usa | 60 | Google", row2, "volume", "в ядре: 50"),
                 ("| 50 | Google Keyword Planner | |", "| 50 | Planner | |", row2, "volume_source", "в ядре: Google Keyword Planner"),
                 ("| 10–100 |", "| 10–1K |", row1, "volume_range", "в ядре: 10–100"))
        for old, new, line, field, reason in cases:
            with self.subTest(field=field):
                self.assertEqual(self.check(text.replace(old, new)), [(line, field, reason)])

    def test_a_range_needs_the_core_column(self):
        text = fx.brief_md()
        found = self.check(text, core_text=core_without_range())
        self.assertEqual(found, [(line_of(text, "| как смотреть русское тв на смарт тв |"), "volume_range", "в ядре нет колонки volume_range")])
        self.assertEqual(self.check(text.replace("| 10–100 |", "| |"), core_text=core_without_range()), [])

    def test_serp_names_a_snapshot_that_exists_with_its_geo_and_promises(self):
        text = fx.brief_md()
        missing = text.replace(fx.SNAPSHOT, "2026-11-03-usa-nope-123456.json", 1)
        self.assertEqual(self.check(missing), [(line_of(missing, "| 2026-11-03-usa-nope"), "snapshot", "нет такого снимка")])
        outside = text.replace(fx.SNAPSHOT, "../" + fx.SNAPSHOT, 1)
        self.assertEqual(self.check(outside), [(line_of(outside, "| ../2026"), "snapshot", "не имя файла")])
        line = line_of(text, f"| {fx.SNAPSHOT}")
        self.assertEqual(self.check(text.replace("| usa | пошаговая", "| uk | пошаговая")), [(line, "geo", "не совпадает со снимком (usa)")])
        self.assertEqual(self.check(text.replace("пошаговая установка приложения на LG и Samsung; список бесплатных приложений", "")),
                         [(line, "top_promises", "пусто")])

    def test_a_snapshot_named_by_many_rows_is_read_once_per_check(self):
        text = fx.brief_md().replace("| Что делать, если приложения нет в каталоге телевизора? | interview:i1 |",
                                     f"| Как смотреть русское ТВ на смарт ТВ? | paa:{fx.SNAPSHOT} |", 1)
        self.assertEqual(text.count(f"paa:{fx.SNAPSHOT}"), 2)  # two questions and the Serp row name the one file
        with mock.patch.object(brief_file.serp_file, "read", wraps=serp_file.read) as read:
            self.check(text)
        self.assertEqual(read.call_count, 1)

    def test_serp_snapshot_with_findings_of_its_own(self):
        fx.write(self.root, fx.SNAPSHOT_REL, '{"source": "other"}')
        self.assertEqual([r for _, f, r in self.check() if f == "snapshot"], ["снимок с нарушениями"])

    def test_question_source_is_one_of_the_five_forms(self):
        text = fx.brief_md()
        row = line_of(text, "| Как смотреть русское ТВ на смарт ТВ?")
        forms = "не paa:<снимок>, suggestion:<снимок>, core, interview:<id>, author YYYY-MM-DD"
        self.assertEqual(self.check(text.replace("| core |", "| блог |")), [(row, "source", forms)])
        self.assertEqual(self.check(text.replace("| core |", "| author 4 ноября |")), [(row, "source", forms)])
        self.assertEqual(self.check(text.replace("| core |", "|  |")), [(row, "source", "пусто")])
        self.assertEqual(self.check(text.replace("| core |", "| author 2026-11-05 |")), [(row, "source", "дата позже сегодня")])

    def test_question_sources_name_something_that_holds_the_question(self):
        text = fx.brief_md()
        first, second, third = (line_of(text, f"| {q}") for q in (
            "Как смотреть русское ТВ на Samsung", "Как смотреть русское ТВ на смарт", "Что делать, если приложения"))
        self.assertEqual(self.check(text.replace("interview:i1", "interview:i9")), [(third, "source", "нет строки Interview i9")])
        self.assertEqual(self.check(text.replace("paa:" + fx.SNAPSHOT, "paa:2026-11-03-usa-nope-123456.json")),
                         [(first, "source", "нет такого снимка")])
        self.assertEqual(self.check(text.replace("Как смотреть русское ТВ на Samsung Smart TV?", "Другой вопрос?")),
                         [(first, "source", "вопроса нет в paa снимка")])
        self.assertEqual(self.check(text.replace("Как смотреть русское ТВ на смарт ТВ?", "Совсем другой вопрос?")),
                         [(second, "source", "вопроса нет среди запросов ядра кластера")])
        suggestion = text.replace("| Как смотреть русское ТВ на смарт ТВ? | core |", f"| Как смотреть русское ТВ на смарт ТВ? | suggestion:{fx.SNAPSHOT} |")
        self.assertEqual(self.check(suggestion), [(second, "source", "вопроса нет в suggestions снимка")])

    def test_every_source_form_passes_when_it_holds(self):
        text = fx.brief_md().replace("| Как смотреть русское ТВ на смарт ТВ? | core |",
                                     f"| Как смотреть русское ТВ на LG Smart TV? | suggestion:{fx.SNAPSHOT} |")
        more = "| Нужен ли VPN? | author 2026-11-04 | Samsung: установка |\n| Как смотреть русское тв на смарт тв | core | Samsung: установка |\n"
        self.assertEqual(self.check(text.replace("в каталоге |\n\n## Links", "в каталоге |\n" + more + "\n## Links")), [])

    def test_a_question_is_planned_into_a_heading(self):
        text = fx.brief_md()
        planned = text.replace("| core | Samsung: установка |", "| core | |")
        self.assertEqual(self.check(planned), [(line_of(text, "| Как смотреть русское ТВ на смарт"), "answer_in", "пусто")])

    def test_links_repeat_the_rows_of_the_map_from_this_page(self):
        text = fx.brief_md()
        extra = text.replace("| obzory | обзоры | ru |\n", "| obzory | обзоры | ru |\n| expert | автор | ru |\n")
        self.assertEqual(self.check(extra), [(line_of(extra, "| expert | автор"), "to", "нет связи в карте от smart-tv")])
        self.assertEqual(self.check(text.replace("| main | русское тв за границей | ru |\n", "")),
                         [(line_of(text, "| to | anchor"), "Links", "нет связи карты smart-tv → main")])
        self.assertEqual(self.check(text.replace("| obzory | обзоры | ru |", "| obzory | обзор | ru |")),
                         [(line_of(text, "| obzory | обзоры"), "anchor", "в карте: обзоры")])

    def test_genre_rows_name_a_source(self):
        text = fx.brief_md()
        self.assertEqual(self.check(text.replace("| личный опыт автора | .specify/memory/constitution.md, принцип V |", "| личный опыт автора | |")),
                         [(line_of(text, "| личный опыт автора | .specify"), "source", "пусто")])

    def test_form_has_history_and_description_rows(self):
        text = fx.brief_md()
        header = line_of(text, "| part | present")
        rows = {part: next(l for l in text.splitlines(keepends=True) if l.startswith(f"| {part} |")) for part in ("history", "description")}
        for part, row in rows.items():
            with self.subTest(part=part):
                self.assertEqual(self.check(text.replace(row, "")), [(header, "Form", f"нет строки {part}")])

    def test_form_rows_say_why(self):
        text = fx.brief_md()
        history = line_of(text, "| history")
        self.assertEqual(self.check(text.replace("хронологии нет: у темы", "у темы")),
                         [(history, "reason", "при no причина начинается с «хронологии нет:»")])
        self.assertEqual(self.check(text.replace("| history | no |", "| history | maybe |")),
                         [(history, "present", "не yes и не no")])
        self.assertEqual(self.check(text.replace("| history | no |", "| history | yes |")), [])
        self.assertEqual(self.check(text.replace("| description | yes | снимок usa: топ обещает «список бесплатных приложений»; наше — какой способ работает на LG и Samsung |",
                                                 "| description | yes | |")),
                         [(line_of(text, "| description"), "reason", "пусто: сверка описания с выдачей")])

    def test_email_phone_and_query_string_in_any_cell(self):
        text = fx.brief_md()
        row = line_of(text, "| личный опыт автора | .specify")
        for added in (", user@example.com", ", +7 916 123-45-67", ", https://example.org/a?id=5"):
            with self.subTest(added=added):
                found = self.check(text.replace("принцип V", "принцип V" + added))
                self.assertEqual(found, [(row, "personal", "email, телефон или query-строка со значением: …")])

    def test_a_list_of_act_numbers_in_any_cell_is_not_a_phone_number(self):
        text = fx.brief_md()
        self.assertEqual(self.check(text.replace("принцип V", "принцип V, " + fx.ACT_ITEM)), [])
        row = line_of(text, "| личный опыт автора | .specify")
        found = self.check(text.replace("принцип V", f"принцип V, {fx.ACT_QUOTE}, +7 916 123-45-67"))
        self.assertEqual(found, [(row, "personal", "email, телефон или query-строка со значением: …")])

    def test_a_forbidden_string_in_any_cell_and_a_missing_file(self):
        text = fx.brief_md()
        row = line_of(text, "| личный опыт автора | .specify")
        self.assertEqual(self.check(text.replace("принцип V", "принцип V, письмо Иванову"), deny=["Иванов"]),
                         [(row, "deny.txt", "строка из deny.txt: …")])
        self.assertEqual(self.check(deny=None), [(0, "deny.txt", "нет файла запретных строк")])


class InterviewTest(CheckBase):
    def test_required_is_yes_or_no(self):
        text = fx.brief_md()
        self.assertEqual(self.check(text.replace("| личный опыт автора | yes |", "| личный опыт автора | maybe |")),
                         [(line_of(text, "| i1 |"), "required", "не yes и не no")])

    def test_a_required_block_comes_from_a_genre_requirement(self):
        text = fx.brief_md()
        row = line_of(text, "| i1 |")
        self.assertEqual(self.check(text.replace("| i1 | личный опыт автора | yes |", "| i1 | другой блок | yes |")),
                         [(row, "block", "нет среди Genre.requirement")])
        self.assertEqual(self.check(text.replace("| i1 | личный опыт автора | yes |", "| i1 | другой блок | no |")), [])

    def test_block_and_requirement_are_equal_up_to_case_yo_and_spaces(self):
        text = fx.brief_md().replace("| личный опыт автора | .specify", "| Всё  о ТВ | .specify").replace(
            "| i1 | личный опыт автора |", "| i1 | все о тв |")
        self.assertEqual(self.check(text), [])

    def test_an_answer_carries_its_manual_source(self):
        text = fx.brief_md(answered=True)
        row = line_of(text, "| i1 |")
        self.assertEqual(self.check(text), [])
        for source in ("", "manual 4 ноября", "manual"):
            with self.subTest(source=source):
                self.assertEqual(self.check(text.replace("| manual 2026-11-04 |", f"| {source} |")),
                                 [(row, "source", "нужен manual YYYY-MM-DD")])
        self.assertEqual(self.check(text.replace("manual 2026-11-04", "manual 2026-11-05")), [(row, "source", "дата позже сегодня")])

    def test_a_required_block_without_an_answer_is_not_a_finding_of_the_brief(self):
        self.assertEqual(self.check(fx.brief_md()), [])

    def test_ids_are_unique_and_filled(self):
        text = fx.brief_md()
        row = next(l for l in text.splitlines(keepends=True) if l.startswith("| i1 |"))
        twice = text.replace(row, row + row)
        self.assertEqual(self.check(twice), [(line_of(twice, "| i1 |") + 1, "id", "повтор")])
        no_id = text.replace("| i1 |", "|  |").replace("interview:i1", "author 2026-11-04")
        self.assertEqual(self.check(no_id), [(line_of(text, "| i1 |"), "id", "пусто")])


class ClaimsTest(CheckBase):
    def text(self):
        return fx.brief_md(claims=True)

    def only(self, old, new, field, reason):
        text = self.text()
        self.assertEqual(self.check(text.replace(old, new)), [(line_of(text, "| c1 |"), field, reason)])

    def test_status_is_one_of_four(self):
        self.only("| confirmed | 2026-11-04 |", "| good | 2026-11-04 |", "status", "не confirmed, differs, unreachable или snippet-only")

    def test_checked_is_a_date_not_later_than_today(self):
        self.only("| confirmed | 2026-11-04 | webfetch", "| confirmed | 4 ноября | webfetch", "checked", "не дата YYYY-MM-DD")
        self.only("| confirmed | 2026-11-04 | webfetch", "| confirmed | 2026-11-05 | webfetch", "checked", "позже сегодня")

    def test_quote_and_via_are_filled_for_confirmed_and_differs(self):
        quote = "| «Приложение доступно в каталоге Content Store» |"
        self.only(quote, "|  |", "quote", "пусто при confirmed")
        self.only("| webfetch | no |", "|  | no |", "via", "пусто при confirmed")
        differs = self.text().replace("| confirmed |", "| differs |")
        self.assertEqual(self.check(differs.replace(quote, "|  |")), [(line_of(differs, "| c1 |"), "quote", "пусто при differs")])
        for status in ("unreachable", "snippet-only"):
            with self.subTest(status=status):
                self.assertEqual(self.check(self.text().replace("| confirmed |", f"| {status} |").replace(quote, "|  |").replace(
                    "| webfetch | no |", "|  | no |")), [])

    def test_via_is_one_of_four_tools(self):
        self.only("| webfetch | no |", "| wget | no |", "via", "не webfetch, curl, websearch или archive")
        for via in ("curl", "websearch", "archive"):
            with self.subTest(via=via):
                self.assertEqual(self.check(self.text().replace("| webfetch |", f"| {via} |")), [])

    def test_url_and_archive_are_addresses(self):
        self.only("| https://example.org/lg-content-store |", "| example.org/lg |", "url", "не http(s)://")
        self.only("lg-content-store | | confirmed", "lg-content-store | web.archive.org/x | confirmed", "archive", "не пуст и не http(s)://")
        self.assertEqual(self.check(self.text().replace("lg-content-store | | confirmed", "lg-content-store | https://web.archive.org/x | confirmed")), [])

    def test_legal_is_yes_or_no_and_a_legal_claim_needs_its_note(self):
        self.only("| webfetch | no |", "| webfetch | maybe |", "legal", "не yes и не no")
        self.only("| webfetch | no |", "| webfetch | yes |", "legal", "нет строки legal-note с текстом в Form")
        noted = self.text().replace("| webfetch | no |", "| webfetch | yes |").replace(
            "| legal-note | no | |", "| legal-note | yes | Текст не проверял юрист. |")
        self.assertEqual(self.check(noted), [])
        blank = self.text().replace("| webfetch | no |", "| webfetch | yes |").replace("| legal-note | no | |", "| legal-note | yes | |")
        self.assertEqual(self.check(blank), [(line_of(blank, "| c1 |"), "legal", "нет строки legal-note с текстом в Form")])

    def test_a_query_string_in_the_url_or_the_archive_of_a_claim_is_part_of_the_address(self):
        text = self.text()
        self.assertEqual(self.check(text.replace(fx.CLAIM_URL, fx.EUR_LEX)), [])
        self.assertEqual(self.check(text.replace("lg-content-store | | confirmed", f"lg-content-store | {fx.EUR_LEX_ARCHIVE} | confirmed")), [])

    def test_a_list_of_act_numbers_in_the_quote_of_a_claim_is_not_a_phone_number(self):
        quote = "«Приложение доступно в каталоге Content Store»"
        self.assertEqual(self.check(self.text().replace(quote, f"«{fx.ACT_QUOTE}»")), [])

    def test_a_phone_number_in_the_address_of_a_claim_is_found(self):
        self.only(fx.CLAIM_URL, "https://wa.me/79991234567", "personal", "email, телефон или query-строка со значением: …")

    def test_an_email_in_the_address_of_a_claim_is_found_once_by_line(self):
        reason = "email, телефон или query-строка со значением: …"
        self.only(fx.CLAIM_URL, fx.EUR_LEX + "&email=a@b.co", "personal", reason)
        self.only("lg-content-store | | confirmed", f"lg-content-store | {fx.EUR_LEX}&email=a@b.co | confirmed", "personal", reason)

    def test_a_query_string_outside_the_address_cells_of_a_claim_is_still_a_finding(self):
        reason = "email, телефон или query-строка со значением: …"
        self.only("| c1 | Приложение есть в каталоге телевизора |", "| c1 | Приложение https://example.org/a?id=5 |", "personal", reason)
        quote = "«Приложение доступно в каталоге Content Store»"
        self.only(quote, "«см. https://example.org/b?id=5»", "personal", reason)

    def test_the_query_string_of_another_address_in_another_row_is_still_a_finding(self):
        # the address of a claim is exempt as a whole string: a longer address of the same page keeps its query string
        text = self.text().replace("## Genre\n\n| requirement | source |\n|---|---|\n",
                                   f"## Genre\n\n| requirement | source |\n|---|---|\n| адрес | {fx.CLAIM_URL}?id=5 |\n")
        self.assertEqual([f for _, f, _ in self.check(text)], ["personal"])

    def test_a_claim_has_an_id_and_a_text_and_ids_are_unique(self):
        self.only("| c1 | Приложение есть в каталоге телевизора |", "| c1 |  |", "claim", "пусто")
        twice = self.text().replace(fx.CLAIM_ROW, fx.CLAIM_ROW * 2)
        self.assertEqual(self.check(twice), [(line_of(twice, "| c1 |") + 1, "id", "повтор")])


ILLUSTRATION = {"kind": "illustration", "source": "generated", "section": "intro", "prompt": "Тёплая гостиная вечером"}


class ImagesTest(CheckBase):
    """The plan of the pictures. The files are the author's and arrive later; check-draft judges them."""

    KIND = "не evidence, diagram или illustration"

    def text(self, *rows):
        return fx.brief_md() + "".join(rows)

    def line(self, *rows):
        """The line of the last of `rows` once they follow the brief."""
        return len(self.text(*rows).splitlines())

    def only(self, field, reason, **cells):
        row = fx.image_row(**cells)
        self.assertEqual(self.check(self.text(row)), [(self.line(row), field, reason)])

    def clean(self, **cells):
        self.assertEqual(self.check(self.text(fx.image_row(**cells))), [])

    def test_a_clean_row_of_each_kind_has_no_finding(self):
        self.clean()
        self.clean(kind="diagram", source="layout")
        for section in ("intro", "cover", "social"):
            with self.subTest(section=section):
                self.clean(**{**ILLUSTRATION, "section": section})

    def test_an_author_file_not_sent_yet_is_not_a_finding_of_the_plan(self):
        self.clean(file="", alt="", caption="")
        self.clean(source="")
        self.clean(file="", alt="", source="")
        self.clean(kind="diagram", source="layout", file="", alt="")
        self.clean(**{**ILLUSTRATION, "file": "", "alt": ""})

    def test_ids_are_filled_and_unique(self):
        row = fx.image_row()
        self.assertEqual(self.check(self.text(row, row)), [(self.line(row, row), "id", "повтор")])
        self.only("id", "пусто", id="")

    def test_kind_is_one_of_three_and_the_source_of_another_kind_is_nobodys_business(self):
        for kind in ("photo", ""):
            with self.subTest(kind=kind):
                self.only("kind", self.KIND, kind=kind)
        self.only("kind", self.KIND, kind="photo", source="generated")

    def test_section_and_shows_are_filled(self):
        self.only("section", "пусто", section="")
        self.only("shows", "пусто", shows="")
        self.only("section", "пусто", **{**ILLUSTRATION, "section": ""})

    def test_the_source_of_evidence_is_manual_with_a_date_not_later_than_today(self):
        for source in ("layout", "generated", "manual", "manual 4 ноября", "manual 2026-11"):
            with self.subTest(source=source):
                self.only("source", "нужен manual YYYY-MM-DD", source=source)
        self.only("source", "дата позже сегодня", source="manual 2026-11-05")
        self.clean(source="manual 2026-11-04")

    def test_a_diagram_has_the_source_layout_an_illustration_the_source_generated_and_an_empty_one_is_a_finding(self):
        for source in ("", "generated", "manual 2026-11-04"):
            with self.subTest(kind="diagram", source=source):
                self.only("source", "нужен layout", kind="diagram", source=source)
        for source in ("", "layout", "manual 2026-11-04"):
            with self.subTest(kind="illustration", source=source):
                self.only("source", "нужен generated", **{**ILLUSTRATION, "source": source})

    def test_an_illustration_has_a_prompt_whatever_its_place(self):
        for section in ("intro", "cover", "social"):
            with self.subTest(section=section):
                self.only("prompt", "пусто у illustration", **{**ILLUSTRATION, "section": section, "prompt": ""})

    def test_an_illustration_stands_in_the_intro_the_cover_or_the_preview(self):
        for section in ("Samsung: установка", "Частые вопросы", "body"):
            with self.subTest(section=section):
                self.only("section", "не intro, cover или social", **{**ILLUSTRATION, "section": section})

    def test_every_row_is_judged_on_its_own_line(self):
        rows = [fx.image_row(), fx.image_row(id="i2", kind="photo"), fx.image_row(id="i3", shows=""),
                fx.image_row(id="i4", **{**ILLUSTRATION, "prompt": ""})]
        text = self.text(*rows)
        first = self.line() + 1
        self.assertEqual(sorted(self.check(text)), [(first + 1, "kind", self.KIND), (first + 2, "shows", "пусто"),
                                                    (first + 3, "prompt", "пусто у illustration")])

    def test_a_row_failing_several_rules_is_a_finding_per_rule(self):
        row = fx.image_row(kind="illustration", source="", section="body", prompt="")
        self.assertEqual(sorted(self.check(self.text(row))), sorted((self.line(row), f, r) for f, r in (
            ("section", "не intro, cover или social"), ("source", "нужен generated"), ("prompt", "пусто у illustration"))))


def page_row(status="planned"):
    text = fx.MAP_MD.replace(f"| ru | {fx.URL} | planned |", f"| ru | {fx.URL} | {status} |")
    return next(r for r in map_file.parse(text).valid_rows("Pages") if r.cells["page"] == "smart-tv")


class StepTest(unittest.TestCase):
    TODAY = datetime.date(2026, 11, 4)

    def step(self, status="planned", brief=None, draft=False, max_age=90):
        parsed = None if brief is None else brief_file.parse(brief)
        return brief_file.step(page_row(status), parsed, draft, self.TODAY, max_age)

    def test_no_brief_is_the_brief_step(self):
        self.assertEqual(self.step(), brief_file.Step("brief", False, None))

    def test_a_required_block_without_an_answer_is_the_interview_step(self):
        self.assertEqual(self.step(brief=fx.brief_md()).name, "interview")

    def test_answers_without_a_confirmed_claim_are_the_claims_step(self):
        self.assertEqual(self.step(brief=fx.brief_md(answered=True)).name, "claims")
        differs = fx.brief_md(answered=True, claims=True).replace("| confirmed |", "| differs |")
        self.assertEqual(self.step(brief=differs).name, "claims")

    def test_answers_and_a_confirmed_claim_are_the_draft_step(self):
        self.assertEqual(self.step(brief=fx.brief_md(answered=True, claims=True)), brief_file.Step("draft", False, None))

    def test_an_optional_block_does_not_hold_the_interview(self):
        no_need = fx.brief_md(claims=True).replace("| i1 | личный опыт автора | yes |", "| i1 | личный опыт автора | no |")
        self.assertEqual(self.step(brief=no_need).name, "draft")

    def test_a_draft_file_is_the_integrate_step_with_or_without_a_brief(self):
        for status in ("planned", "draft"):
            with self.subTest(status=status):
                self.assertEqual(self.step(status, draft=True).name, "integrate")
                self.assertEqual(self.step(status, brief=fx.brief_md(), draft=True).name, "integrate")

    def test_a_draft_file_of_a_published_page_is_done_with_a_violation(self):
        step = self.step("published", draft=True)
        self.assertEqual((step.name, step.violation), ("done", "черновик опубликованной страницы (вторая копия текста)"))

    def test_a_page_the_map_calls_draft_or_published_without_a_file_is_done(self):
        for status in ("draft", "published"):
            with self.subTest(status=status):
                self.assertEqual(self.step(status), brief_file.Step("done", False, None))
                self.assertEqual(self.step(status, brief=fx.brief_md()).name, "done")

    def test_an_old_brief_is_stale_and_keeps_its_step(self):
        for date, stale in (("2026-08-06", False), ("2026-08-05", True)):
            with self.subTest(date=date):
                step = self.step(brief=fx.brief_md(date=date))
                self.assertEqual((step.name, step.stale), ("interview", stale))
        self.assertTrue(self.step(brief=fx.brief_md(answered=True, claims=True, date="2026-01-01")).stale)
        self.assertFalse(self.step(brief=fx.brief_md().replace("**Date:** 2026-11-04\n", "")).stale)

    def test_the_threshold_is_the_callers(self):
        self.assertTrue(self.step(brief=fx.brief_md(date="2026-11-01"), max_age=2).stale)

    def test_interview_progress_counts_required_blocks(self):
        self.assertEqual(brief_file.interview_progress(brief_file.parse(fx.brief_md())), (0, 1))
        self.assertEqual(brief_file.interview_progress(brief_file.parse(fx.brief_md(answered=True))), (1, 1))
        optional = fx.brief_md().replace("| i1 | личный опыт автора | yes |", "| i1 | личный опыт автора | no |")
        self.assertEqual(brief_file.interview_progress(brief_file.parse(optional)), (0, 0))


class StartedPageTest(unittest.TestCase):
    SECOND = "| second | question | obzory | second | ru | /kak-smotret/second/ | planned |\n"

    def located(self, *clusters):
        found = brief_file.Located()
        found.briefs = {c: [brief_file.Found(Path("/w"), Path(f"/w/docs/seo/briefs/{c}.md"))] for c in clusters}
        return found

    def map(self, status="planned"):
        text = fx.MAP_MD.replace("| smart-tv | question", self.SECOND + "| smart-tv | question").replace(
            f"| ru | {fx.URL} | planned |", f"| ru | {fx.URL} | {status} |")
        return map_file.parse(text)

    def test_the_first_planned_page_of_the_map_with_a_brief_anywhere(self):
        self.assertEqual(brief_file.started_page(self.map(), self.located("smart-tv")), "smart-tv")
        self.assertEqual(brief_file.started_page(self.map(), self.located("second", "smart-tv")), "second")

    def test_no_brief_no_started_page(self):
        self.assertIsNone(brief_file.started_page(self.map(), self.located()))
        self.assertIsNone(brief_file.started_page(self.map(), self.located("obzory", "main")))

    def test_a_page_the_map_calls_draft_or_published_is_not_started(self):
        for status in ("draft", "published"):
            with self.subTest(status=status):
                self.assertIsNone(brief_file.started_page(self.map(status), self.located("smart-tv")))


class StatusRowTest(unittest.TestCase):
    """The status of a page comes from the map of the working copy that carries its work (the procedure writes `draft` only there)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name).resolve()
        self.p = Project(self.tmp / "proj")
        fx.make_project(self.p.path)
        self.second = self.tmp / "second"
        self.p.git("worktree", "add", "-q", "-b", "seo/article-smart-tv", str(self.second))
        self.roots = brief_file.worktree_roots(self.p.git("worktree", "list", "--porcelain"))
        self.map = map_file.parse(fx.MAP_MD)
        self.row = next(r for r in self.map.valid_rows("Pages") if r.cells["page"] == "smart-tv")

    def tearDown(self):
        self._tmp.cleanup()

    def second_says(self, status):
        fx.write(self.second, "docs/seo/map.md", fx.MAP_MD.replace(f"| ru | {fx.URL} | planned |", f"| ru | {fx.URL} | {status} |"))

    def status(self):
        return brief_file.locate(self.p.path, self.roots).status_row(self.row).cells["status"]

    def test_the_brief_of_the_second_copy_decides_which_map_says_the_status(self):
        fx.write(self.second, "docs/seo/briefs/smart-tv.md", fx.brief_md(answered=True, claims=True))
        self.second_says("draft")
        self.assertEqual(self.status(), "draft")
        self.second_says("planned")
        self.assertEqual(self.status(), "planned")

    def test_a_draft_alone_decides_it_when_there_is_no_brief(self):
        fx.write(self.second, f"docs/seo/drafts/{fx.DRAFT_NAME}", fx.draft_md())
        self.second_says("draft")
        self.assertEqual(self.status(), "draft")

    def test_the_brief_of_the_current_copy_keeps_the_status_of_its_own_map(self):
        fx.write(self.p.path, "docs/seo/briefs/smart-tv.md", fx.brief_md())
        self.second_says("draft")
        self.assertEqual(self.status(), "planned")

    def test_a_page_with_no_work_and_a_copy_without_a_map_keep_the_status_given(self):
        self.second_says("draft")
        self.assertEqual(self.status(), "planned")
        (self.second / "docs/seo/map.md").unlink()
        fx.write(self.second, "docs/seo/briefs/smart-tv.md", fx.brief_md())
        self.assertEqual(self.status(), "planned")
        fx.write(self.second, "docs/seo/map.md", b"\xff\xfe not utf-8")
        self.assertEqual(self.status(), "planned")

    def test_a_page_the_map_of_the_copy_lacks_keeps_the_status_given(self):
        fx.write(self.second, "docs/seo/briefs/smart-tv.md", fx.brief_md())
        fx.write(self.second, "docs/seo/map.md", fx.MAP_MD.replace("| smart-tv | question | obzory | smart-tv | ru |", "| other | question | obzory | other | ru |"))
        self.assertEqual(self.status(), "planned")

    def test_the_started_page_follows_the_status_of_the_copy_that_holds_the_brief(self):
        fx.write(self.second, "docs/seo/briefs/smart-tv.md", fx.brief_md(answered=True, claims=True))
        self.second_says("planned")
        located = brief_file.locate(self.p.path, self.roots)
        self.assertEqual(brief_file.started_page(self.map, located), "smart-tv")
        self.second_says("draft")
        located = brief_file.locate(self.p.path, self.roots)
        self.assertIsNone(brief_file.started_page(self.map, located))


class DraftSlugTest(unittest.TestCase):
    def test_the_last_segment_of_the_path(self):
        self.assertEqual(brief_file.draft_slug("/kak-smotret/smart-tv-lg-samsung/"), "smart-tv-lg-samsung")
        self.assertEqual(brief_file.draft_slug("/kak-smotret/smart-tv-lg-samsung"), "smart-tv-lg-samsung")
        self.assertEqual(brief_file.draft_slug("https://usa.nx-p.com/kak-smotret/x/?a=1#b"), "x")

    def test_a_root_has_no_name(self):
        self.assertEqual(brief_file.draft_slug("/"), "")
        self.assertEqual(brief_file.draft_slug("https://usa.nx-p.com/"), "")


if __name__ == "__main__":
    unittest.main()
