"""Offline tests for the position pages and the plain-language wording."""
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path

from PIL import Image

from pipeline import pages, present

TODAY = date(2026, 11, 28)


def listing(**kw):
    x = dict(id="abc123def456", title="PhD Assistantship in Soil Carbon", university="Iowa State University",
             department="Agronomy", advisor="Dr. Lee", city="Ames", state="Iowa", country="United States",
             degree="PhD", field="Soil Science", topics=["soil carbon", "cover crops"], funding_status="Funded",
             funding="", stipend="", tuition="Not stated", deadline="2027-02-01", deadline_note="", start_term="Fall 2027",
             international="Not stated", how_to_apply="Email a CV.", summary="Soil carbon project.",
             url="https://iastate.edu/phd-soil", sources=["Board"], first_seen="2026-11-20", last_checked="2026-11-28",
             category="main")
    x.update(kw)
    return x


class WordingTests(unittest.TestCase):
    def test_amount_is_shown_when_listed(self):
        head, _ = present.funding_message(listing(stipend="$28,000 per year", tuition="Covered"))
        self.assertEqual(head, "Stipend: $28,000 per year · Tuition covered")

    def test_funded_without_amount_says_ask(self):
        head, more = present.funding_message(listing())
        self.assertEqual(head, "Funded")
        self.assertIn("doesn't give the amount", more)

    def test_no_funding_mentioned(self):
        head, more = present.funding_message(listing(funding_status="Not stated"))
        self.assertEqual(head, "Funding not mentioned")
        self.assertIn("Email the advisor", more)

    def test_eligibility(self):
        self.assertEqual(present.eligibility_message(listing())[0], "Not stated")
        self.assertIn("Ask the advisor", present.eligibility_message(listing())[1])
        self.assertEqual(present.eligibility_message(listing(international="Open to international applicants"))[0],
                         "International students can apply")
        self.assertEqual(present.eligibility_message(listing(international="US citizens / permanent residents only",
                                                             country="Canada"))[0],
                         "Canadian citizens and permanent residents only")

    def test_every_field_has_a_style(self):
        from pipeline import config
        for f in config.FIELDS:
            self.assertIn(present.field_style(f)["icon"], present.ICONS)


class PageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cwd = os.getcwd()
        os.chdir(self.tmp.name)
        Path("data").mkdir()

    def tearDown(self):
        os.chdir(self.cwd)
        self.tmp.cleanup()

    def test_page_has_share_preview_and_escapes_text(self):
        x = listing(title='PhD in <script>alert(1)</script> & "soils"')
        pages.build([x], TODAY)
        html = Path(f"p/{x['id']}/index.html").read_text()
        self.assertIn('property="og:image"', html)
        self.assertIn(f"p/{x['id']}/share.png", html)
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("linkedin.com/sharing", html)
        self.assertIn("wa.me", html)
        with Image.open(f"p/{x['id']}/share.png") as im:
            self.assertEqual(im.size, (1200, 630))

    def test_rebuild_changes_nothing(self):
        x = listing()
        pages.build([x], TODAY)
        stats = pages.build([x], TODAY)
        self.assertEqual((stats["written"], stats["pictures"]), (0, 0))

    def test_removed_position_keeps_a_closed_page_then_goes(self):
        x, y = listing(), listing(id="fff000111222", title="MS in Forest Soils")
        pages.build([x, y], TODAY)
        stats = pages.build([y], date(2026, 12, 1), previous={x["id"]: x, y["id"]: y})
        self.assertEqual(stats["closed"], 1)
        html = Path(f"p/{x['id']}/index.html").read_text()
        self.assertIn("No longer listed", html)
        self.assertIn('content="noindex"', html)
        self.assertNotIn(f"p/{x['id']}/", Path("sitemap.xml").read_text())
        pages.build([y], date(2027, 7, 1))   # long after: the page is removed
        self.assertFalse(Path(f"p/{x['id']}").exists())

    def test_unknown_old_folder_is_removed(self):
        Path("p/zzz999zzz999").mkdir(parents=True)
        pages.build([listing()], TODAY)
        self.assertFalse(Path("p/zzz999zzz999").exists())


if __name__ == "__main__":
    unittest.main()
