"""Hashtags and the follow line."""
import json
import re
import unittest
from datetime import date
from pathlib import Path

from pipeline import facebook, fbeng, fbreel, fbspotlight, instagram, pages, tags

L = json.loads((Path(__file__).resolve().parent.parent / "data" / "listings.json").read_text(encoding="utf-8"))
L = L if isinstance(L, list) else L.get("listings") or L.get("positions")
DAY = date(2027, 1, 2)


def count(text):
    return len(re.findall(r"#[A-Za-z]\w+", text))


class Tags(unittest.TestCase):
    def test_facebook_posts(self):
        for x in L:
            t = fbspotlight.compose(x, today=DAY)
            self.assertLessEqual(count(t.splitlines()[-1]), 3)
            self.assertEqual(t.count(tags.FOLLOW_TEXT), 1)
        for t in (facebook.compose(L[:12], 300, today=DAY), fbeng.compose(L[:5], 300, DAY),
                  fbreel.caption("new", L[:5], 5, 300, DAY), fbreel.caption("new", L[:5], 5, 300, DAY, "eng")):
            self.assertLessEqual(count(t.splitlines()[-1]), 3)
            self.assertEqual(t.count(tags.FOLLOW_TEXT), 1)

    def test_instagram_limit(self):
        for x in L:
            for kind in ("ag", "eng"):
                last = instagram.caption(kind, x, DAY).splitlines()[-1]
                self.assertEqual(count(last), 5, last)
        for site in ("ag", "eng"):
            self.assertEqual(count(tags.instagram_reel(site)), 5)

    def test_funded_only_when_true(self):
        x = {"degree": "PhD", "funding_status": "Not stated", "state": "Ohio"}
        self.assertNotIn("#FundedPhD", tags.one(x))
        self.assertIn("#FundedPhD", tags.one({**x, "funding_status": "Funded"}))

    def test_follow_label_only_on_the_facebook_picture(self):
        self.assertNotEqual(pages.share_picture(L[0]), pages.share_picture(L[0], follow=True))
        self.assertEqual(fbspotlight.picture(L[0]), pages.share_picture(L[0], follow=True))


if __name__ == "__main__":
    unittest.main()
