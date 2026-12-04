"""Offline tests for 'Paste a posting' (no internet, no API keys)."""
import io
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from pipeline import ai, config, paste, run, store

TODAY = date(2026, 12, 4)

MSU_POST = """🌎 There's still time to apply! Funded Ph.D. research assistantship at Michigan State University.

Drs. Kajal Gulati and David Ortega in the Department of Agricultural, Food, and Resource Economics (AFRE) are seeking an incoming Ph.D. student to contribute to research examining global agricultural and food markets, policy and trade.

The funded research assistantship offers:
✔️ Graduate stipend
✔️ Tuition coverage

📅 Application Deadline: December 15, 2026

🔗 Learn more and apply:
https://lnkd.in/gN8rEGxE

[#MSUAFRE](https://www.linkedin.com/search/results/all/?keywords=%23msuafre&origin=HASH_TAG_FROM_FEED)
"""

OSU_POST = """I’m looking for one M.S. and one Ph.D. student to join our turfgrass research program at Oklahoma State University starting Summer 2027. Both positions are fully funded.
Please feel free to share with anyone who might be interested!
Contact: [my.xiang@okstate.edu](mailto:my.xiang@okstate.edu)"""

ISSUE_BODY = """### Post text

{post}

### Screenshot or photo

![flyer](https://github.com/user-attachments/assets/1234abcd-0000-1111-2222-333344445555)

### Link to the post (optional)

https://lnkd.in/p/gbBwSgJb
"""

AI_ANSWER = {"page_type": "graduate position posting", "reason": "A funded PhD RA at MSU.", "positions": [{
    "title": "PhD Research Assistantship: Agricultural and Food Markets, Policy, and Trade",
    "university": "Michigan State University", "department": "Agricultural, Food, and Resource Economics",
    "advisor": "Dr. Kajal Gulati and Dr. David Ortega", "city": "East Lansing", "state": "Michigan",
    "country": "United States", "degree": "PhD", "field": "Agricultural & Resource Economics, Policy",
    "topics": ["Trade policy", "Food security"], "funding_status": "Funded", "funding": "Stipend, tuition, health insurance",
    "stipend": "", "tuition": "Covered", "deadline": "2026-12-15", "deadline_note": "", "start_term": "",
    "international": "Not stated", "how_to_apply": "Apply to the AFRE PhD program.",
    "summary": "The student will study how agricultural markets and trade policy shape food security.",
    "relevance": "Clearly agriculture, forestry or natural resources", "confidence": 0.9}]}


def tiny_png() -> bytes:
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (40, 20), "white").save(buf, "PNG")
    return buf.getvalue()


class FormTests(unittest.TestCase):
    def test_reads_text_link_and_pictures(self):
        p = paste.parse_issue_body(ISSUE_BODY.format(post=MSU_POST))
        self.assertIn("Michigan State University", p["text"])
        self.assertEqual(p["link"], "https://lnkd.in/p/gbBwSgJb")
        self.assertEqual(len(p["image_urls"]), 1)
        self.assertNotIn("user-attachments", p["text"])

    def test_empty_sections(self):
        p = paste.parse_issue_body("### Post text\n\n_No response_\n\n### Link to the post (optional)\n\n_No response_")
        self.assertEqual((p["text"], p["link"], p["image_urls"]), ("", "", []))

    def test_tidies_linkedin_clutter(self):
        t = paste.tidy_post_text(MSU_POST + "\nShow less")
        self.assertIn("#MSUAFRE", t)
        self.assertNotIn("linkedin.com/search", t)
        self.assertNotIn("Show less", t)

    def test_link_kinds(self):
        self.assertTrue(paste.is_post_link("https://lnkd.in/p/gbBwSgJb"))
        self.assertTrue(paste.is_post_link("https://www.linkedin.com/posts/abc"))
        self.assertFalse(paste.is_post_link("https://lnkd.in/gN8rEGxE"))
        html = ('<html><a href="https://www.linkedin.com/legal">x</a><a data-tracking-control-name="external_url_click" '
                'href="https://www.canr.msu.edu/afre/graduate">go</a></html>')
        self.assertEqual(paste.external_link_in(html), "https://www.canr.msu.edu/afre/graduate")

    def test_only_owner(self):
        self.assertTrue(paste.allowed({"author_association": "OWNER", "user": {"login": "Nishani53"}}))
        self.assertFalse(paste.allowed({"author_association": "NONE", "user": {"login": "stranger"}}))
        with mock.patch.dict(os.environ, {"PASTE_USERS": "helper1, Helper2"}):
            self.assertTrue(paste.allowed({"author_association": "CONTRIBUTOR", "user": {"login": "helper2"}}))


class CheckTests(unittest.TestCase):
    def setUp(self):
        self.no_net = mock.patch.object(paste, "linked_pages", return_value=([], ["https://lnkd.in/p/gbBwSgJb"]))
        self.no_net.start()
        self.no_ocr = mock.patch.object(paste, "ocr", return_value="")
        self.no_ocr.start()

    def tearDown(self):
        self.no_net.stop()
        self.no_ocr.stop()

    def test_ai_one_request_with_picture(self):
        g = ai.Gemini(api_key="test", model="gemini-test")
        resp = mock.Mock(status_code=200, json=lambda: {"candidates": [{"content": {"parts": [
            {"text": __import__("json").dumps(AI_ANSWER)}]}}]})
        resp.raise_for_status = lambda: None
        with mock.patch.object(g.session, "post", return_value=resp) as post, \
                mock.patch.object(ai.time, "sleep"):
            r = paste.check({"text": MSU_POST, "link": "https://lnkd.in/p/gbBwSgJb", "image_urls": [],
                             "image_bytes": [tiny_png()]}, g, TODAY, {}, use_ai=True)
        self.assertEqual(post.call_count, 1)  # exactly one Gemini request
        parts = post.call_args.kwargs["json"]["contents"][0]["parts"]
        self.assertTrue(any("inline_data" in p for p in parts))  # the picture went in the same request
        self.assertEqual(r["status"], "added")
        x = r["items"][0]
        self.assertEqual((x["university"], x["deadline"], x["field"]),
                         ("Michigan State University", "2026-12-15", "Agricultural & Resource Economics, Policy"))
        self.assertEqual(x["url"], "https://lnkd.in/p/gbBwSgJb")
        self.assertEqual(x["sources"], [paste.SOURCE_LINKEDIN])
        self.assertIn("1 Gemini request and no Tavily", paste.reply_text(r, 1, None))

    def test_quota_falls_back_to_rules(self):
        g = ai.Gemini(api_key="test", model="gemini-test")
        with mock.patch.object(g, "check_page", side_effect=ai.QuotaExhausted("PerDay")):
            r = paste.check({"text": MSU_POST, "link": "", "image_urls": []}, g, TODAY, {}, use_ai=True)
        self.assertEqual((r["status"], r["checked_by"]), ("added", "rules"))
        x = r["items"][0]
        self.assertEqual((x["university"], x["state"], x["degree"], x["deadline"], x["funding_status"], x["tuition"]),
                         ("Michigan State University", "Michigan", "PhD", "2026-12-15", "Funded", "Covered"))
        self.assertIn("simpler listing", paste.reply_text(r, 0, None))

    def test_contact_email_kept(self):
        r = paste.check({"text": OSU_POST, "link": "", "image_urls": []}, ai.Gemini(api_key=""), TODAY, {}, use_ai=False)
        self.assertEqual(r["status"], "added")
        x = r["items"][0]
        self.assertEqual(x["university"], "Oklahoma State University")
        self.assertEqual(x["degree"], "MS or PhD")
        self.assertIn("my.xiang@okstate.edu", x["how_to_apply"])
        self.assertTrue(x["url"].startswith(("https://", "mailto:")))

    def test_nothing_to_read(self):
        r = paste.check({"text": "", "link": "", "image_urls": []}, ai.Gemini(api_key=""), TODAY, {}, use_ai=False)
        self.assertEqual(r["status"], "rejected")


class SavingTests(unittest.TestCase):
    def test_publish_and_daily_robot_leaves_it_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            cwd = os.getcwd()
            os.chdir(tmp)
            try:
                Path("data").mkdir()
                with mock.patch.object(paste, "linked_pages", return_value=([], [])), \
                        mock.patch.object(paste, "ocr", return_value=""), \
                        mock.patch.object(paste.position_pages, "build"):
                    r = paste.check({"text": MSU_POST, "link": "https://lnkd.in/p/gbBwSgJb", "image_urls": []},
                                    ai.Gemini(api_key=""), TODAY, {}, use_ai=False)
                    listings = paste.publish(r["items"], set(), TODAY, dry_run=False)
                self.assertEqual(len(listings), 1)
                state = store.read_json(store.STATE, {})
                self.assertEqual(list(state["pages"].values())[0]["status"], "pasted")
                # The daily robot must not try to re-open the LinkedIn link (it would fail and unpublish it).
                queue = run.plan_checks([{"url": "https://lnkd.in/p/gbBwSgJb", "source": "Web search"}], state, {}, TODAY)
                self.assertEqual(queue, [])
                # A second paste of the same position is recognised.
                self.assertIsNotNone(paste.already_listed(dict(listings[0], id="other"), listings))
            finally:
                os.chdir(cwd)

    def test_daily_limit(self):
        ledger = {"ai_used": {"2026-12-04": config.PASTE_AI_PER_DAY}, "retry": []}
        self.assertEqual(paste.ai_left_today(ledger, "2026-12-04"), 0)
        self.assertEqual(paste.ai_left_today(ledger, "2026-12-05"), config.PASTE_AI_PER_DAY)


if __name__ == "__main__":
    unittest.main()
