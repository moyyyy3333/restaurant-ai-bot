"""restyle() must change the chrome only, and be safe to run twice."""
import re
import unittest

from generator import generate_site
from polish import restyle


def _menu(page):
    return re.search(r'<section id="menu".*?</section>', page, flags=re.S).group(0)


class RestyleTest(unittest.TestCase):
    def setUp(self):
        page, _ = generate_site("Tommy's Kitchen", "", "(713) 555-0100", "restaurant",
                                4.5, "houston", use_ai=False,
                                menu_items=[("Gumbo", "dark roux", "$6.00")],
                                menu_source={"url": "https://example.com/menu"})
        # Rewind to what older saved pages look like.
        page = re.sub(r'<style id="polish">.*?</style>', "", page, flags=re.S)
        page = re.sub(r'<section class="callband">.*?</section>\s*', "", page, flags=re.S)
        page = re.sub(r'<div class="emblem".*?</div>(?=<dl|</aside>)',
                      '<div class="mono" aria-hidden="true">TS</div>', page, flags=re.S)
        page = page.replace("$99", "$299").replace("<p>Serving Houston and nearby</p>",
                                                   "<p>Your address here</p>")
        self.old = page

    def test_chrome_updated_content_kept(self):
        new = restyle(self.old)
        self.assertNotIn("$299", new)
        self.assertNotIn("Your address here", new)
        self.assertIn('class="emblem"', new)
        self.assertIn('<div class="mono">TK</div>', new)
        self.assertEqual(new.count('id="polish"'), 1)
        self.assertEqual(new.count('class="callband"'), 1)
        self.assertEqual(_menu(new), _menu(self.old))
        self.assertIn("Gumbo", new)

    def test_sample_photos_added_once_and_labelled(self):
        new = restyle(restyle(self.old))
        self.assertEqual(new.count('class="hero-photo"'), 1)
        self.assertEqual(new.count('<section class="gallery"'), 1)
        self.assertIn("Sample photos", new)
        hero = re.search(r'<div class="hero-photo".*?</div>', new, flags=re.S).group(0)
        self.assertIn('fetchpriority="high"', hero)
        self.assertNotIn("lazy", hero)
        self.assertEqual(new.count('loading="lazy"'), 3)

    def test_no_photo_set_means_no_photos(self):
        page, _ = generate_site("Smile Dental", "", "", "dentist", None, "miami", use_ai=False)
        self.assertNotIn("hero-photo\"", page)
        self.assertNotIn('<section class="gallery"', page)

    def test_idempotent(self):
        once = restyle(self.old)
        self.assertEqual(restyle(once), once)

    def test_non_demo_untouched(self):
        self.assertEqual(restyle("<html>nope</html>"), "<html>nope</html>")


if __name__ == "__main__":
    unittest.main()
