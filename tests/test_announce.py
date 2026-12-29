"""Offline tests for one-off announcements (no network)."""
import json
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from pipeline import announce

T = datetime(2027, 1, 2, 16, tzinfo=timezone.utc)


class AnnounceTests(unittest.TestCase):
    def setUp(self):
        self.posts = json.loads((announce.FOLDER / "posts.json").read_text(encoding="utf-8"))[:1]
        self.posts[0]["when"] = T.isoformat()

    def go(self, rec, now, fb=None):
        with mock.patch.object(announce, "facebook", side_effect=fb or (lambda *a: "f1")) as f, \
                mock.patch.object(announce.ig, "hosted_png", return_value="https://x/y.png"), \
                mock.patch.object(announce.ig, "publish", return_value="i1") as i:
            err = announce.run(self.posts, rec, now, "p", "t", "ig")
        return f, i, err

    def test_facebook_ahead_instagram_on_time_and_once_each(self):
        rec = {}
        f, i, _ = self.go(rec, T - timedelta(days=4))
        self.assertEqual((f.call_count, i.call_count), (1, 0))
        self.assertEqual(f.call_args[0][4], T)
        f, i, _ = self.go(rec, T + timedelta(hours=4))
        self.assertEqual((f.call_count, i.call_count), (0, 1))
        f, i, _ = self.go(rec, T + timedelta(hours=8))
        self.assertEqual((f.call_count, i.call_count), (0, 0))

    def test_too_early_or_too_late_does_nothing(self):
        for now in (T - timedelta(days=9), T + timedelta(days=3)):
            f, i, _ = self.go({}, now)
            self.assertEqual((f.call_count, i.call_count), (0, 0))

    def test_one_platform_failing_does_not_stop_the_other(self):
        rec = {}
        f, i, err = self.go(rec, T + timedelta(hours=1), fb=RuntimeError("no"))
        self.assertEqual((err, i.call_count), (1, 1))
        self.assertNotIn("facebook", rec[self.posts[0]["id"]])

    def test_texts_fit_the_limits(self):
        for p in json.loads((announce.FOLDER / "posts.json").read_text(encoding="utf-8")):
            self.assertLessEqual(len(p["instagram"]["text"]), 2200)
            self.assertLessEqual(p["instagram"]["text"].count("#"), 30)
            self.assertTrue((announce.FOLDER / p["facebook"]["image"]).exists())


if __name__ == "__main__":
    unittest.main()
