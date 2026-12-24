"""Offline tests: engineering stories and reels (blue look, taking turns)."""
import json
import unittest
from datetime import date, timedelta
from unittest import mock

from pipeline import fbreel, fbstory, instagram as ig, present

TODAY = date(2026, 12, 28)


def pos(i, field="Mechanical Engineering"):
    return dict(id=f"e{i}", url=f"https://u{i}.edu", title=f"PhD {i}", university=f"University {i}", state="Iowa",
                country="United States", degree="PhD", field=field, funding_status="Funded", deadline="2027-01-20",
                category="main", first_seen="2026-12-20", international="Not stated")


class EngineeringLook(unittest.TestCase):
    def test_theme_is_put_back(self):
        before = (fbstory.FOREST, fbreel.FOREST, fbreel.SITE_TEXT, json.dumps(present.FIELD_STYLE, sort_keys=True))
        with self.assertRaises(ValueError):
            with fbstory.themed("eng", fbreel):
                self.assertIn("engineering", fbreel.SITE_TEXT)
                self.assertNotEqual(fbreel.FOREST, before[1])
                raise ValueError
        self.assertEqual(before, (fbstory.FOREST, fbreel.FOREST, fbreel.SITE_TEXT, json.dumps(present.FIELD_STYLE, sort_keys=True)))

    def test_instagram_stories_take_turns_without_repeats(self):
        rec, sites, seen = {}, [], []
        with mock.patch.object(ig, "load_listings", return_value=[pos(i) for i in range(20)]), \
                mock.patch.object(ig, "publish", return_value="m"), mock.patch.object(ig, "hosted_png", return_value="u"), \
                mock.patch.object(fbstory, "make_story", return_value=b"png"):
            for d in range(4):
                self.assertTrue(ig.story(rec, TODAY + timedelta(days=d), "ig", "t", "p", False))
                sites.append(rec["stories"][0]["site"])
                seen += rec["stories"][0]["positions"]
        self.assertEqual(sites, ["eng", "ag", "eng", "ag"])
        self.assertEqual(len(seen), len(set(seen)))

    def test_reel_caption_points_to_engineering_site(self):
        t = fbreel.caption("soon", [pos(1)], 5, 200, TODAY, "eng")
        self.assertIn("engineering-assistantships-usa", t)
        self.assertIn("#MechanicalEngineering", t)
        self.assertNotIn("/grad-assistantships-usa", t)


if __name__ == "__main__":
    unittest.main()
