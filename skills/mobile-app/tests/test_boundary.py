"""The boundary of /mobile-app and /landing runs both ways: each skill names the other and stops.

Run: pytest ~/.claude/skills/mobile-app/tests -q
"""
import re
import unittest

from common import CONTRACT, LANDING, SKILL_MD, frontmatter, read, sections

LANDING_SKILL = LANDING / "SKILL.md"
LANDING_CONTRACT = LANDING / "references" / "contract.md"


def description(path):
    return re.search(r"^description: (.*)$", frontmatter(read(path)), re.M).group(1)


class BoundaryTest(unittest.TestCase):
    def test_mobile_app_names_landing_in_description_routing_and_contract(self):
        self.assertIn("/landing", description(SKILL_MD))
        self.assertIn("/landing audit <page>", sections(read(SKILL_MD))["Routing"])
        self.assertIn("`/landing` — `/landing audit <page>`", sections(read(CONTRACT))["Boundary"])

    def test_landing_names_mobile_app_in_description_routing_and_contract(self):
        self.assertIn("/mobile-app", description(LANDING_SKILL))
        routing = sections(read(LANDING_SKILL))["Routing"]
        self.assertIn("**A request from the `/mobile-app` zone**", routing)
        self.assertIn("/mobile-app audit <screen|flow>", routing)
        self.assertIn("/mobile-app", sections(read(LANDING_CONTRACT))["Boundary"])

    def test_landing_checks_the_mobile_app_zone_before_the_mode_lookup(self):
        routing = sections(read(LANDING_SKILL))["Routing"]
        self.assertLess(routing.index("**A request from the `/mobile-app` zone**"), routing.index("**A mode from the table**"))

    def test_mobile_app_names_product_baseline_in_description_routing_and_contract(self):
        self.assertIn("/product-baseline", description(SKILL_MD))
        routing = sections(read(SKILL_MD))["Routing"]
        self.assertIn("**A request from the `/product-baseline` zone**", routing)
        self.assertLess(routing.index("**A request from the `/product-baseline` zone**"),
                        routing.index("**A mode from the table**"))
        boundary = sections(read(CONTRACT))["Boundary"]
        self.assertIn("`/product-baseline` — `/product-baseline kickoff`", boundary)
        self.assertIn("web-путь удаления, экспорт данных и срок ответа на запрос — `/product-baseline`", boundary)

    def test_both_contracts_put_a_web_page_on_a_phone_in_landing(self):
        self.assertIn("веб-страница на экране телефона", sections(read(CONTRACT))["Boundary"])
        landing = sections(read(LANDING_CONTRACT))["Boundary"]
        self.assertIn("нативного приложения", landing)
        self.assertIn("веб-страница на экране телефона остаётся здесь", landing)


if __name__ == "__main__":
    unittest.main()
