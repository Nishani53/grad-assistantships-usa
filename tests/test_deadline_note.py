"""A date written in the deadline note becomes the deadline."""
import unittest

from pipeline import store


class DeadlineNoteTests(unittest.TestCase):
    def go(self, note, deadline=""):
        x = {"deadline": deadline, "deadline_note": note}
        store.deadline_from_note(x)
        return x["deadline"]

    def test_plain_dates_move(self):
        for note in ("December 15, 2026", "December 15, 2026 (passed)", "Deadline: December 15, 2026", "Apply by Dec 15, 2026."):
            self.assertEqual(self.go(note), "2026-12-15", note)

    def test_other_notes_stay(self):
        for note in ("Review begins January 15, 2027", "Open until filled", "Fall 2027 entry", "Can start in January 2027", ""):
            self.assertEqual(self.go(note), "", note)

    def test_a_real_deadline_is_kept(self):
        self.assertEqual(self.go("December 15, 2026", "2027-01-10"), "2027-01-10")


if __name__ == "__main__":
    unittest.main()
