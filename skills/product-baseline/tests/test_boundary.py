"""The boundary of /product-baseline with /mobile-app and /landing runs both ways (FR-021…FR-023); no code imports.

Run: pytest ~/.claude/skills/product-baseline/tests -q
"""
import re
import unittest

from common import CONTRACT, LANDING, MOBILE, SCRIPTS, SKILL_MD, frontmatter, read, sections


def description(path):
    return re.search(r"^description: (.*)$", frontmatter(read(path)), re.M).group(1)


class OwnSideTest(unittest.TestCase):
    def setUp(self):
        self.boundary = sections(read(CONTRACT))["Boundary"]

    def test_contract_names_both_neighbours_with_their_commands(self):
        self.assertIn("`/mobile-app` — `/mobile-app audit <screen\\|flow>`", self.boundary)
        self.assertIn("`/landing` — `/landing audit <page>`", self.boundary)

    def test_support_address_is_split_between_the_product_and_the_store_listing(self):
        self.assertIn("адрес поддержки и форма обращения внутри продукта", self.boundary)
        self.assertIn("адрес поддержки в карточке магазина", self.boundary)

    def test_both_zones_and_deletion_split_are_stated(self):
        self.assertIn("«обе зоны»", self.boundary)
        self.assertIn("web-путь удаления", self.boundary)

    def test_routing_checks_neighbour_zones_before_the_mode_lookup(self):
        routing = sections(read(SKILL_MD))["Routing"]
        for zone in ("**A request from the `/mobile-app` zone**", "**A request from the `/landing` zone**"):
            self.assertLess(routing.index(zone), routing.index("**A mode from the table**"))
        self.assertIn("/mobile-app", description(SKILL_MD))
        self.assertIn("/landing", description(SKILL_MD))

    def test_scripts_import_no_neighbour_code(self):
        for path in SCRIPTS.glob("*.py"):
            text = read(path)
            for name in ("mobile_app_status", "landing_status", "seo_status", "skills/mobile-app", "skills/landing"):
                self.assertNotIn(name, text, path.name)


class NeighbourSideTest(unittest.TestCase):
    def test_mobile_app_names_product_baseline(self):
        self.assertIn("/product-baseline", description(MOBILE / "SKILL.md"))
        self.assertIn("/product-baseline", sections(read(MOBILE / "references" / "contract.md"))["Boundary"])

    def test_landing_names_product_baseline(self):
        self.assertIn("/product-baseline", description(LANDING / "SKILL.md"))
        self.assertIn("/product-baseline", sections(read(LANDING / "references" / "contract.md"))["Boundary"])


if __name__ == "__main__":
    unittest.main()
