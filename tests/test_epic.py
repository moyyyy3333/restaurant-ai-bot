"""The full-site preview must add polish without touching a business's own facts."""
import unittest

import epic
from generator import generate_site
from polish import restyle


def built(name, category="restaurant", **kw):
    page, _ = generate_site(name, "1311 Chestnut Ave, Austin, TX 78702", "(512) 555-0100", category,
                            4.4, "austin", 1, 1, use_ai=False, **kw)
    return page


class EpicTest(unittest.TestCase):
    def test_self_check(self):
        epic.demo()

    def test_real_generated_page_upgrades_once(self):
        page = epic.epic(built("Roland's Soul Food"))
        self.assertEqual(epic.epic(page), page)
        self.assertIn("Smothered pork chops", page)          # cuisine from the name, not the generic menu
        self.assertNotIn("Seasonal plates", page)
        self.assertIn("Sample menu and prices", page)
        self.assertIn('id="reviews"', page)
        self.assertIn("maps/dir/?api=1", page)
        self.assertEqual(page.count('fetchpriority="high"'), 1)
        self.assertNotIn("<blockquote></blockquote>", page)

    def test_real_menu_is_left_alone(self):
        items = [("Pupusa Revuelta", "pork, beans, cheese", 3.5), ("Tamal de Elote", "sweet corn", 3.0)]
        page = epic.epic(built("La Pupusa Loca", menu_items=items, menu_source={"source": "menu_page"}))
        self.assertIn("Pupusa Revuelta", page)
        self.assertIn("$3.50", page)
        self.assertNotIn('class="emenu"', page)

    def test_restyle_keeps_an_upgraded_page(self):
        page = epic.epic(built("Sam's BBQ"))
        self.assertEqual(restyle(page), page)

    def test_unknown_cuisine_is_not_dressed_up(self):
        page = built("East End Barber Co.", "barber")
        self.assertEqual(epic.epic(page), page)


if __name__ == "__main__":
    unittest.main()
