"""product_baseline_status.py on fixture repos (SC-002, FR-018, FR-019).

Run: pytest ~/.claude/skills/product-baseline/tests -q
"""
import unittest

from common import FIX_REFS, FIXTURES, TODAY, run

REPOS = FIXTURES / "repos"


def status(repo, today=TODAY, refs=FIX_REFS):
    out = run("product_baseline_status.py", "--root", REPOS / repo, "--refs", refs, "--today", today)
    assert out.returncode == 0, out.stderr
    return out.stdout.splitlines()


class StatusTest(unittest.TestCase):
    def test_no_profile_points_at_the_backend_repo_and_names_kickoff(self):
        self.assertEqual(status("empty"), [
            "Профиля нет в docs/product-baseline/. У продукта, разделённого на репо, профиль живёт в backend-репо.",
            "Дальше: /product-baseline kickoff",
        ])

    def test_valid_plan_counts_and_neighbours(self):
        self.assertEqual(status("planned"), [
            "Профиль: docs/product-baseline/profile.md от 2026-12-06 (unknown: 0)",
            "План: docs/product-baseline/plan.md — 5 пунктов",
            "  foundation: planned 1, done 1",
            "  launch: planned 2, n/a 1",
            "Отдано соседям: /mobile-app 1",
            "Дальше: /product-baseline audit — после его пакета; сейчас план ведётся вручную",
        ])

    def test_each_violation_open_question_and_retired_row_on_its_own_line(self):
        self.assertEqual(status("violations"), [
            "Профиль: docs/product-baseline/profile.md от 2026-12-06 (unknown: 1)",
            "План: docs/product-baseline/plan.md — 5 пунктов",
            "  foundation: planned 3",
            "  launch: planned 1, n/a 1",
            "Нарушения (3):",
            "  plan.md:11 — id feedback.9 нет в checklist",
            "  plan.md:18 — owner «frontend» не из backend, client, ops, author, /mobile-app …, /landing …",
            "  plan.md:19 — n/a без причины",
            "Открытые вопросы профиля (1):",
            "  profile.md:10 — micro",
            "Выведенные пункты в плане (1):",
            "  plan.md:12 — billing.2 выведен: Причина вывода: требование поглощено billing.1",
            "Дальше: исправь нарушения в plan.md / profile.md",
        ])

    def test_stale_facts_add_a_block_with_the_freshness_command(self):
        self.assertIn("Устаревшие факты базы знаний: 2 — python3 ~/.claude/skills/product-baseline/scripts/freshness.py",
                      status("planned", today="2027-07-01"))

    def test_real_references_load(self):
        out = run("product_baseline_status.py", "--root", REPOS / "empty", "--today", TODAY)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.splitlines()[-1], "Дальше: /product-baseline kickoff")


if __name__ == "__main__":
    unittest.main()
