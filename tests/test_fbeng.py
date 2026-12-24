"""Offline tests for the daily engineering post on Facebook (no network)."""
import unittest
from datetime import date, datetime, timezone
from unittest import mock

from pipeline import facebook, fbeng, fbspotlight, fbstory

DAY = date(2026, 12, 25)
F = list(fbeng.FIELD)


def pos(i, **kw):
    x = dict(id=f"id{i}", url=f"https://u{i}.edu/p", title=f"PhD position {i}", university=f"University {i}",
             state="Iowa", country="United States", degree="PhD", field=F[i % len(F)], funding_status="Funded",
             stipend="", tuition="Not stated", international="Not stated", deadline="2027-02-01",
             summary="A project.", category="main", first_seen="2026-12-23")
    x.update(kw)
    return x


class EngineeringTests(unittest.TestCase):
    def test_one_per_field_and_university(self):
        L = [pos(i, field=F[i % 3]) for i in range(9)] + [pos(20, university="University 0", field=F[7])]
        got = fbeng.pick(L, DAY, {})
        self.assertEqual(len({x["field"] for x in got}), len(got))
        self.assertEqual(len({x["university"] for x in got}), len(got))

    def test_leaves_out_unsuitable(self):
        bad = [pos(0, state=""), pos(1, international="US citizens / permanent residents only"),
               pos(2, deadline="2026-12-28"), pos(3, first_seen="2026-11-01"), pos(4, category="related"), pos(5), pos(6)]
        got = fbeng.pick(bad, DAY, {"posted": ["id5"]}, {"https://u6.edu/p"})
        self.assertEqual(got, [])

    def test_fields_take_turns(self):
        rec = {"posts": [{"for": "2026-12-24", "fields": F[:5]}]}
        got = fbeng.pick([pos(i) for i in range(16)], DAY, rec)
        self.assertFalse({x["field"] for x in got} & set(F[:5]))

    def test_slot_and_no_double_post(self):
        self.assertEqual(fbeng.next_slot(datetime(2026, 12, 24, 23, tzinfo=timezone.utc)).date(), DAY)
        self.assertEqual(fbeng.next_slot(datetime(2026, 12, 25, 8, tzinfo=timezone.utc)).date(), DAY)
        self.assertEqual(fbeng.next_slot(datetime(2026, 12, 25, 11, 30, tzinfo=timezone.utc)).date(), date(2026, 12, 26))
        rec, L = {}, [pos(i) for i in range(16)]
        with mock.patch.object(fbeng, "send", return_value="1_2") as send:
            self.assertTrue(fbeng.run(L, 16, rec, set(), datetime(2026, 12, 24, 23, tzinfo=timezone.utc), "p", "t"))
            self.assertFalse(fbeng.run(L, 16, rec, set(), datetime(2026, 12, 25, 8, tzinfo=timezone.utc), "p", "t"))
            self.assertEqual(send.call_count, 1)
        self.assertEqual(len(rec["posted"]), 5)

    def test_foreign_university_with_a_wrong_state(self):
        self.assertFalse(fbspotlight.has_place(pos(1, university="Politecnico di Milano", state="Ontario")))
        self.assertTrue(fbspotlight.has_place(pos(1, university="University of Maine", state="Maine")))

    def test_positions_without_a_state_are_never_posted(self):
        x = pos(1, state="", field="Soil Science")
        self.assertEqual(facebook.pick_new([x], set(), DAY), [])
        self.assertEqual(fbspotlight.pick([x], DAY), [])
        self.assertEqual(fbstory.choose([x], [x], DAY)[1], [])


if __name__ == "__main__":
    unittest.main()
