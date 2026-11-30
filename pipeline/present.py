"""Plain-language wording shared by the position pages and their share pictures.

The website's JavaScript (assets/app.js) uses the same wording, so a student reads the
same message on the list and on a position's own page. Change both together.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

FIELDS_FILE = Path(__file__).resolve().parent.parent / "assets" / "fields.json"
_FIELDS = json.loads(FIELDS_FILE.read_text(encoding="utf-8"))
ICONS = _FIELDS["icons"]
FIELD_STYLE = _FIELDS["fields"]
DEFAULT_STYLE = FIELD_STYLE["Other related field"]


def field_style(field: str) -> dict:
    return FIELD_STYLE.get(field or "", DEFAULT_STYLE)


def degree_label(d: str) -> str:
    return {"Graduate (unspecified)": "Graduate", "MS or PhD": "MS or PhD"}.get(d or "", d or "Graduate")


def place(x: dict) -> str:
    return ", ".join(p for p in [x.get("city"), x.get("state")] if p)


def nice_date(iso: str, with_year: bool = True) -> str:
    d = date.fromisoformat(iso)
    return f"{d.strftime('%B')} {d.day}, {d.year}" if with_year else f"{d.strftime('%b')} {d.day}"


def deadline_info(x: dict, today: date) -> dict:
    """{'label': text for the date, 'left': days left or None, 'status': open|soon|today|past|rolling}"""
    if not x.get("deadline"):
        note = x.get("deadline_note") or ""
        rolling = "until filled" in note.lower() or "rolling" in note.lower()
        return {"label": "Open until filled" if rolling else "No deadline given", "left": None, "status": "rolling",
                "note": note}
    left = (date.fromisoformat(x["deadline"]) - today).days
    status = "past" if left < 0 else "today" if left == 0 else "soon" if left <= 14 else "open"
    return {"label": nice_date(x["deadline"]), "left": left, "status": status, "note": x.get("deadline_note") or ""}


def days_left_text(info: dict) -> str:
    left = info["left"]
    if left is None:
        return info["label"]
    if left < 0:
        return "Deadline passed yesterday" if left == -1 else f"Deadline passed {-left} days ago"
    return "Closes today" if left == 0 else "1 day left" if left == 1 else f"{left} days left"


def funding_message(x: dict) -> tuple[str, str]:
    """(headline, detail). Says plainly when the posting gives no amount."""
    stipend, tuition, text = x.get("stipend") or "", x.get("tuition") or "Not stated", x.get("funding") or ""
    status = x.get("funding_status") or "Not stated"
    tuition_txt = {"Covered": "Tuition covered", "Partly covered": "Tuition partly covered"}.get(tuition, "")
    if stipend:
        return (f"Stipend: {stipend}" + (f" · {tuition_txt}" if tuition_txt else ""),
                text if text and text.lower() != stipend.lower() else "")
    if text:
        return (text, tuition_txt)
    if status in ("Funded", "Partially funded"):
        head = "Funded" if status == "Funded" else "Partly funded"
        return (head + (f" · {tuition_txt}" if tuition_txt else ""),
                "The posting doesn't give the amount. Email the advisor to ask.")
    return ("Funding not mentioned", "The posting doesn't mention funding. Email the advisor before you apply.")


def eligibility_message(x: dict) -> tuple[str, str]:
    v = x.get("international") or "Not stated"
    if v == "Open to international applicants":
        return ("International students can apply", "")
    if v == "US citizens / permanent residents only":
        who = "Canadian citizens and permanent residents" if x.get("country") == "Canada" else "US citizens and permanent residents"
        return (f"{who} only", "")
    return ("Not stated", "Ask the advisor whether international students can apply.")
