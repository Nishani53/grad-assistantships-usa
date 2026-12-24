"""Spotlight posts: besides the daily summary, give a few of the day's best new positions a Facebook post of
their own, scheduled for good times of day.

Each spotlight is a photo post: the position's share picture (p/<id>/share.png) with a short text and a link to
its page on the website. Photo posts are used instead of link posts because Facebook reads a link the moment a
post is created, and the position page only goes online a minute after this step, when the daily commit is saved.

Called from pipeline/facebook.py right after the summary is posted. A problem here never affects the summary.
"""
from __future__ import annotations

import re
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

import requests

from . import present

# ---- settings (change these to adjust the spotlights) ----
SPOTLIGHTS_PER_DAY = 2          # how many single-position posts per day (0 switches them off)
MIN_DAYS_TO_DEADLINE = 7        # don't spotlight positions that close within a week
# When there aren't enough new positions, older still-open ones fill the gap ("Still open" posts).
REMINDER_SOON_DAYS = 45         # older positions closing within this many days are preferred (a timely nudge)
ROLLING_MAX_AGE_DAYS = 30       # older positions with no deadline only if found within this many days
REPEAT_GAP_DAYS = 14            # same university + field not spotlighted again within this many days
                                # (also catches one lab's ad listed twice under different links)
# Times (UTC) the spotlights go out; the next upcoming ones are used.
#   01:00 UTC = about 8 pm US Eastern (6:45 am in Nepal)
#   14:15 UTC = about 8 pm in Nepal   (9:15 am US Eastern)
#   20:30 UTC = about 3:30 pm US Eastern (2:15 am in Nepal; used only when 3 per day)
SLOTS_UTC = ["01:00", "14:15", "20:30"]
MIN_LEAD = timedelta(hours=1)      # at least an hour after the summary post (Facebook itself needs 10+ minutes)

PAGES = Path(__file__).resolve().parent.parent / "p"
SITE_URL = "https://nareshkhanal.com.np/grad-assistantships-usa/"


def score(x: dict) -> int:
    """Higher = more useful to most followers."""
    s = 0
    if x.get("stipend"):
        s += 3
    if x.get("funding_status") in ("Funded", "Partially funded") or x.get("funding"):
        s += 2
    if x.get("tuition") == "Covered":
        s += 1
    if x.get("international") == "Open to international applicants":
        s += 2
    if x.get("international") == "US citizens / permanent residents only":
        s -= 2
    if x.get("deadline"):
        s += 1
    if x.get("summary"):
        s += 1
    if x.get("field") == "Other related field":
        s -= 1
    return s


def citizens_only(x: dict) -> bool:
    """Most followers are international students, so US-citizen-only positions are left out of
    spotlights, stories and reels (they stay on the website and in the daily roundup)."""
    return x.get("international") == "US citizens / permanent residents only"


# never posted: no university named, or a foreign one that got a state by mistake (add names here if one slips through)
NOT_POSTED = re.compile(r"^\s*$|^see posting$|^university$|politecnico", re.I)


def has_place(x: dict) -> bool:
    """A real US or Canadian posting names its state or province. The few without one are nearly always in
    another country (wrongly labelled by the checker), so they are never posted anywhere."""
    return bool((x.get("state") or "").strip()) and not NOT_POSTED.search(x.get("university") or "")


def _pair(x: dict) -> tuple[str, str]:
    return ((x.get("university") or "").strip().lower(), x.get("field") or "")


def _usable(x: dict, today: date, already: set[str]) -> bool:
    cut = (today + timedelta(days=MIN_DAYS_TO_DEADLINE)).isoformat()
    return bool(x.get("id")) and x.get("url") not in already and x.get("category", "main") == "main" \
        and has_place(x) and not citizens_only(x) and (not x.get("deadline") or x["deadline"] >= cut)


def reminder_score(x: dict, today: date) -> int:
    s = score(x)
    if x.get("deadline") and x["deadline"] <= (today + timedelta(days=REMINDER_SOON_DAYS)).isoformat():
        s += 2      # closing in the next few weeks: the most useful reminder
    return s


def pick(new: list[dict], today: date, n: int = SPOTLIGHTS_PER_DAY, already: set[str] | None = None,
         older: list[dict] | None = None, recent: set[tuple[str, str]] | None = None) -> list[dict]:
    """The n best positions, each from a different field and university. Today's new positions come first;
    if there aren't enough, older still-open positions (from `older`) fill the remaining spots."""
    already = already or set()
    if n <= 0:
        return []
    new_ids = {x.get("id") for x in new}
    fresh = [x for x in new if _usable(x, today, already)]
    fresh.sort(key=lambda x: (-score(x), x.get("deadline") or "9999", x.get("title", "")))
    oldest_rolling = (today - timedelta(days=ROLLING_MAX_AGE_DAYS)).isoformat()
    old = [x for x in (older or []) if x.get("id") not in new_ids and _usable(x, today, already)
           and (x.get("deadline") or (x.get("first_seen") or "") >= oldest_rolling)]
    old.sort(key=lambda x: (-reminder_score(x, today), x.get("deadline") or "9999", x.get("title", "")))
    chosen, fields, unis = [], set(), set()
    recent = recent or set()
    for x in fresh + old:
        if _pair(x) in recent:
            continue
        if x.get("field") in fields or (x.get("university") or "").lower() in unis:
            continue
        chosen.append(x)
        fields.add(x.get("field"))
        unis.add((x.get("university") or "").lower())
        if len(chosen) == n:
            break
    return chosen


def compose(x: dict, still_open: bool = False, today: date | None = None) -> str:
    """Post text. still_open=True for an older position shown again on a quiet day."""
    today = today or date.today()
    from .facebook import FIELD_EMOJI, FIELD_TAG, flag, nice_date, short_degree
    emoji = FIELD_EMOJI.get(x.get("field", ""), "🎓")
    degree = short_degree(x.get("degree"))
    head = f"⏳ Still open: {degree} position" if still_open else f"{emoji} {degree} opening"
    lines = [f"{head}: {x.get('title', '').strip()}"]
    where = ", ".join(p for p in [x.get("university"), x.get("state")] if p)
    if where:
        lines.append(f"📍 {where} {flag(x)}".rstrip())
    fund, _ = present.funding_message(x)
    if fund != "Funding not mentioned":
        lines.append(f"💰 {fund if len(fund) <= 90 else 'Funded'}")
    elig, _ = present.eligibility_message(x)
    if elig != "Not stated":
        lines.append(f"🌍 {elig}")
    if x.get("deadline"):
        d = date.fromisoformat(x["deadline"])
        shown = nice_date(x["deadline"]) + (f", {d.year}" if d.year != today.year else "")
        lines.append(f"🗓 Apply by {shown}")
    else:
        lines.append("🗓 Open until filled, apply soon")
    parts = ["\n".join(lines)]
    if x.get("summary"):
        s = x["summary"].strip()
        parts.append(s if len(s) <= 280 else s[:277].rsplit(" ", 1)[0] + "…")
    parts.append(f"👉 Details and how to apply:\n{SITE_URL}p/{x['id']}/")
    parts.append("There's still time to apply. Know someone who'd be perfect for this? Tag them below 👇"
                 if still_open else "Know someone who'd be perfect for this? Tag them below 👇")
    tags = ["#GradSchool", "#FundedPhD" if degree in ("PhD", "MS or PhD") else "#GradAssistantship"]
    if FIELD_TAG.get(x.get("field", "")):
        tags.append(FIELD_TAG[x["field"]])
    tags.append("#StudyInCanada" if flag(x) == "🇨🇦" else "#StudyInUSA")
    parts.append(" ".join(tags))
    return "\n\n".join(parts)


def schedule_times(now: datetime, n: int, taken: set[str] | None = None) -> list[datetime]:
    """The next n free slot times at least MIN_LEAD after now, in time order. With 2 per day only the first
    two slots are used. Slots already holding an earlier spotlight (`taken`, ISO strings) are skipped, so
    two posts never go out at the same moment."""
    taken = taken or set()
    slots = SLOTS_UTC if n >= 3 else SLOTS_UTC[:2]
    out, day = [], now.date()
    while len(out) < n:
        for s in slots:
            hh, mm = map(int, s.split(":"))
            t = datetime.combine(day, time(hh, mm), tzinfo=timezone.utc)
            if t >= now + MIN_LEAD and t.isoformat() not in taken and t not in out:
                out.append(t)
        day += timedelta(days=1)
    return sorted(out)[:n]


def picture(x: dict) -> bytes:
    f = PAGES / x["id"] / "share.png"
    if f.exists():
        return f.read_bytes()
    from .pages import share_picture
    return share_picture(x)


def send(graph: str, page_id: str, token: str, message: str, image: bytes, when: datetime | None) -> str:
    """Photo post, scheduled for `when`. If Facebook refuses the schedule, post right away instead."""
    from .facebook import _check
    data = {"message": message, "access_token": token}
    if when is not None:
        data.update(published="false", scheduled_publish_time=str(int(when.timestamp())))
    r = requests.post(f"{graph}/{page_id}/photos", data=data,
                      files={"source": ("position.png", image, "image/png")}, timeout=120)
    try:
        return _check(r)
    except RuntimeError as e:
        if when is None:
            raise
        print(f"Facebook spotlight: scheduling refused ({e}); posting now instead.", file=sys.stderr)
        return send(graph, page_id, token, message, image, None)


def run(new: list[dict], record: dict, today: date, graph: str, page_id: str, token: str,
        preview: bool = False, now: datetime | None = None, older: list[dict] | None = None) -> list[dict]:
    """Post (or preview) today's spotlights. Updates record["spotlight"]. Returns what was done."""
    done_urls = {s.get("url") for s in record.get("spotlight", [])}
    since = (today - timedelta(days=REPEAT_GAP_DAYS)).isoformat()
    recent = {(s.get("university", ""), s.get("field", "")) for s in record.get("spotlight", [])
              if (s.get("date") or "") >= since}
    chosen = pick(new, today, already=done_urls, older=older, recent=recent)
    if not chosen:
        print("Facebook spotlight: none today (no open position left that hasn't had one).")
        return []
    new_ids = {x.get("id") for x in new}
    taken = {s.get("scheduled_for") for s in record.get("spotlight", [])}
    times = schedule_times(now or datetime.now(timezone.utc), len(chosen), taken)
    results = []
    for x, when in zip(chosen, times):
        text = compose(x, still_open=x.get("id") not in new_ids, today=today)
        if preview:
            print(f"\n--- spotlight for {when:%Y-%m-%d %H:%M} UTC ---\n{text}")
            results.append({"url": x["url"], "id": x["id"], "scheduled_for": when.isoformat(), "post_id": "preview"})
            continue
        try:
            pid = send(graph, page_id, token, text, picture(x), when)
        except Exception as e:  # noqa: BLE001  one failed spotlight never stops the rest
            print(f"Facebook spotlight: failed for '{x.get('title', '')[:60]}': {e}", file=sys.stderr)
            continue
        uni, field = _pair(x)
        results.append({"date": today.isoformat(), "url": x["url"], "id": x["id"], "university": uni,
                        "field": field, "scheduled_for": when.isoformat(), "post_id": pid})
        print(f"Facebook spotlight: '{x.get('title', '')[:60]}' scheduled for {when:%Y-%m-%d %H:%M} UTC.")
    if not preview:
        record["spotlight"] = (results + record.get("spotlight", []))[:400]
    return results
