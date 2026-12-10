"""Offline tests for the weekly email (no internet, no Buttondown)."""
import unittest
from datetime import date

from pipeline import newsletter as n

TODAY = date(2026, 12, 11)


def pos(i, first_seen="2026-12-08", deadline="2027-01-15", category="main"):
    return dict(id=f"id{i}", title=f"PhD position {i}", university="State University", state="Maine", degree="PhD",
                funding_status="Funded", deadline=deadline, first_seen=first_seen, category=category)


class WeeklyEmailTests(unittest.TestCase):
    def test_only_new_open_main_positions(self):
        items = [pos(1), pos(2, first_seen="2026-11-20"), pos(3, deadline="2026-12-01"), pos(4, category="other")]
        self.assertEqual([x["id"] for x in n.new_this_week(items, TODAY)], ["id1"])

    def test_email_text(self):
        site = n.SITES[0]
        base = site["url"]
        subject, body = n.build([(site, [pos(1)]), (n.SITES[1], [])], TODAY)
        self.assertEqual(subject, "1 new funded grad position this week")
        self.assertIn(f'href="{base}p/id1/"', body)
        self.assertIn("apply by Jan 15", body)
        self.assertNotIn("Engineering", body)   # empty sections are left out
        self.assertNotIn("Naresh", body)        # no name in the email text

    def test_long_sections_link_to_the_site(self):
        _, body = n.build([(n.SITES[0], [pos(i) for i in range(20)])], TODAY)
        self.assertEqual(body.count("<li"), n.MAX_PER_SECTION)
        self.assertIn("See all 20", body)


if __name__ == "__main__":
    unittest.main()
