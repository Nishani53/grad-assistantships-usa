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
        foreign = rules.rule_verdict("PhD position in forest ecology", "PhD student wanted at a university in Freiburg, Germany.",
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


class DuplicateAndFilterTests(unittest.TestCase):
    def item(self, title, degree="MS", uni="University of Wyoming"):
        return dict(title=title, degree=degree, university=uni)

    def test_same_position(self):
        a = self.item("Graduate Assistantship (M.S.) Amphibian Ecology")
        self.assertTrue(store.same_position(a, self.item("Graduate Assistantship (M.S.) in Amphibian Ecology")))
        self.assertTrue(store.same_position(a, self.item("Graduate Research Assistantship in Amphibian Ecology and Conservation", "MS or PhD")))
        self.assertFalse(store.same_position(self.item("MS Student - Bay Area Raccoon Project", "MS"),
                                             self.item("PhD Student - Bay Area Raccoon Project", "PhD")))
        self.assertFalse(store.same_position(
            self.item("Master of Science (MS) Assistantship in Urban Forestry (Urban Forest Inventories)", uni="Auburn University"),
            self.item("Master of Science (MS) Assistantship in Urban Forestry (Human Dimensions)", uni="Auburn University")))
        self.assertFalse(store.same_position(a, self.item("Graduate Assistantship (M.S.) Amphibian Ecology", uni="Utah State University")))

    def test_foreign_and_offtopic_dropped(self):
        base = dict(degree="MS or PhD", field="Water, Hydrology & Watersheds", funding_status="Funded", deadline="2027-01-15",
                    international="Not stated", summary="x", confidence=0.9)
        ubc = dict(base, title="Graduate Student Opportunities in Freshwater Science", university="University of Melbourne",
                   city="Melbourne, Australia", state="")
        cancer = dict(base, title="Fully Funded PhD Opportunity in Cancer Metastasis", university="William & Mary",
                      state="Virginia", relevance="Not related")
        items, drops = store.make_listings([ubc, cancer], "https://x/p", "S", TODAY, "AI", {})
        self.assertEqual(items, [])
        self.assertEqual(len(drops), 2)

    def test_canada_and_possibly_related(self):
        base = dict(degree="MSc", field="Forestry & Forest Ecology", funding_status="Funded", deadline="2027-01-15",
                    international="Not stated", summary="x", confidence=0.9)
        ubc = dict(base, title="MSc in Northern Forest Ecology", university="University of British Columbia",
                   city="Vancouver", state="BC", country="Canada", relevance="Clearly agriculture, forestry or natural resources")
        biotech = dict(base, title="PhD in Microbial Biotechnology for Soil Health", university="Cornell University",
                       state="New York", relevance="Possibly related")
        items, drops = store.make_listings([ubc, biotech], "https://x/p", "S", TODAY, "AI", {})
        self.assertEqual(drops, [])
        self.assertEqual((items[0]["state"], items[0]["country"], items[0]["category"]), ("British Columbia", "Canada", "main"))
        self.assertEqual((items[1]["country"], items[1]["category"]), ("United States", "possible"))

    def test_page_board_follows_position_links(self):
        html = """<main><h1>Research Assistantships and Other Positions</h1>
          <a href="/?p=1">MS Research Assistantship - Longleaf Pine Stand Dynamics</a>
          <a href="/?p=2">Post-Doctoral Fellow- Forest Operations</a>
          <a href="https://other.org/x">MS Assistantship elsewhere</a></main>"""
        class R: text = html
        with mock.patch.object(web, "get", return_value=R()):
            found = sources.collect_page(dict(name="Auburn", url="https://cfwe.auburn.edu/research-assistantships-and-positions/"))
        self.assertEqual([c["url"] for c in found],
                         ["https://cfwe.auburn.edu/research-assistantships-and-positions/", "https://cfwe.auburn.edu/?p=1"])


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
                stipend="$28,000 per year", tuition="Covered",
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
                    self.assertEqual(data["listings"][0]["stipend"], "$28,000 per year")
                    self.assertEqual(data["listings"][0]["tuition"], "Covered")
                    # every position gets its own page and share picture
                    pid = data["listings"][0]["id"]
                    self.assertTrue(Path(f"p/{pid}/index.html").exists())
                    self.assertTrue(Path(f"p/{pid}/share.png").exists())
                    self.assertIn(f"p/{pid}/", Path("sitemap.xml").read_text())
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


class FacebookPostTest(unittest.TestCase):
    def test_picks_only_new_open_main_positions(self):
        from datetime import date
        from pipeline import facebook
        today = date(2026, 12, 1)
        rows = [
            {"url": "a", "university": "University of Maine", "state": "Maine", "title": "A", "first_seen": "2026-12-01", "deadline": "2027-01-15", "category": "main"},
            {"url": "b", "university": "University of Maine", "state": "Maine", "title": "B", "first_seen": "2026-12-01", "deadline": "2026-11-01", "category": "main"},
            {"url": "c", "university": "University of Maine", "state": "Maine", "title": "C", "first_seen": "2026-12-01", "category": "possible"},
            {"url": "d", "university": "University of Maine", "state": "Maine", "title": "D", "first_seen": "2026-10-01", "category": "main"},
            {"url": "e", "university": "University of Maine", "state": "Maine", "title": "E", "first_seen": "2026-11-30", "category": "main"},
        ]
        got = [x["url"] for x in facebook.pick_new(rows, {"e"}, today)]
        self.assertEqual(got, ["a"])
        msg = facebook.compose([rows[0]], 50, today=today)
        self.assertIn("1 new MS & PhD assistantship this morning", msg)
        self.assertIn("Apply by Jan 15", msg)
        self.assertIn(facebook.SITE_URL, msg)

    def test_picture_is_drawn(self):
        import tempfile
        from datetime import date
        from pathlib import Path
        from pipeline import fbimage
        long = "A very long position title " * 6
        rows = [{"title": long, "degree": "MS or PhD", "field": "Forestry & Forest Ecology",
                 "university": "University of Somewhere Very Long Name", "state": "Maine",
                 "deadline": "2027-01-15", "funding_status": "Funded"}] * 3
        with tempfile.TemporaryDirectory() as tmp:
            out = fbimage.make_image(rows, 12, 140, date(2026, 12, 1), False, Path(tmp) / "p.png")
            self.assertTrue(out.exists() and out.stat().st_size > 10000)
