import unittest
from datetime import date
from unittest import mock

from pipeline import instagram as ig

TODAY = date(2026, 12, 19)


def pos(i, **kw):
    x = {"id": i, "title": f"PhD in topic {i}", "university": f"Uni {i}", "state": "Maine", "field": f"F{i}",
         "category": "main", "first_seen": "2026-12-18", "url": f"https://x/{i}", "degree": "PhD",
         "deadline": "2027-02-01", "summary": "Study forests."}
    x.update(kw)
    return x


class InstagramTests(unittest.TestCase):
    def test_candidates_skip_citizens_today_posted_old(self):
        ls = [pos("a"), pos("b", international="US citizens / permanent residents only"),
              pos("c", first_seen="2026-12-19"), pos("d"), pos("e", first_seen="2026-10-01")]
        got = [x["id"] for x in ig.candidates(ls, {"posted": ["d"]}, TODAY)]
        self.assertEqual(got, ["a"])

    def test_caption_has_badge_and_no_link(self):
        for kind in ("ag", "eng"):
            c = ig.caption(kind, pos("a"), TODAY)
            self.assertIn(ig.SITES[kind]["badge"], c)
            self.assertNotIn("http", c)
            self.assertIn("link in bio", c)
            self.assertLessEqual(len(c), 2200)

    def test_feed_takes_turns_ag_then_eng(self):
        rec = {}
        with mock.patch.object(ig, "load_listings", side_effect=lambda k: [pos(k + "1")]), \
                mock.patch.object(ig, "online", return_value=True), \
                mock.patch.object(ig, "publish", side_effect=["m1", "m2"]) as pub:
            self.assertTrue(ig.feed(rec, TODAY, "IG", "T", False))
            self.assertTrue(ig.feed(rec, TODAY, "IG", "T", False))
            self.assertFalse(ig.feed(rec, TODAY, "IG", "T", False))
        self.assertEqual(rec["days"]["2026-12-19"], {"ag": "m1", "eng": "m2"})
        self.assertIn("grad-assistantships-usa/p/ag1/share.png", pub.call_args_list[0][0][2]["image_url"])
        self.assertIn("engineering-assistantships-usa/p/eng1/share.png", pub.call_args_list[1][0][2]["image_url"])


if __name__ == "__main__":
    unittest.main()
