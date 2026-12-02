"""Offline tests for the daily Facebook story (no network)."""
import io
import unittest
from datetime import date
from unittest import mock

from PIL import Image

from pipeline import fbstory as fs

TODAY = date(2026, 12, 2)


def pos(i, **kw):
    x = dict(id=f"id{i:010d}", url=f"https://u{i}.edu/p", title=f"PhD position {i} on forest soils and carbon",
             university=f"University {i}", state="Iowa", country="United States", degree="PhD", field="Soil Science",
             funding_status="Funded", stipend="", tuition="Not stated", international="Not stated",
             deadline="2027-02-01", summary="A project.", category="main", first_seen="2026-11-01")
    x.update(kw)
    return x


class ChooseTests(unittest.TestCase):
    def test_busy_day_shows_new_positions(self):
        new = [pos(i, first_seen="2026-12-02", field=f"F{i}") for i in range(5)]
        kind, picks, on_map = fs.choose(new, new + [pos(9)], TODAY)
        self.assertEqual(kind, "new")
        self.assertEqual(len(picks), 3)
        self.assertEqual(on_map, new)

    def test_quiet_day_shows_deadlines_coming_up(self):
        older = [pos(1, deadline="2026-12-20"), pos(2, deadline="2026-12-04"), pos(3, deadline="2027-05-01"),
                 pos(4, deadline="2026-12-28", university="U4", state="Ohio")]
        kind, picks, _ = fs.choose([], older, TODAY)
        self.assertEqual(kind, "soon")
        ids = [x["id"] for x in picks]
        self.assertEqual(ids[0], older[0]["id"])           # closest deadline at least a week away
        self.assertNotIn(older[1]["id"], ids)              # closes in 2 days: too late to recommend


class PictureTests(unittest.TestCase):
    def test_both_kinds_draw_a_tall_picture(self):
        listings = [pos(i, state=s, stipend="$30,000 per year", international="Open to international applicants")
                    for i, s in enumerate(["Iowa", "Texas", "Ontario", "Alaska", ""])]
        for kind in ("new", "soon"):
            png = fs.make_story(kind, listings[:3], listings, TODAY, 5, 120)
            im = Image.open(io.BytesIO(png))
            self.assertEqual(im.size, (1080, 1920))

    def test_stipend_shortening(self):
        self.assertEqual(fs._stipend_short({"stipend": "$29,579 per year"}), "$29,579/yr")
        self.assertEqual(fs._stipend_short({"stipend": "$25.17 per hour"}), "$25.17/hr")
        self.assertEqual(fs._stipend_short({"stipend": "", "funding_status": "Funded"}), "Funded")


class RunTests(unittest.TestCase):
    def _resp(self, body):
        r = mock.Mock(status_code=200)
        r.json.return_value = body
        return r

    def test_posts_once_a_day_and_records_it(self):
        new = [pos(i, first_seen="2026-12-02", field=f"F{i}") for i in range(4)]
        record = {"posted": [], "history": []}
        calls = []
        def fake_post(url, data=None, files=None, timeout=None):
            calls.append(url)
            return self._resp({"id": "photo1"} if url.endswith("/photos") else {"success": True, "post_id": "story1"})
        with mock.patch.object(fs.requests, "post", side_effect=fake_post):
            self.assertTrue(fs.run(new, new, record, TODAY, "https://g", "page", "tok"))
            self.assertFalse(fs.run(new, new, record, TODAY, "https://g", "page", "tok"))   # second time: skipped
        self.assertEqual([c.rsplit("/", 1)[1] for c in calls], ["photos", "photo_stories"])
        self.assertEqual(record["stories"][0]["post_id"], "story1")


if __name__ == "__main__":
    unittest.main()
