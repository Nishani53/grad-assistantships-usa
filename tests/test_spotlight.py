"""Offline tests for the single-position Facebook posts (no network)."""
import unittest
from datetime import date, datetime, timezone
from unittest import mock

from pipeline import fbspotlight as fs

TODAY = date(2026, 11, 30)


def pos(i, **kw):
    x = dict(id=f"id{i:010d}", url=f"https://u{i}.edu/p", title=f"PhD position {i}", university=f"University {i}",
             state="Iowa", country="United States", degree="PhD", field=f"Field {i}", funding_status="Funded",
             stipend="", tuition="Not stated", international="Not stated", deadline="2027-02-01",
             summary="A project.", category="main", first_seen="2026-11-30")
    x.update(kw)
    return x


class PickTests(unittest.TestCase):
    def test_quiet_day_uses_older_open_positions(self):
        older = [pos(5, first_seen="2026-10-01", deadline="2027-03-01"),
                 pos(6, first_seen="2026-10-01", deadline="2026-12-20"),        # closes soon: preferred
                 pos(7, first_seen="2026-09-01", deadline=""),                  # old with no deadline: skipped
                 pos(8, first_seen="2026-10-01", deadline="2026-12-02")]        # closes within a week: skipped
        ids = [x["id"] for x in fs.pick([], TODAY, n=3, older=older)]
        self.assertEqual(ids, [older[1]["id"], older[0]["id"]])

    def test_new_first_then_top_up_with_older(self):
        new = [pos(1)]
        older = [pos(5, stipend="$40,000", international="Open to international applicants"), pos(1)]
        ids = [x["id"] for x in fs.pick(new, TODAY, n=2, older=older)]
        self.assertEqual(ids, [new[0]["id"], older[0]["id"]])

    def test_same_lab_not_repeated_soon(self):
        new = [pos(1, university="UBC", field="Water"), pos(2)]
        got = fs.pick(new, TODAY, n=2, recent={("ubc", "Water")})
        self.assertEqual([x["id"] for x in got], [new[1]["id"]])

    def test_still_open_wording(self):
        self.assertIn("Still open", fs.compose(pos(1), still_open=True, today=TODAY))
        self.assertNotIn("Still open", fs.compose(pos(1), today=TODAY))

    def test_prefers_stipend_and_international(self):
        new = [pos(1), pos(2, stipend="$30,000 per year", international="Open to international applicants"), pos(3)]
        self.assertEqual(fs.pick(new, TODAY, n=1)[0]["id"], new[1]["id"])

    def test_different_fields_and_universities(self):
        new = [pos(1, stipend="$1", field="Soil Science"), pos(2, stipend="$1", field="Soil Science"),
               pos(3, stipend="$1", university="University 1"), pos(4)]
        ids = [x["id"] for x in fs.pick(new, TODAY, n=3)]
        self.assertEqual(ids, [new[0]["id"], new[3]["id"]])

    def test_skips_deadlines_within_a_week_and_already_posted(self):
        new = [pos(1, deadline="2026-12-03"), pos(2), pos(3), pos(4)]
        got = fs.pick(new, TODAY, n=3, already={new[1]["url"]})
        self.assertNotIn(new[0]["id"], [x["id"] for x in got])
        self.assertNotIn(new[1]["id"], [x["id"] for x in got])


class TextAndTimeTests(unittest.TestCase):
    def test_text_has_link_and_skips_unknowns(self):
        t = fs.compose(pos(1, stipend="$28,000 per year", tuition="Covered"), today=TODAY)
        self.assertIn("p/id0000000001/", t)
        self.assertIn("$28,000 per year", t)
        self.assertNotIn("Not stated", t)
        self.assertIn("2027", t)          # deadline in a later year than "today": the year is shown
        same_year = fs.compose(pos(1, deadline="2026-12-20"), today=TODAY)
        self.assertNotIn("2026", same_year.split("Apply by")[1].splitlines()[0])

    def test_schedule_uses_next_slots(self):
        now = datetime(2026, 11, 30, 23, 30, tzinfo=timezone.utc)
        got = fs.schedule_times(now, 2)
        self.assertEqual([t.strftime("%d %H:%M") for t in got], ["01 01:00", "01 14:15"])
        now = datetime(2026, 11, 30, 0, 50, tzinfo=timezone.utc)   # too close to 01:00
        self.assertEqual(fs.schedule_times(now, 1)[0].strftime("%d %H:%M"), "30 14:15")

    def test_two_per_day_never_uses_third_slot_and_never_doubles_up(self):
        now = datetime(2026, 12, 1, 5, 0, tzinfo=timezone.utc)      # a morning run
        got = fs.schedule_times(now, 2)
        self.assertEqual([t.strftime("%d %H:%M") for t in got], ["01 14:15", "02 01:00"])
        # that evening's run must not reuse 02 01:00
        later = datetime(2026, 12, 1, 23, 30, tzinfo=timezone.utc)
        got2 = fs.schedule_times(later, 2, {t.isoformat() for t in got})
        self.assertEqual([t.strftime("%d %H:%M") for t in got2], ["02 14:15", "03 01:00"])
        self.assertEqual(len({*got, *got2}), 4)


class SendTests(unittest.TestCase):
    def _resp(self, code, body):
        r = mock.Mock(status_code=code)
        r.json.return_value = body
        r.text = str(body)
        return r

    def test_scheduled_then_fallback_to_now(self):
        calls = []
        def fake_post(url, data=None, files=None, timeout=None):
            calls.append(dict(data))
            if "scheduled_publish_time" in data:
                return self._resp(400, {"error": {"message": "nope"}})
            return self._resp(200, {"id": "123"})
        with mock.patch.object(fs.requests, "post", side_effect=fake_post):
            pid = fs.send("https://graph", "page", "tok", "hi", b"png", datetime(2026, 12, 1, 1, 0, tzinfo=timezone.utc))
        self.assertEqual(pid, "123")
        self.assertEqual(calls[0]["published"], "false")
        self.assertNotIn("published", calls[1])

    def test_run_records_and_never_raises_on_failure(self):
        new = [pos(1), pos(2), pos(3)]
        self.assertTrue(new)
        record = {"posted": [], "history": []}
        with mock.patch.object(fs, "picture", return_value=b"png"), \
             mock.patch.object(fs.requests, "post", side_effect=RuntimeError("network down")):
            done = fs.run(new, record, TODAY, "g", "p", "t", now=datetime(2026, 11, 30, 12, tzinfo=timezone.utc))
        self.assertEqual(done, [])
        with mock.patch.object(fs, "picture", return_value=b"png"), \
             mock.patch.object(fs.requests, "post", return_value=self._resp(200, {"id": "9"})):
            done = fs.run(new, record, TODAY, "g", "p", "t", now=datetime(2026, 11, 30, 12, tzinfo=timezone.utc))
        self.assertEqual(len(done), 2)
        self.assertEqual(len(record["spotlight"]), 2)


if __name__ == "__main__":
    unittest.main()
