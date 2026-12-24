"""Offline tests for the weekly Facebook reel (no network; ffmpeg only where it is installed)."""
import json
import shutil
import tempfile
import unittest
import wave
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from PIL import Image

from pipeline import fbreel as fr

TODAY = date(2026, 12, 6)


def pos(i, **kw):
    x = dict(id=f"id{i:010d}", url=f"https://u{i}.edu/p", title=f"PhD position {i} on forest soils and carbon",
             university=f"University {i}", state="Iowa", country="United States", degree="PhD", field=f"Field {i}",
             funding_status="Funded", stipend="$28,000/yr", tuition="Covered", international="Open to international applicants",
             deadline="2027-02-01", summary="A project.", category="main", first_seen="2026-11-01")
    x.update(kw)
    return x


class ChooseTests(unittest.TestCase):
    def test_busy_week_shows_new_positions(self):
        L = [pos(i, first_seen="2026-12-04") for i in range(6)] + [pos(20)]
        kind, picks, on_map, count = fr.choose(L, {}, TODAY)
        self.assertEqual((kind, len(picks), count), ("new", 4, 6))
        self.assertEqual(len(on_map), 7)

    def test_quiet_week_shows_deadlines_coming_up(self):
        L = [pos(1, deadline="2026-12-20"), pos(2, deadline="2026-12-08"), pos(3, deadline="2027-06-01"),
             pos(4, deadline="2026-12-28"), pos(5, deadline="2027-01-10"), pos(6, deadline="2026-12-01")]
        kind, picks, _, count = fr.choose(L, {}, TODAY)
        self.assertEqual(kind, "soon")
        ids = [x["id"] for x in picks]
        self.assertNotIn(L[1]["id"], ids)            # closes in 2 days: too late to recommend
        self.assertNotIn(L[5]["id"], ids)            # already closed
        self.assertEqual([x["deadline"] for x in picks], sorted(x["deadline"] for x in picks))

    def test_same_positions_are_not_shown_two_weeks_running(self):
        L = [pos(i, first_seen="2026-12-04") for i in range(10)]
        _, first, _, _ = fr.choose(L, {}, TODAY)
        record = {"reels": [{"date": "2026-11-29", "positions": [x["id"] for x in first]}]}
        _, second, _, _ = fr.choose(L, record, TODAY)
        self.assertFalse({x["id"] for x in first} & {x["id"] for x in second})

    def test_works_with_few_positions_and_none(self):
        self.assertEqual(fr.choose([], {}, TODAY)[1], [])
        kind, picks, _, _ = fr.choose([pos(1)], {}, TODAY)
        self.assertEqual(len(picks), 1)

    def test_caption(self):
        text = fr.caption("new", [pos(1), pos(2, deadline="")], 6, 40, TODAY)
        self.assertIn("6 new MS & PhD", text)
        self.assertIn("open until filled", text)
        self.assertIn("nareshkhanal.com.np/grad-assistantships-usa", text)
        self.assertIn("#GradSchool", text)


class RenderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        L = [pos(i, first_seen="2026-12-04", state=s, deadline=d)
             for i, (s, d) in enumerate([("Maine", "2027-01-15"), ("Oregon", ""), ("Alberta", "2026-12-20"), ("Texas", "2027-03-01")])]
        L[0]["title"] = "A very long position title " * 8       # must wrap and be shortened, not overflow
        kind, picks, on_map, count = fr.choose(L, {}, TODAY)
        cls.reel = fr.Reel(kind, picks, on_map, count, len(on_map), TODAY)

    def test_length_and_frame_size(self):
        r = self.reel
        self.assertEqual(r.frames, round(r.duration * fr.FPS))
        self.assertTrue(20 <= r.duration <= 30)
        for i in (0, 20, r.frames // 2, r.frames - 1):
            self.assertEqual(r.render(i).size, (fr.W, fr.H))

    def test_every_frame_of_each_scene_draws(self):
        r = self.reel
        for start, end, _ in r.scenes:
            for t in (start, (start + end) / 2, end - 0.02):
                im = r.render(int(t * fr.FPS))
                self.assertEqual(im.mode, "RGB")

    def test_text_stays_in_the_safe_area(self):
        # Facebook draws buttons down the right edge and along the bottom: while a scene holds still,
        # nothing but the background may be there (cards sliding past are fine)
        from PIL import ImageChops
        r = self.reel
        right, bottom = (fr.RIGHT + 24, 330, fr.W, 1500), (0, 1500, fr.W, fr.H)

        def drawn(frame, box):
            d = ImageChops.difference(frame.crop(box), r.base.crop(box)).convert("L").point(lambda v: 255 if v > 8 else 0)
            return d.getbbox()

        checked = 0
        for start, end, _ in r.scenes:
            for t in (start + 1.2, (start + end) / 2 + 0.2, end - 0.7):
                if not start + 1.1 < t < end - 0.5:
                    continue
                frame = r.render(int(t * fr.FPS))
                checked += 1
                self.assertIsNone(drawn(frame, right), f"t={t:.1f}s draws in the right-hand button zone")
                self.assertIsNone(drawn(frame, bottom), f"t={t:.1f}s draws in the bottom button zone")
        self.assertGreater(checked, 5)

    def test_audio_is_stereo_48k_and_the_right_length(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "t.wav"
            fr.make_audio(p, 2.0)
            with wave.open(str(p)) as w:
                self.assertEqual((w.getnchannels(), w.getframerate(), w.getnframes()), (2, 48000, 96000))

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg is not installed here")
    def test_encode_makes_a_small_valid_mp4(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "t.mp4"
            fr.encode((Image.new("RGB", (64, 112), "#ffe7d2") for _ in range(15)), out, (64, 112), None, 0.5)
            self.assertGreater(out.stat().st_size, 500)
            self.assertEqual(out.read_bytes()[4:8], b"ftyp")


class PostingTests(unittest.TestCase):
    def _resp(self, status=200, body=None, text=""):
        r = mock.Mock()
        r.status_code, r.text = status, text or json.dumps(body or {})
        r.json.return_value = body or {}
        r.headers = {"content-type": "application/json"}
        return r

    def test_post_reel_runs_start_upload_finish(self):
        with tempfile.TemporaryDirectory() as tmp:
            mp4 = Path(tmp) / "r.mp4"
            mp4.write_bytes(b"0123456789")
            calls = []

            def fake_post(url, **kw):
                calls.append((url, kw))
                if "video_reels" in url and kw["data"].get("upload_phase") == "start":
                    return self._resp(body={"video_id": "77", "upload_url": "https://rupload.facebook.com/video-upload/v26.0/77"})
                if "rupload" in url:
                    return self._resp(body={"success": True}, text='{"success":true}')
                return self._resp(body={"success": True})

            status = self._resp(body={"status": {"video_status": "ready"}})
            with mock.patch("requests.post", side_effect=fake_post), mock.patch("requests.get", return_value=status), \
                    mock.patch("time.sleep"):
                vid = fr.post_reel("https://graph.test/v26.0", "PAGE", "TOKEN", mp4, "hello")
            self.assertEqual(vid, "77")
            upload = [kw for url, kw in calls if "rupload" in url][0]
            self.assertEqual(upload["headers"]["file_size"], "10")
            self.assertEqual(upload["headers"]["Authorization"], "OAuth TOKEN")
            finish = [kw for url, kw in calls if "video_reels" in url][-1]["data"]
            self.assertEqual((finish["upload_phase"], finish["video_state"], finish["description"]), ("finish", "PUBLISHED", "hello"))

    def test_facebook_error_is_reported_without_the_token(self):
        bad = self._resp(status=400, body={"error": {"message": "Invalid OAuth access token."}})
        with mock.patch("requests.post", return_value=bad), tempfile.TemporaryDirectory() as tmp:
            mp4 = Path(tmp) / "r.mp4"
            mp4.write_bytes(b"x")
            with self.assertRaises(RuntimeError) as cm:
                fr.post_reel("https://graph.test", "PAGE", "SECRET-TOKEN", mp4, "x")
            self.assertIn("Invalid OAuth", str(cm.exception))
            self.assertNotIn("SECRET-TOKEN", str(cm.exception))


class RunTests(unittest.TestCase):
    L = [pos(i, first_seen="2026-12-04") for i in range(6)]

    def _fake_video(self, reel, out):
        Path(out).write_bytes(b"mp4")
        return out

    def test_posts_then_waits_two_days(self):
        record = {}
        start = TODAY
        with mock.patch.object(fr, "make_video", side_effect=self._fake_video), \
                mock.patch.object(fr, "post_reel", return_value="55") as post:
            self.assertTrue(fr.run(self.L, record, start, "g", "p", "t"))
            self.assertEqual(record["reels"][0]["video_id"], "55")
            self.assertFalse(fr.run(self.L, record, start + timedelta(days=1), "g", "p", "t"))  # next day: no
            self.assertTrue(fr.run(self.L, record, start + timedelta(days=2), "g", "p", "t"))   # two days later: yes
            self.assertEqual(post.call_count, 2)

    def test_sunday_new_other_days_closing_soon(self):
        sunday = date(2026, 12, 6)
        self.assertEqual(fr.choose(self.L, {}, sunday)[0], "new")
        self.assertEqual(fr.choose(self.L, {}, sunday + timedelta(days=2))[0], "soon")

    def test_preview_never_posts(self):
        record = {}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(fr, "make_video", side_effect=self._fake_video), \
                mock.patch.object(fr, "post_reel") as post:
            self.assertFalse(fr.run(self.L, record, TODAY, "g", "p", "t", preview=True, out=Path(tmp) / "x.mp4"))
            post.assert_not_called()
            self.assertNotIn("reels", record)

    def test_a_facebook_failure_never_stops_main(self):
        with tempfile.TemporaryDirectory() as tmp:
            reels = Path(tmp) / "reels.json"
            with mock.patch.object(fr, "REELS", reels), mock.patch.object(fr, "_load", side_effect=lambda p, d: {"listings": self.L} if "listings" in str(p) else d), \
                    mock.patch.object(fr, "make_video", side_effect=self._fake_video), \
                    mock.patch.object(fr, "post_reel", side_effect=RuntimeError("Facebook said 190")), \
                    mock.patch.dict("os.environ", {"FB_PAGE_ID": "1", "FB_PAGE_TOKEN": "2"}):
                self.assertEqual(fr.main([]), 0)
            self.assertFalse(reels.exists())


if __name__ == "__main__":
    unittest.main()
