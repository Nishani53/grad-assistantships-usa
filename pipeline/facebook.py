"""Post a short daily summary of new positions to a Facebook Page.

Runs after the daily update. Needs two GitHub repository secrets:
  FB_PAGE_ID     the numeric ID of the Facebook Page
  FB_PAGE_TOKEN  a Page access token with the pages_manage_posts permission
If either is missing, it does nothing.

    python -m pipeline.facebook            # post (if there is anything new)
    python -m pipeline.facebook --preview  # only print the post, never send it
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

DATA = Path(__file__).resolve().parent.parent / "data"
LISTINGS = DATA / "listings.json"
POSTED = DATA / "facebook.json"
IMAGE = DATA.parent / "fb-post.png"  # not saved in the repo

SITE_URL = "https://nareshkhanal.com.np/grad-assistantships-usa/"
GRAPH = "https://graph.facebook.com/" + os.environ.get("FB_GRAPH_VERSION", "v26.0")
MAX_ITEMS = 8           # positions written out in full; the rest become "+N more"
NEW_WITHIN_DAYS = 3     # only positions first found in the last few days


def load(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def pick_new(listings: list[dict], posted: set[str], today: date) -> list[dict]:
    """Open, main-category positions found recently that were never posted."""
    from .fbspotlight import has_place
    since = (today - timedelta(days=NEW_WITHIN_DAYS)).isoformat()
    out = []
    for x in listings:
        if not has_place(x):
            continue
        if x.get("category", "main") != "main":
            continue
        if x.get("deadline") and x["deadline"] < today.isoformat():
            continue
        if x.get("first_seen", "") < since or x.get("url") in posted:
            continue
        out.append(x)
    # soonest deadline first, positions without a deadline last
    out.sort(key=lambda x: (x.get("deadline") or "9999", x.get("title", "")))
    return out


FIELD_EMOJI = {
    "Forestry & Forest Ecology": "🌲", "Wildlife & Fisheries": "🦌", "Ecology & Conservation": "🌿",
    "Agronomy & Crop Science": "🌾", "Soil Science": "🪱", "Plant Science, Breeding & Genetics": "🌱",
    "Plant Pathology, Entomology & Weed Science": "🐞", "Horticulture": "🍎",
    "Animal, Dairy & Poultry Science": "🐄", "Food Science & Nutrition": "🥕",
    "Water, Hydrology & Watersheds": "💧", "Remote Sensing, GIS & Data Science": "🛰️",
    "Climate, Carbon & Environmental Science": "🌍", "Agricultural & Resource Economics, Policy": "📈",
    "Rangeland & Grassland Science": "🐂", "Agricultural & Biological Engineering": "⚙️",
}
FIELD_TAG = {
    "Forestry & Forest Ecology": "#Forestry", "Wildlife & Fisheries": "#Wildlife",
    "Ecology & Conservation": "#Conservation", "Agronomy & Crop Science": "#Agronomy",
    "Soil Science": "#SoilScience", "Plant Science, Breeding & Genetics": "#PlantScience",
    "Plant Pathology, Entomology & Weed Science": "#PlantPathology", "Horticulture": "#Horticulture",
    "Animal, Dairy & Poultry Science": "#AnimalScience", "Food Science & Nutrition": "#FoodScience",
    "Water, Hydrology & Watersheds": "#Hydrology", "Remote Sensing, GIS & Data Science": "#RemoteSensing",
    "Climate, Carbon & Environmental Science": "#ClimateScience",
    "Agricultural & Resource Economics, Policy": "#AgEcon", "Rangeland & Grassland Science": "#Rangeland",
    "Agricultural & Biological Engineering": "#AgEngineering",
}
CA_PROVINCES = {"Alberta", "British Columbia", "Manitoba", "New Brunswick", "Newfoundland and Labrador",
                "Nova Scotia", "Ontario", "Prince Edward Island", "Quebec", "Québec", "Saskatchewan",
                "Northwest Territories", "Nunavut", "Yukon"}
CLOSING_SOON_DAYS = 14


def nice_date(iso: str) -> str:
    try:
        d = date.fromisoformat(iso)
    except ValueError:
        return iso
    return f"{d.strftime('%b')} {d.day}"


def flag(x: dict) -> str:
    if x.get("country") == "Canada" or x.get("state") in CA_PROVINCES:
        return "🇨🇦"
    return "🇺🇸" if x.get("state") else ""


def short_degree(d: str) -> str:
    return {"Graduate (unspecified)": "Graduate", "MS or PhD": "MS or PhD"}.get(d or "", d or "Graduate")


def item_text(x: dict) -> str:
    emoji = FIELD_EMOJI.get(x.get("field", ""), "🎓")
    field = x.get("field") if x.get("field") and x.get("field") != "Other related field" else ""
    head = f"{emoji} {short_degree(x.get('degree'))}" + (f" in {field}" if field else "")
    where = ", ".join(p for p in [x.get("university"), x.get("state")] if p)
    if x.get("deadline"):
        when = "⏰ Apply by " + nice_date(x["deadline"])
    else:
        when = "⏰ Open until filled, apply soon"
    if x.get("funding_status") == "Funded":
        when += " · 💰 Funded"
    lines = [head, x.get("title", "").strip()]
    if where:
        lines.append(f"📍 {where} {flag(x)}".rstrip())
    lines.append(when)
    return "\n".join(lines)


def summary_line(new: list[dict]) -> str:
    deg = {}
    for x in new:
        k = short_degree(x.get("degree"))
        deg[k] = deg.get(k, 0) + 1
    order = ["PhD", "MS", "MS or PhD", "Graduate"]
    parts = [f"{deg[k]} {k}" for k in order if deg.get(k)]
    ca = sum(1 for x in new if flag(x) == "🇨🇦")
    us = sum(1 for x in new if flag(x) == "🇺🇸")
    where = " · ".join(p for p in [f"🇺🇸 {us}" if us else "", f"🇨🇦 {ca}" if ca else ""] if p)
    return " · ".join(parts) + (f"   |   {where}" if where else "")


def hashtags(new: list[dict]) -> str:
    seen = []
    for x in new:
        t = FIELD_TAG.get(x.get("field", ""))
        if t and t not in seen:
            seen.append(t)
    return " ".join(["#GradSchool", "#Assistantship", "#PhD"] + seen[:5])


def featured(new: list[dict]) -> list[dict]:
    """The positions shown on the picture: funded ones with the soonest deadline first."""
    return sorted(new, key=lambda x: (x.get("funding_status") != "Funded", x.get("deadline") or "9999"))


def compose(new: list[dict], total_open: int, first: bool = False, today: date | None = None) -> str:
    today = today or date.today()
    n = len(new)
    plural = "s" if n != 1 else ""
    if first:
        head = f"🌲 {n} open MS & PhD assistantship{plural} in forestry, agriculture and natural resources, right now."
    else:
        head = f"🌲 {n} new MS & PhD assistantship{plural} this morning!"
    parts = [head, "📊 " + summary_line(new)]

    soon_cut = (today + timedelta(days=CLOSING_SOON_DAYS)).isoformat()
    shown = new[:MAX_ITEMS]
    soon = [x for x in shown if x.get("deadline") and x["deadline"] <= soon_cut]
    later = [x for x in shown if x not in soon]
    if soon:
        parts.append("⏳ CLOSING SOON")
        parts += [item_text(x) for x in soon]
    if later:
        parts.append("✨ MORE NEW POSITIONS" if soon else "✨ NEW POSITIONS")
        parts += [item_text(x) for x in later]
    if n > MAX_ITEMS:
        parts.append(f"➕ {n - MAX_ITEMS} more on the website.")
    parts.append(f"👉 Full details and apply links, plus all {total_open} open positions you can filter "
                 f"by field, state and degree:\n{SITE_URL}")
    parts.append("🔁 Know someone applying to grad school? Tag them or share this post.")
    parts.append(hashtags(new))
    return "\n\n".join(parts)


def _check(r: requests.Response) -> str:
    try:
        body = r.json()
    except ValueError:
        body = {}
    pid = body.get("post_id") or body.get("id")
    if r.status_code != 200 or not pid:
        err = body.get("error", {}) if isinstance(body, dict) else {}
        # never print the token; Meta's error text does not contain it
        raise RuntimeError(f"Facebook said {r.status_code}: {err.get('message') or r.text[:300]}")
    return pid


def post(page_id: str, token: str, message: str, image: Path | None = None) -> str:
    if image and image.exists():
        try:
            with image.open("rb") as fh:
                r = requests.post(f"{GRAPH}/{page_id}/photos",
                                  data={"message": message, "access_token": token},
                                  files={"source": ("post.png", fh, "image/png")}, timeout=120)
            return _check(r)
        except Exception as e:
            print(f"Facebook: photo post failed ({e}); posting text only.", file=sys.stderr)
    r = requests.post(f"{GRAPH}/{page_id}/feed",
                      data={"message": message, "link": SITE_URL, "access_token": token}, timeout=60)
    return _check(r)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", action="store_true", help="print the post without sending it")
    args = ap.parse_args(argv)

    today = datetime.now(ZoneInfo("America/New_York")).date()
    data = load(LISTINGS, {})
    listings = data.get("listings", [])
    record = load(POSTED, {"posted": [], "history": []})
    posted = set(record.get("posted", []))

    new = pick_new(listings, posted, today)
    page_id, token = os.environ.get("FB_PAGE_ID", "").strip(), os.environ.get("FB_PAGE_TOKEN", "").strip()
    if not new:
        # no summary today, but older still-open positions still get their spotlight posts
        print("Facebook: nothing new today, so no summary post.")
        live = bool(page_id and token) and not args.preview
        changed = _spotlights(new, listings, record, today, page_id, token, preview=not live)
        changed = _story(new, listings, record, today, page_id, token, preview=not live) or changed
        if changed and live:
            POSTED.write_text(json.dumps(record, indent=1, ensure_ascii=False), encoding="utf-8")
        return 0
    first = not record.get("history")
    total = data.get("count", len(listings))
    message = compose(new, total, first=first, today=today)
    image = None
    try:
        from .fbimage import make_image
        image = make_image(featured(new), len(new), total, today, first, IMAGE, MAX_ITEMS)
    except Exception as e:  # a picture problem should never stop the post
        print(f"Facebook: could not draw the picture ({e}); posting text only.", file=sys.stderr)

    if args.preview or not (page_id and token):
        if not args.preview:
            print("Facebook: FB_PAGE_ID or FB_PAGE_TOKEN is not set, so nothing was posted. Preview:\n")
        print(message)
        if image:
            print(f"\nPicture saved to {image}")
        _spotlights(new, listings, record, today, page_id, token, preview=True)
        _story(new, listings, record, today, page_id, token, preview=True)
        return 0

    try:
        post_id = post(page_id, token, message, image)
    except Exception as e:  # report, but never break the daily update
        print(f"Facebook: post failed. {e}", file=sys.stderr)
        return 1

    # remember every position in the post (also the "+N more"), keep the list from growing forever
    keep = {x["url"] for x in listings}
    record["posted"] = sorted((posted & keep) | {x["url"] for x in new})
    record["history"] = ([{"date": today.isoformat(), "positions": len(new), "post_id": post_id}]
                         + record.get("history", []))[:60]
    POSTED.write_text(json.dumps(record, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"Facebook: posted {len(new)} positions (post {post_id}).")

    # a few of today's best positions also get a post of their own, later in the day
    changed = _spotlights(new, listings, record, today, page_id, token)
    # and one story a day, for people who watch stories rather than scroll the feed
    changed = _story(new, listings, record, today, page_id, token) or changed
    if changed:
        POSTED.write_text(json.dumps(record, indent=1, ensure_ascii=False), encoding="utf-8")
    return 0


def _spotlights(new: list[dict], listings: list[dict], record: dict, today: date, page_id: str, token: str,
                preview: bool = False) -> bool:
    """Single-position posts (pipeline/fbspotlight.py). Never raises: the summary is already done."""
    try:
        from . import fbspotlight
        return bool(fbspotlight.run(new, record, today, GRAPH, page_id, token, preview=preview, older=listings))
    except Exception as e:  # noqa: BLE001
        print(f"Facebook spotlight: skipped ({e}).", file=sys.stderr)
        return False


def _story(new: list[dict], listings: list[dict], record: dict, today: date, page_id: str, token: str,
           preview: bool = False) -> bool:
    """The daily story (pipeline/fbstory.py). Never raises: the posts are already done."""
    try:
        from . import fbstory
        return fbstory.run(new, listings, record, today, GRAPH, page_id, token, preview=preview)
    except Exception as e:  # noqa: BLE001
        print(f"Facebook story: skipped ({e}).", file=sys.stderr)
        return False


if __name__ == "__main__":
    sys.exit(main())
