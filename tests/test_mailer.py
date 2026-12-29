"""The email helper on position pages."""
import unittest
from datetime import date

from pipeline import config, mailer, pages


def pos(**kw):
    x = dict(id="abc123def456", title="PhD in Soils & Carbon", university="Iowa State University", department="", advisor="Dr. Lee",
             city="Ames", state="Iowa", country="United States", degree="PhD", field=config.FIELDS[0], topics=[], funding_status="Funded",
             funding="", stipend="", tuition="Not stated", deadline="2027-02-01", deadline_note="", start_term="", international="Not stated",
             how_to_apply="", summary="", url="https://x.edu/p", sources=["Board"], first_seen="2026-12-20", last_checked="2026-12-29", category="main")
    x.update(kw)
    return x


class MailerTests(unittest.TestCase):
    def test_greetings(self):
        for given, want in (("Dr. Diane Orihel", "Dear Dr. Diane Orihel,"), ("Kung-Hui (Bella) Chu", "Dear Dr. Kung-Hui (Bella) Chu,"),
                            ("Dr. Bynum Boley and Dr. Gino D\u2019Angelo", "Dear Dr. Bynum Boley and Dr. Gino D\u2019Angelo,"),
                            ("Alexandra Andersen", "Dear Dr. Alexandra Andersen,"), ("", "Dear Professor,"), ("See posting", "Dear Professor,"),
                            ("A One, B Two, C Three, D Four", "Dear Professors,")):
            self.assertEqual(mailer.greeting(given), want)

    def test_asks_only_what_is_missing(self):
        full = mailer.letter(pos(international="Open to international applicants", stipend="$30,000"), 30)
        self.assertNotIn("May I ask", full)
        self.assertIn("open to international applicants?", mailer.letter(pos(), 30))
        self.assertIn("still open", mailer.letter(pos(deadline=""), None))
        self.assertIn("late application", mailer.letter(pos(), -3))
        self.assertNotIn("international", mailer.letter(pos(international="US citizens / permanent residents only"), 30))

    def test_address_only_when_there_is_exactly_one(self):
        self.assertIn('data-to="lee@x.edu"', mailer.helper(pos(how_to_apply="Email lee@x.edu."), 30))
        self.assertIn('data-to=""', mailer.helper(pos(how_to_apply="Email a@x.edu or b@x.edu"), 30))

    def test_page_has_helper_sop_link_and_report(self):
        t = pages.page_html(pos(title='PhD <b>"x"</b>'), [], date(2026, 12, 29))
        for s in ('class="mailer"', "sop-help.html", "mailto:nk@nareshkhanal.com.np"):
            self.assertIn(s, t)
        self.assertNotIn("<b>\"x\"</b>", t)
        self.assertNotIn('class="mailer"', pages.page_html(pos(), [], date(2026, 12, 29), closed_on="2026-12-28"))


if __name__ == "__main__":
    unittest.main()
