"""US-citizen-only positions are kept out of spotlights, stories and reels."""
import unittest
from datetime import date

from pipeline import fbreel, fbspotlight, fbstory

TODAY = date(2026, 12, 10)


def pos(i, intl, deadline="2026-12-28"):
    return dict(id=f"id{i}", url=f"https://x.edu/{i}", title=f"PhD {i}", university=f"Uni {i}", field=f"Field {i}",
                state="Maine", degree="PhD", funding_status="Funded", deadline=deadline, first_seen="2026-12-08",
                category="main", international=intl)


class CitizensOnlyTests(unittest.TestCase):
    def setUp(self):
        # the citizens-only ones close soonest, which used to put them first
        self.L = [pos(i, "US citizens / permanent residents only", "2026-12-20") for i in range(3)] + \
                 [pos(i, "Not stated") for i in range(3, 9)]

    def test_spotlight_skips_them(self):
        self.assertFalse(fbspotlight._usable(self.L[0], TODAY, set()))
        self.assertTrue(fbspotlight._usable(self.L[5], TODAY, set()))

    def test_story_skips_them(self):
        _, picks, _ = fbstory.choose([], self.L, TODAY)
        self.assertTrue(picks)
        self.assertFalse(any(fbspotlight.citizens_only(x) for x in picks))

    def test_reel_skips_them(self):
        picks = fbreel.choose(self.L, {}, TODAY)[1]
        self.assertTrue(picks)
        self.assertFalse(any(fbspotlight.citizens_only(x) for x in picks))


if __name__ == "__main__":
    unittest.main()
