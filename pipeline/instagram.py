"""Instagram (@fundedgradpositions): posts BOTH trackers, ag/forestry (🌲) and engineering (⚙️).

Each run (.github/workflows/instagram.yml, a few times a day) does whatever is still missing today:
  * feed posts: one 🌲 ag/forestry position and one ⚙️ engineering position a day, one per run, taking turns
    (a tall 4:5 picture drawn for the position, pipeline/igcard.py)
  * one story a day: ag/forestry one day, engineering the next ("new today" or "closing soon")
  * reels: every reel the Facebook robot posted is shared to Instagram too
US-citizen-only positions are left out (same rule as Facebook). Instagram captions can't hold clickable links,
so they say "link in bio". Uses the FB_PAGE_TOKEN secret (it has the Instagram permissions) and the
IG_USER_ID variable. A problem with one part never stops the others.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from . import present
from .fbspotlight import _usable, score

ROOT = Path(__file__).resolve().parent.parent
RECORD = ROOT / "data" / "instagram.json"
FB_RECORD = ROOT / "data" / "reels.json"      # where the Facebook reel robot keeps its record
GRAPH = "https://graph.facebook.com/" + os.environ.get("FB_GRAPH_VERSION", "v26.0")

SITES = {
    "ag": {"badge": "🌲 FORESTRY · AGRICULTURE · NATURAL RESOURCES",
           "url": "https://nareshkhanal.com.np/grad-assistantships-usa/", "local": ROOT / "data" / "listings.json",
           "tags": "#forestry #agriculture #ecology #wildlife #naturalresources"},
    "eng": {"badge": "⚙️ ENGINEERING",
            "url": "https://nareshkhanal.com.np/engineering-assistantships-usa/", "local": None,
            "tags": "#engineering #engineeringstudent #STEM #research"},
}
ORDER = ["ag", "eng"]          # the day's feed posts, in this order
MAX_AGE_DAYS = 21              # feed posts show positions found in the last 3 weeks
STORY_REPEAT_DAYS = 7          # a position shown in a story is not shown again for a week
REEL_MAX_AGE_DAYS = 3          # Facebook reels newer than this are shared to Instagram
COMMON_TAGS = "#gradschool #phd #phdlife #masters #assistantship #fundedphd #studyinusa #internationalstudents"


def today_et() -> date:
    return datetime.now(ZoneInfo("America/New_York")).date()


def load_listings(kind: str) -> list[dict]:
    site = SITES[kind]
    try:
        if site["local"]:
            data = json.loads(Path(site["local"]).read_text(encoding="utf-8"))
        else:
            r = requests.get(site["url"] + "data/listings.json", timeout=30)
            r.raise_for_status()
            data = r.json()
        return [x for x in data.get("listings", []) if isinstance(x, dict) and x.get("id")]
    except (OSError, ValueError, requests.RequestException) as exc:
        print(f"[IG] could not read the {kind} positions: {str(exc)[:120]}")
        return []


# --------------------------------------------------------------------------- choosing
def candidates(listings: list[dict], record: dict, today: date) -> list[dict]:
    """Open positions not yet on Instagram, found before today (so their page and picture are online)."""
    done = set(record.get("posted", []))
    oldest = (today - timedelta(days=MAX_AGE_DAYS)).isoformat()
    pool = [x for x in listings if x["id"] not in done and _usable(x, today, set())
            and oldest <= (x.get("first_seen") or "") < today.isoformat()]
    pool.sort(key=lambda x: (-score(x), x.get("first_seen", "")), reverse=False)
    pool.sort(key=lambda x: x.get("first_seen", ""), reverse=True)     # newest first, best first within a day
    return pool


def picture_url(kind: str, x: dict) -> str:
    return f"{SITES[kind]['url']}p/{x['id']}/share.png"


def online(url: str) -> bool:
    try:
        return requests.head(url, timeout=20, allow_redirects=True).status_code == 200
    except requests.RequestException:
        return False


# --------------------------------------------------------------------------- captions
def caption(kind: str, x: dict, today: date) -> str:
    degree = (x.get("degree") or "Graduate").replace("MS or PhD", "MS/PhD")
    lines = [SITES[kind]["badge"], "", f"🎓 {degree} position: {x.get('title', '').strip()}"]
    where = ", ".join(p for p in [x.get("university"), x.get("state")] if p)
    if where:
        lines.append(f"📍 {where}")
    fund, _ = present.funding_message(x)
    if fund != "Funding not mentioned":
        lines.append(f"💰 {fund if len(fund) <= 90 else 'Funded'}")
    elig, _ = present.eligibility_message(x)
    if elig != "Not stated":
        lines.append(f"🌍 {elig}")
    if x.get("deadline"):
        d = date.fromisoformat(x["deadline"])
        lines.append(f"🗓 Apply by {d.strftime('%b')} {d.day}" + (f", {d.year}" if d.year != today.year else ""))
    else:
        lines.append("🗓 Open until filled, apply soon")
    s = (x.get("summary") or "").strip()
    if s:
        lines += ["", s if len(s) <= 400 else s[:397].rsplit(" ", 1)[0] + "…"]
    lines += ["", f"🔗 How to apply: link in bio → search \"{(x.get('university') or '').strip()}\"",
              "💾 Save this post and share it with a friend who's applying!", "",
              f"{COMMON_TAGS} {SITES[kind]['tags']}"]
    return "\n".join(lines)[:2150]


def story_free(listings: list[dict]) -> list[dict]:
    from .fbspotlight import citizens_only
    return [x for x in listings if not citizens_only(x)]


# --------------------------------------------------------------------------- Instagram API
def _check(r: requests.Response, what: str) -> dict:
    try:
        j = r.json()
    except ValueError:
        j = {}
    if r.status_code != 200 or "error" in j:
        raise RuntimeError(f"Instagram {what} failed ({r.status_code}): {json.dumps(j.get('error', j))[:300]}")
    return j


def publish(ig: str, token: str, params: dict, wait: float = 300.0) -> str:
    """Create a media container, wait until Instagram has fetched it, publish it. Returns the media id."""
    c = _check(requests.post(f"{GRAPH}/{ig}/media", data={**params, "access_token": token}, timeout=60), "upload")["id"]
    end = time.time() + wait
    while True:
        s = _check(requests.get(f"{GRAPH}/{c}", params={"fields": "status_code,status", "access_token": token},
                                timeout=30), "status check")
        if s.get("status_code") == "FINISHED":
            break
        if s.get("status_code") in ("ERROR", "EXPIRED") or time.time() > end:
            raise RuntimeError(f"Instagram could not process the media: {s}")
        time.sleep(5)
    return _check(requests.post(f"{GRAPH}/{ig}/media_publish", data={"creation_id": c, "access_token": token},
                                timeout=60), "publish")["id"]


def hosted_png(page_id: str, token: str, png: bytes) -> str:
    """Instagram needs a public picture link: upload it to the Facebook page unpublished and use its link."""
    r = requests.post(f"{GRAPH}/{page_id}/photos", data={"published": "false", "access_token": token},
                      files={"source": ("ig.png", png, "image/png")}, timeout=120)
    pid = _check(r, "picture upload")["id"]
    imgs = _check(requests.get(f"{GRAPH}/{pid}", params={"fields": "images", "access_token": token}, timeout=30),
                  "picture link").get("images", [])
    return max(imgs, key=lambda i: i.get("width", 0))["source"]


# --------------------------------------------------------------------------- the three parts
def feed(record: dict, today: date, ig: str, token: str, preview: bool, page_id: str = "") -> bool:
    day = record.setdefault("days", {}).setdefault(today.isoformat(), {})
    for kind in ORDER:
        if day.get(kind):
            continue
        listings = load_listings(kind)
        for x in candidates(listings, record, today)[:1]:
            from .igcard import make_card
            png = make_card(kind, x, today)
            text = caption(kind, x, today)
            if preview:
                (ROOT / f"ig-{kind}.png").write_bytes(png)
                print(f"[IG preview] {kind} feed post, picture saved to ig-{kind}.png\n{text}\n")
                return False
            url = hosted_png(page_id, token, png)
            mid = publish(ig, token, {"image_url": url, "caption": text})
            day[kind] = mid
            record.setdefault("posted", []).insert(0, x["id"])
            record["posted"] = record["posted"][:800]
            print(f"Instagram {kind} post published ({mid}): {x.get('title', '')[:70]}")
            return True
        print(f"Instagram: no {kind} position to post today.")
        day[kind] = "none"
    return False


def story_site(record: dict, today: date) -> str:
    """Stories take turns: the opposite of the last one posted before today (ag/forestry came last so far)."""
    last = next((s.get("site") for s in record.get("stories", []) if s.get("date", "") < today.isoformat()), "ag")
    return "ag" if last == "eng" else "eng"


def story(record: dict, today: date, ig: str, token: str, page_id: str, preview: bool) -> bool:
    day = record.setdefault("days", {}).setdefault(today.isoformat(), {})
    if day.get("story"):
        return False
    from . import fbstory
    from .fbspotlight import has_place
    site = story_site(record, today)
    listings = load_listings(site)
    if not listings:                       # that site could not be read: use the other one
        site = "ag" if site == "eng" else "eng"
        listings = load_listings(site)
    listings = [x for x in story_free(listings) if has_place(x)]
    since = (today - timedelta(days=STORY_REPEAT_DAYS)).isoformat()
    shown = {i for s in record.get("stories", []) if s.get("date", "") >= since for i in s.get("positions", [])}
    new = [x for x in listings if x.get("first_seen") == today.isoformat()]
    kind, picks, on_map = fbstory.choose([x for x in new if x["id"] not in shown],
                                         [x for x in listings if x["id"] not in shown], today)
    if not picks:
        return False
    n_open = sum(1 for x in listings if x.get("category", "main") == "main"
                 and (not x.get("deadline") or x["deadline"] >= today.isoformat()))
    old_cta, fbstory.CTA = fbstory.CTA, "Apply links: tap our name, then the link in bio"
    try:
        with fbstory.themed(site):
            png = fbstory.make_story(kind, picks, on_map, today, len(new), n_open)
    finally:
        fbstory.CTA = old_cta
    if preview:
        (ROOT / "ig-story.png").write_bytes(png)
        print(f"[IG preview] {site} story picture saved to ig-story.png")
        return False
    mid = publish(ig, token, {"media_type": "STORIES", "image_url": hosted_png(page_id, token, png)})
    day["story"] = mid
    record["stories"] = ([{"date": today.isoformat(), "site": site, "positions": [x["id"] for x in picks]}]
                         + record.get("stories", []))[:60]
    print(f"Instagram {site} story published ({mid}).")
    return True


def reels(record: dict, today: date, ig: str, token: str, preview: bool) -> bool:
    try:
        fb = json.loads(FB_RECORD.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    done = set(record.get("reels", []))
    oldest = (today - timedelta(days=REEL_MAX_AGE_DAYS)).isoformat()
    for r in fb.get("reels", []):
        vid = r.get("video_id")
        if not vid or vid in done or r.get("date", "") < oldest:
            continue
        if preview:
            print(f"[IG preview] would share Facebook reel {vid} from {r.get('date')}")
            return False
        src = _check(requests.get(f"{GRAPH}/{vid}", params={"fields": "source,description", "access_token": token},
                                  timeout=30), "reel link")
        text = (src.get("description") or "").split("http")[0].strip()
        text = (text + "\n\n🔗 Full details: link in bio\n\n" + COMMON_TAGS + " " + SITES[r.get("site") or "ag"]["tags"]).strip()
        mid = publish(ig, token, {"media_type": "REELS", "video_url": src["source"], "caption": text[:2150],
                                  "share_to_feed": "true"}, wait=600)
        record.setdefault("reels", []).insert(0, vid)
        record["reels"] = record["reels"][:60]
        print(f"Instagram reel published ({mid}).")
        return True
    return False


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", action="store_true", help="show what would be posted, post nothing")
    a = ap.parse_args(argv)
    ig = os.environ.get("IG_USER_ID", "").strip()
    page_id, token = os.environ.get("FB_PAGE_ID", "").strip(), os.environ.get("FB_PAGE_TOKEN", "").strip()
    preview = a.preview or not (ig and token and page_id)
    try:
        record = json.loads(RECORD.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        record = {}
    today = today_et()
    errors = 0
    for name, part in (("feed post", lambda: feed(record, today, ig, token, preview, page_id)),
                       ("story", lambda: story(record, today, ig, token, page_id, preview)),
                       ("reel", lambda: reels(record, today, ig, token, preview))):
        try:
            part()
        except Exception as exc:          # one part failing never stops the others
            errors += 1
            print(f"[IG] {name}: {exc}")
    keep = sorted(record.get("days", {}))[-30:]
    record["days"] = {k: record["days"][k] for k in keep}
    if not preview:
        RECORD.write_text(json.dumps(record, indent=1, ensure_ascii=False), encoding="utf-8")
    return 1 if errors == 3 else 0


if __name__ == "__main__":
    sys.exit(main())
