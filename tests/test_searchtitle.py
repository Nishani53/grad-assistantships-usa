"""The title Google shows: degree, university, professor, topic."""
import json
import unittest
from datetime import date
from pathlib import Path

from pipeline import pages
from pipeline.searchtitle import people, search_title

ROOT = Path(__file__).resolve().parent.parent
LISTINGS = json.loads((ROOT / "data" / "listings.json").read_text(encoding="utf-8"))["listings"]


class SearchTitle(unittest.TestCase):
    def test_order(self):
        x = dict(title="Fully funded PhD position in Soil Carbon", university="Iowa State University",
                 advisor="Dr. Jane Smith", degree="PhD", field="Soil Science")
        site = "Grad Assistantships USA"
        self.assertEqual(search_title(x, site), "PhD at Iowa State University with Jane Smith: Soil Carbon")
        self.assertEqual(search_title({**x, "advisor": ""}, "Site"), "PhD at Iowa State University: Soil Carbon | Site")
        self.assertEqual(search_title({**x, "title": "PhD student"}, site),
                         "PhD at Iowa State University with Jane Smith: Soil Science")
        self.assertNotIn("See posting", search_title({**x, "university": "See posting"}, "Site"))

    def test_people(self):
        self.assertEqual(people("Dr. A B and Prof. C D"), "A B and C D")
        self.assertEqual(people("Dr. Yao"), "Dr. Yao")
        self.assertEqual(people("Chris Wood, Trish Schulte, and Ben Matthews"), "Chris Wood")
        self.assertEqual(people("Kung-Hui (Bella) Chu"), "Kung-Hui (Bella) Chu")
        for bad in ("", "Kerner", "The Yang Laboratory", "a@b.edu", "Shang Group"):
            self.assertEqual(people(bad), "")

    def test_every_position(self):
        for x in LISTINGS:
            t = search_title(x, "Site")
            self.assertTrue(t and not t.endswith((":", "with", "at")), t)

    def test_page_keeps_its_own_name(self):
        x = LISTINGS[0]
        page = pages.page_html(x, LISTINGS, date(2027, 1, 2))
        self.assertIn(pages.esc(search_title(x, getattr(pages.config, "SITE_NAME", "Grad Assistantships USA"))), page.split("</title>")[0])
        self.assertIn('property="og:title" content="' + pages.esc(x["title"]), page)


if __name__ == "__main__":
    unittest.main()
