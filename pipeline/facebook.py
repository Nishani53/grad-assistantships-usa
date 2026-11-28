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

SITE_URL = "https://nishani53.github.io/grad-assistantships-usa/"
GRAPH = "https://graph.facebook.com/" + os.environ.get("FB_GRAPH_VERSION", "v26.0")
MAX_ITEMS = 8           # positions written out in full; the rest become "+N more"
NEW_WITHIN_DAYS = 3     # only positions first found in the last few days
HASHTAGS = "#GradSchool #Assistantship #Forestry #Agriculture #Wildlife #Ecology #PhD #MastersDegree"


def load(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def pick_new(listings: list[dict], posted: set[str], today: date) -> list[dict]:
    """Open, main-category positions found recently that were never posted."""
    since = (today - timedelta(days=NEW_WITHIN_DAYS)).isoformat()
    out = []
    for x in listings:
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


def nice_date(iso: str) -> str:
    try:
        d = date.fromisoformat(iso)
    except ValueError:
        return iso
    return f"{d.strftime('%b')} {d.day}, {d.year}"


def item_text(x: dict) -> str:
    degree = x.get("degree") or ""
    if degree == "Graduate (unspecified)":
        degree = "Graduate"
    head = " · ".join(p for p in [degree, x.get("field")] if p)
    where = ", ".join(p for p in [x.get("university"), x.get("state")] if p)
    extra = []
    if x.get("deadline"):
        extra.append("Deadline " + nice_date(x["deadline"]))
    elif x.get("deadline_note"):
        extra.append(x["deadline_note"][:40])
    else:
        extra.append("Open until filled")
    if x.get("funding_status") == "Funded":
        extra.append("Funded")
    lines = [f"🎓 {head}" if head else "🎓", x.get("title", "").strip()]
    if where:
        lines.append(where)
    lines.append(" · ".join(extra))
    return "\n".join(lines)


def compose(new: list[dict], total_open: int, first: bool = False) -> str:
    n = len(new)
    plural = "s" if n != 1 else ""
    head = (f"🌲 {n} open graduate assistantship{plural} right now, and new ones are added every morning"
            if first else f"🌲 {n} new graduate assistantship{plural}")
    parts = [head, "MS and PhD positions in forestry, agriculture, wildlife, ecology and related fields "
                   "in the US and Canada."]
    parts += [item_text(x) for x in new[:MAX_ITEMS]]
    if n > MAX_ITEMS:
        parts.append(f"…and {n - MAX_ITEMS} more.")
    parts.append(f"See details and apply links, and browse all {total_open} open positions by field, "
                 f"state and degree:\n{SITE_URL}")
    parts.append(HASHTAGS)
    return "\n\n".join(parts)


def post(page_id: str, token: str, message: str) -> str:
    r = requests.post(f"{GRAPH}/{page_id}/feed",
                      data={"message": message, "link": SITE_URL, "access_token": token}, timeout=60)
    body = r.json() if r.headers.get("content-type", "").startswith(("application/json", "text/javascript")) else {}
    if r.status_code != 200 or "id" not in body:
        err = body.get("error", {})
        # never print the token; Meta's error text does not contain it
        raise RuntimeError(f"Facebook said {r.status_code}: {err.get('message') or r.text[:300]}")
    return body["id"]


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
    if not new:
        print("Facebook: nothing new to post today.")
        return 0
    message = compose(new, data.get("count", len(listings)), first=not record.get("history"))

    page_id, token = os.environ.get("FB_PAGE_ID", "").strip(), os.environ.get("FB_PAGE_TOKEN", "").strip()
    if args.preview or not (page_id and token):
        if not args.preview:
            print("Facebook: FB_PAGE_ID or FB_PAGE_TOKEN is not set, so nothing was posted. Preview:\n")
        print(message)
        return 0

    try:
        post_id = post(page_id, token, message)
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
    return 0


if __name__ == "__main__":
    sys.exit(main())
