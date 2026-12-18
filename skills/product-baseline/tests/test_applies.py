"""The `applies` grammar and its three-valued evaluation (FR-006, FR-011).

Run: pytest ~/.claude/skills/product-baseline/tests -q
"""
import itertools
import sys
import unittest

from common import FLAGS, SCRIPTS, holds

sys.path.insert(0, str(SCRIPTS))
import baseline_md as md  # noqa: E402


class GrammarTest(unittest.TestCase):
    def test_valid_forms_parse(self):
        for text in ("all", "eu", "eu+consumers", "eu+consumers, uk+consumers", "paid+!micro", "own-billing"):
            self.assertIsNotNone(md.parse_applies(text), text)

    def test_invalid_forms_are_rejected(self):
        for text in ("", "EU", "eu|uk", "eu,uk", "eu++uk", "!!eu", "eu+", "all+eu", "eu-", "eu consumers"):
            self.assertIsNone(md.parse_applies(text), text)

    def test_all_is_an_empty_disjunction(self):
        self.assertEqual(md.parse_applies("all"), [])


class EvaluationTest(unittest.TestCase):
    CASES = ("eu", "!eu", "eu+consumers", "eu+!micro", "eu, uk", "eu+consumers, uk+consumers", "!eu, uk+!micro")

    def test_matches_an_independent_evaluator_on_every_answer_combination(self):
        values = (True, False, None)
        for text in self.CASES:
            parsed = md.parse_applies(text)
            names = md.applies_flags(parsed)
            for combo in itertools.product(values, repeat=len(names)):
                answers = dict(zip(names, combo))
                self.assertEqual(md.evaluate(parsed, answers), holds(text, answers), (text, answers))

    def test_negation_of_unknown_is_unknown(self):
        self.assertIsNone(md.evaluate(md.parse_applies("!micro"), {"micro": None}))

    def test_false_term_beats_unknown_in_a_conjunction(self):
        self.assertIs(md.evaluate(md.parse_applies("eu+micro"), {"eu": False, "micro": None}), False)

    def test_true_branch_beats_unknown_in_a_disjunction(self):
        self.assertIs(md.evaluate(md.parse_applies("eu, uk"), {"eu": None, "uk": True}), True)

    def test_missing_flag_counts_as_unknown(self):
        self.assertIsNone(md.evaluate(md.parse_applies("eu"), {}))

    def test_flag_list_of_the_skill_is_kebab_case(self):
        for flag in FLAGS:
            self.assertRegex(flag, md.FLAG.pattern)


if __name__ == "__main__":
    unittest.main()
