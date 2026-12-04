"""AI checker using the Google Gemini API (free tier).

The AI reads the text of one web page and returns every specific, currently
open MS/PhD/graduate position it describes, as structured JSON. It returns an
empty list for anything else (program pages, faculty jobs, news, expired
posts...).

Needs the GEMINI_API_KEY environment variable. Optional: GEMINI_MODEL to force
a model name. Without a key the pipeline falls back to rules.py.
"""
from __future__ import annotations

import base64
import json
import os
import re
import time
from datetime import date

import requests

from . import config

API = "https://generativelanguage.googleapis.com/v1beta"
MAX_PAGE_CHARS = 30000
PROMPT_VERSION = 4  # raise this when PROMPT changes, so published pages are checked again


class QuotaExhausted(Exception):
    """Raised when Gemini says the daily/minute quota is used up."""


POSITION_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "title": {"type": "STRING", "description": "Short title of the position, as advertised."},
        "university": {"type": "STRING", "description": "University or institution where the student will enroll."},
        "department": {"type": "STRING"},
        "advisor": {"type": "STRING", "description": "Supervising professor(s), if named."},
        "city": {"type": "STRING"},
        "state": {"type": "STRING", "description": "Full US state or Canadian province name, e.g. 'Maine' or 'Ontario'."},
        "country": {"type": "STRING", "enum": ["United States", "Canada"]},
        "degree": {"type": "STRING", "enum": ["MS", "PhD", "MS or PhD", "Graduate (unspecified)"]},
        "field": {"type": "STRING", "enum": config.FIELDS},
        "topics": {"type": "ARRAY", "items": {"type": "STRING"}, "description": "2-5 short research keywords."},
        "funding_status": {"type": "STRING", "enum": ["Funded", "Partially funded", "Not stated", "Unfunded"]},
        "funding": {"type": "STRING", "description": "Stipend/tuition details exactly as stated, or empty."},
        "stipend": {"type": "STRING", "description": "Stipend or salary amount with its period, copied from the page, "
                    "e.g. '$28,000 per year' or '$2,400/month'. Empty if the page gives no amount."},
        "tuition": {"type": "STRING", "enum": ["Covered", "Partly covered", "Not stated"],
                    "description": "Whether tuition is waived/paid for the student."},
        "deadline": {"type": "STRING", "description": "Application deadline as YYYY-MM-DD, or empty if none/rolling."},
        "deadline_note": {"type": "STRING", "description": "e.g. 'Open until filled', 'Review begins Jan 15'."},
        "start_term": {"type": "STRING", "description": "e.g. 'Fall 2027'."},
        "international": {"type": "STRING", "enum": [
            "Open to international applicants", "US citizens / permanent residents only", "Not stated"]},
        "how_to_apply": {"type": "STRING", "description": "One sentence: what to send and to whom (no email addresses)."},
        "summary": {"type": "STRING", "description": "Two plain sentences in your own words describing the project."},
        "relevance": {"type": "STRING", "enum": [
            "Clearly agriculture, forestry or natural resources", "Related environmental or life science",
            "Possibly related", "Not related"]},
        "confidence": {"type": "NUMBER", "description": "0-1: how sure you are this is a real, unfilled, US graduate position."},
    },
    "required": ["title", "university", "state", "country", "degree", "field", "funding_status", "deadline",
                 "international", "summary", "relevance", "confidence"],
}
RESPONSE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "page_type": {"type": "STRING", "enum": [
            "graduate position posting", "list of several positions", "general program or funding page",
            "faculty/postdoc/staff job", "non-graduate job or internship", "news or other", "page unreadable"]},
        "positions": {"type": "ARRAY", "items": POSITION_SCHEMA},
        "reason": {"type": "STRING", "description": "One short sentence explaining the decision."},
    },
    "required": ["page_type", "positions", "reason"],
}

PROMPT = """You check web pages for a free website that lists graduate student positions for students worldwide.
Today's date is {today}.

INCLUDE a position only if ALL are true:
1. It recruits a specific student for an MS, PhD or other graduate degree (a lab/project/advisor is seeking a student). Graduate research/teaching assistantships and graduate fellowships tied to a project count.
2. The student would enroll at a university or institution in the United States (including Puerto Rico) or Canada.
3. The research has some connection to agriculture, forestry, natural resources, ecology, wildlife, fisheries, soils, water, plants, crops, livestock, food, the environment or climate (including GIS, remote sensing, data science, economics, policy or engineering applied to them). Rate this in "relevance":
   - "Clearly agriculture, forestry or natural resources": the project is squarely about these subjects.
   - "Related environmental or life science": ecology, environmental science, hydrology, climate, conservation and similar.
   - "Possibly related": a real but partial link, e.g. microbiology or biotechnology with plant/soil/animal applications, environmental engineering, AI or data science with an environmental or agricultural use, animal health, rural sociology.
   - "Not related": no link at all, e.g. cancer, human medicine, neuroscience, journalism, pure computer science or mechanical engineering. Still return the position, rated "Not related".
4. It is not filled or closed: the page does not say the position is filled, closed or no longer accepting applications. A deadline that passed recently is OK (labs often accept late applicants), but exclude it if the deadline was more than {keep_days} days before today. If no deadline is given, include it.

Positions in countries other than the US and Canada must be excluded.
EXCLUDE: general graduate program/admissions/funding pages that do not describe a specific project or opening; research grants, travel awards and scholarships that are not a position recruiting a student; faculty, postdoc, technician, staff, internship, undergraduate or seasonal jobs; positions outside the US; news stories; filled or closed positions.

FUNDING AND ELIGIBILITY (students rely on these, so read the whole page for them):
- "stipend": copy the amount and period exactly as written (e.g. "$28,000 per year", "$2,350 per month", "competitive stipend of $32,000"). If the page gives no amount, leave it empty. Never estimate.
- "tuition": "Covered" if the page says tuition is waived, remitted or paid; "Partly covered" if only part is; otherwise "Not stated".
- "international": "Open to international applicants" if the page welcomes international students, mentions visa sponsorship, F-1/J-1 or English tests such as TOEFL, IELTS or Duolingo for applicants; "US citizens / permanent residents only" if it requires US (or Canadian) citizenship, permanent residency, or eligibility for federal security clearance; otherwise "Not stated".

If a page lists several separate openings, return each one. If nothing qualifies, return an empty positions list.
Write the summary in your own words. Never invent details: leave a field empty if the page does not say it.
Dates: convert to YYYY-MM-DD. If only "review begins <date>", use that date as the deadline.

PAGE URL: {url}
PAGE TITLE: {title}
PAGE TEXT:
{text}
"""


class Gemini:
    def __init__(self, api_key: str | None = None, model: str | None = None):
        self.key = api_key or os.environ.get("GEMINI_API_KEY", "").strip()
        self.model = model or os.environ.get("GEMINI_MODEL", "").strip()
        self.calls = 0
        self._last = 0.0
        self.session = requests.Session()

    @property
    def available(self) -> bool:
        return bool(self.key)

    def _headers(self):
        return {"x-goog-api-key": self.key, "Content-Type": "application/json"}

    def pick_model(self) -> str:
        """Choose the newest free-tier-friendly 'flash-lite' model the key can use."""
        if self.model:
            return self.model
        r = self.session.get(f"{API}/models?pageSize=200", headers=self._headers(), timeout=30)
        r.raise_for_status()
        names = [m["name"].split("/", 1)[1] for m in r.json().get("models", [])
                 if "generateContent" in m.get("supportedGenerationMethods", [])]

        def rank(name: str):
            version = [int(x) for x in re.findall(r"\d+", name.split("-flash")[0])] or [0]
            stable = not re.search(r"preview|exp|latest", name)
            return (version, stable)

        for family in ("flash-lite", "flash"):
            pool = [n for n in names if f"gemini" in n and family in n and "image" not in n
                    and "tts" not in n and "live" not in n and "audio" not in n
                    and (family != "flash" or "lite" not in n)]
            if pool:
                self.model = max(pool, key=rank)
                print(f"[AI] Using Gemini model: {self.model}")
                return self.model
        raise RuntimeError("No Gemini text model available for this key")

    def _throttle(self):
        gap = 60.0 / max(1, config.AI_REQUESTS_PER_MINUTE)
        wait = gap - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        self._last = time.monotonic()

    def check_page(self, url: str, title: str, text: str, today: date,
                   images: list[tuple[str, bytes]] | None = None) -> dict:
        """Return {'page_type', 'positions', 'reason'} for one page.

        images: optional (mime_type, bytes) pictures sent in the SAME request (used for pasted
        posts whose flyer or screenshot holds the details). Still one request, one quota unit.
        """
        model = self.pick_model()
        prompt = PROMPT.format(today=today.isoformat(), keep_days=config.KEEP_AFTER_DEADLINE_DAYS, url=url, title=title[:300], text=text[:MAX_PAGE_CHARS])
        parts = [{"text": prompt}]
        for mime, data in (images or [])[:4]:
            parts.append({"inline_data": {"mime_type": mime, "data": base64.b64encode(data).decode("ascii")}})
        if images:
            parts.append({"text": "The pictures above belong to this posting (flyer or screenshot). "
                                  "Read them as part of the page text."})
        body = {
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {
                "temperature": 0.1,
                "responseMimeType": "application/json",
                "responseSchema": RESPONSE_SCHEMA,
            },
        }
        for attempt in range(3):
            self._throttle()
            try:
                r = self.session.post(f"{API}/models/{model}:generateContent", headers=self._headers(),
                                      json=body, timeout=90)
            except requests.RequestException as exc:
                if attempt == 2:
                    raise
                print(f"[AI] network problem, retrying: {str(exc)[:80]}")
                time.sleep(5)
                continue
            self.calls += 1
            if r.status_code == 429:
                detail = r.text[:400]
                if "PerDay" in detail or "per day" in detail.lower() or attempt == 2:
                    raise QuotaExhausted(detail)
                time.sleep(30)  # per-minute limit: wait and retry
                continue
            if r.status_code >= 500 and attempt < 2:
                time.sleep(10)
                continue
            r.raise_for_status()
            return parse_response(r.json())
        raise QuotaExhausted("repeated rate limiting")


def parse_response(payload: dict) -> dict:
    """Pull the JSON answer out of a Gemini response; tolerate small oddities."""
    try:
        parts = payload["candidates"][0]["content"]["parts"]
        raw = "".join(p.get("text", "") for p in parts)
    except (KeyError, IndexError, TypeError):
        return {"page_type": "page unreadable", "positions": [], "reason": "empty AI response"}
    raw = raw.strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?|```$", "", raw, flags=re.M).strip()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return {"page_type": "page unreadable", "positions": [], "reason": "AI returned invalid JSON"}
    if not isinstance(data, dict):
        return {"page_type": "page unreadable", "positions": [], "reason": "AI returned unexpected JSON"}
    positions = [p for p in data.get("positions") or [] if isinstance(p, dict)]
    return {"page_type": str(data.get("page_type", "")), "positions": positions,
            "reason": str(data.get("reason", ""))[:300]}
