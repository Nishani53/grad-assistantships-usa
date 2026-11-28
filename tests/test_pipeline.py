"""Offline tests: no internet or API keys needed.  Run:  python -m unittest -v"""
import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from pipeline import ai, config, rules, run, sources, store, web

TODAY = date(2026, 11, 28)

TAMU_HTML = """
<html><body>
<a id="job-120426-result" href="#job-120426"><h5>PhD Research Assistantship: Urban FIA Wood Resources</h5><p>SUNY ESF (State)</p></a>
<a id="job-99975-result" href="#job-99975"><h5>Assistant Professor - Wildlife Management</h5><p>TAMU (State)</p></a>
<a id="job-777-result" href="#job-777"><h5>Mussel Ecology Project</h5><p>Texas A&amp;M (State)</p></a>
<div id="job-120426" role="tabpanel"><h5>PhD Research Assistantship: Urban FIA</h5>Application Deadline: 03/31/2027 Tags: Graduate Opportunities</div>
<div id="job-99975" role="tabpanel">Faculty position. Tags: Faculty</div>
<div id="job-777" role="tabpanel">One PhD and one MS assistantship. Tags: Graduate Opportunities</div>
</body></html>"""


class PrefilterTests(unittest.TestCase):
    def test_keeps_graduate_titles(self):
        for t in ["Ph.D. Graduate Assistantship - Invasive Cattail", "M.S. Assistantship: Gray Wolf Ecology",
                  "Graduate Research Assistant (GRA) in Soil Carbon", "MS or PhD student in forest biometrics",
                  "PhD Position: Plant Pathogen Metagenomics"]:
            self.assertTrue(rules.looks_graduate(t), t)

    def test_drops_other_jobs(self):
        for t in ["Assistant Professor of Forestry", "Postdoctoral Researcher in Soil Ecology",
                  "Seasonal Wildlife Technician", "Graduate Admissions", "Careers", "Forester II"]:
            self.assertFalse(rules.looks_graduate(t), t)

    def test_unmixed_board_keeps_everything_reasonable(self):
        self.assertTrue(rules.looks_graduate("Bird migration project, Smith Lab", mixed=False))


class DateAndFieldTests(unittest.TestCase):
    def test_dates(self):
        self.assertEqual(rules.parse_any_date("January 15, 2027"), date(2027, 1, 15))
        self.assertEqual(rules.parse_any_date("Sept. 3, 2027"), date(2027, 9, 3))
        self.assertEqual(rules.parse_any_date("03/31/2027"), date(2027, 3, 31))
        self.assertEqual(rules.find_deadline("Review of applications begins December 1st, 2026."), date(2026, 12, 1))

    def test_degree_and_field(self):
        self.assertEqual(rules.degree_of("M.S. & Ph.D. Assistantship"), "MS or PhD")
        self.assertEqual(rules.field_of("PhD in corn nitrogen management"), "Agronomy & Crop Science")
        self.assertEqual(rules.field_of("MS: gray fox survival"), "Wildlife & Fisheries")

    def test_rule_verdict(self):
        text = ("We are seeking a PhD student for a graduate research assistantship in forest ecology at the "
                "University of Maine, Orono, Maine. Stipend $30,000 per year. Application deadline: January 15, 2027.")
        v = rules.rule_verdict("PhD Assistantship in Forest Ecology", text, "https://umaine.edu/x", TODAY)
        self.assertEqual(store.rule_positions(v)[0]["deadline"], "2027-01-15")
        foreign = rules.rule_verdict("PhD position in forest ecology", "PhD student wanted at a university in Ontario, Canada.",
                                     "https://example.ca/x", TODAY)
        self.assertEqual(store.rule_positions(foreign), [])


class SourceParserTests(unittest.TestCase):
    def test_tamu(self):
        found = sources.parse_tamu(TAMU_HTML, "TAMU")
        self.assertEqual(len(found), 3)
        self.assertEqual(found[0]["url"], "https://jobs.rwfm.tamu.edu/view-job/?id=120426")
        self.assertTrue(found[0]["graduate_tag"])
        self.assertTrue(found[2]["graduate_tag"])  # vague title, but tagged by the board
        self.assertFalse(found[1]["graduate_tag"])

    def test_links(self):
        html = """<ul><li><a href="/job/123/phd-soil">PhD Assistantship in Soil Microbiology</a></li>
                  <li><a href="/job/124/tech">Field Technician</a></li><li><a href="/about">About us</a></li></ul>"""
        board = dict(name="B", link_pattern=r"/job/", mixed=True)
        found = sources.parse_links(html, "https://careers.example.org/jobs/", board)
        self.assertEqual([c["url"] for c in found], ["https://careers.example.org/job/123/phd-soil"])

    def test_query_rotation_covers_everything(self):
        combos = len(config.SEARCH_TOPICS) * len(config.SEARCH_PATTERNS)
        seen = set()
        for d in range(0, combos // config.TAVILY_SEARCHES_PER_RUN + 2):
            seen.update(sources.todays_queries(date.fromordinal(TODAY.toordinal() + d), config.TAVILY_SEARCHES_PER_RUN))
        self.assertEqual(len(seen), combos)


class StoreTests(unittest.TestCase):
    def pos(self, **kw):
        p = dict(title="PhD Assistantship in Forest Carbon", university="University of Maine", state="ME",
                 degree="PhD", field="Forestry & Forest Ecology", funding_status="Funded", deadline="2027-01-15",
                 international="Not stated", summary="A project.", confidence=0.9)
        p.update(kw)
        return p

    def test_make_listings_validates(self):
        items, drops = store.make_listings(
            [self.pos(), self.pos(title="Old one", deadline="2026-01-01"), self.pos(title="Unsure thing", confidence=0.2),
             self.pos(title="Odd field", field="Astrology")], "https://umaine.edu/a", "Board", TODAY, "AI", {})
        self.assertEqual([i["title"] for i in items], ["PhD Assistantship in Forest Carbon", "Odd field"])
        self.assertEqual(items[0]["state"], "Maine")
        self.assertEqual(items[1]["field"], "Other related field")
        self.assertEqual(len(drops), 2)

    def test_recent_past_deadline_is_kept(self):
        items, _ = store.make_listings([self.pos(deadline="2026-11-01")], "https://x.edu/p", "B", TODAY, "AI", {})
        self.assertEqual(len(items), 1)
        self.assertEqual(len(store.finalize(items, TODAY)), 1)
        self.assertEqual(store.finalize(items, date(2027, 4, 1)), [])  # > 120 days later

    def test_finalize_dedupes_and_expires(self):
        a, _ = store.make_listings([self.pos()], "https://jobs.rwfm.tamu.edu/view-job/?id=1", "TAMU", TODAY, "AI", {})
        b, _ = store.make_listings([self.pos(funding="$30,000/yr")], "https://umaine.edu/a", "UMaine", TODAY, "AI", {})
        c, _ = store.make_listings([self.pos(title="Rolling MS position", deadline="")], "https://x.edu/c", "S",
                                   date(2026, 1, 1), "AI", {})
        out = store.finalize(a + b + c, TODAY)
        self.assertEqual(len(out), 1)  # c too old without deadline; a+b merged
        self.assertEqual(out[0]["url"], "https://umaine.edu/a")
        self.assertEqual(out[0]["sources"], ["TAMU", "UMaine"])
        self.assertIn("https://jobs.rwfm.tamu.edu/view-job/?id=1", out[0]["also_at"])

    def test_normalize_url(self):
        self.assertEqual(web.normalize_url("http://www.x.edu/a/?utm_source=t&id=2"), "https://x.edu/a?id=2")


class AIResponseTests(unittest.TestCase):
    def test_parse(self):
        payload = {"candidates": [{"content": {"parts": [{"text": json.dumps(
            {"page_type": "graduate position posting", "positions": [{"title": "X"}], "reason": "ok"})}]}}]}
        self.assertEqual(ai.parse_response(payload)["positions"], [{"title": "X"}])
        self.assertEqual(ai.parse_response({"candidates": []})["positions"], [])
        bad = {"candidates": [{"content": {"parts": [{"text": "not json"}]}}]}
        self.assertEqual(ai.parse_response(bad)["positions"], [])

    def test_schema_fields_match_config(self):
        self.assertEqual(ai.POSITION_SCHEMA["properties"]["field"]["enum"], config.FIELDS)


class FakeGemini:
    def __init__(self, *a, **k):
        self.model, self.calls = "fake-model", 0

    available = True

    def check_page(self, url, title, text, today):
        self.calls += 1
        if "phd" in url:
            return {"page_type": "graduate position posting", "reason": "ok", "positions": [dict(
                title="PhD Assistantship in Soil Carbon", university="Iowa State University", state="Iowa",
                degree="PhD", field="Soil Science", funding_status="Funded", deadline="2027-02-01",
                international="Open to international applicants", summary="Soil carbon project.", confidence=0.95)]}
        return {"page_type": "general program or funding page", "reason": "no specific opening", "positions": []}


class EndToEndTest(unittest.TestCase):
    def test_full_run_offline(self):
        with tempfile.TemporaryDirectory() as tmp:
            cwd = os.getcwd()
            os.chdir(tmp)
            try:
                cands = [sources.candidate("https://iastate.edu/phd-soil", "PhD Assistantship in Soil Carbon", "Board",
                                           text="x" * 300),
                         sources.candidate("https://iastate.edu/grad-admissions", "Graduate Assistantships", "Board",
                                           text="y" * 300)]
                with mock.patch.object(sources, "collect_boards", return_value=(cands, {"Board": {"ok": True}})), \
                        mock.patch.object(ai, "Gemini", FakeGemini):
                    report = run.run(use_search=False, today=TODAY)
                    self.assertEqual(report["listings"], 1)
                    data = json.loads(Path("data/listings.json").read_text())
                    self.assertEqual(data["listings"][0]["international"], "Open to international applicants")
                    # Second run the same day: nothing is re-checked (cache works).
                    report2 = run.run(use_search=False, today=TODAY)
                    self.assertEqual(report2["stats"]["ai_checks"], 0)
                    self.assertEqual(report2["listings"], 1)
            finally:
                os.chdir(cwd)


class QuotaGemini(FakeGemini):
    def check_page(self, *a, **k):
        raise ai.QuotaExhausted("per day")


class QuotaTest(unittest.TestCase):
    def test_unchecked_pages_wait_for_tomorrow(self):
        with tempfile.TemporaryDirectory() as tmp:
            cwd = os.getcwd()
            os.chdir(tmp)
            try:
                cands = [sources.candidate("https://iastate.edu/phd-soil", "PhD Assistantship in Soil Carbon", "Board",
                                           text="x" * 300)]
                with mock.patch.object(sources, "collect_boards", return_value=(cands, {})), \
                        mock.patch.object(ai, "Gemini", QuotaGemini):
                    report = run.run(use_search=False, today=TODAY)
                self.assertEqual(report["pending"], 1)
                self.assertEqual(report["listings"], 0)
            finally:
                os.chdir(cwd)


if __name__ == "__main__":
    unittest.main()
