"""One engineering post a day on the Facebook page: five open positions, each from a different engineering field.

The positions come from the sister site (Engineering Assistantships USA). How they are chosen:
  * open, squarely engineering, with a US state or Canadian province, not limited to US citizens
  * at least a week left before the deadline, found in the last 3 weeks, never posted here before
  * one per field and one per university; fields shown least in the last week go first, then the newest,
    then the most useful postings (stipend stated, funded, open to international students)
The post is scheduled for 12:00 UTC (7 am US Eastern in winter, 5:45 pm in Nepal), away from the forestry posts.

    python -m pipeline.fbeng             # schedule the next post (does nothing if it is already scheduled)
    python -m pipeline.fbeng --preview   # print it and save the picture, post nothing
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

import requests
from PIL import Image, ImageDraw

from .facebook import GRAPH, flag, load, nice_date, short_degree
from .fbimage import GOLD, GOLD_WASH, H, INK, INK_SOFT, LICHEN, PAPER, W, nice_deadline, sans, serif, wrap
from .fbspotlight import MIN_LEAD, _usable, score, send
from .igcard import THEMES, _rings

# ---- settings ----
PER_POST = 5              # positions in the daily post, each from a different field
MIN_PER_POST = 3          # fewer than this: no post that day
SLOT_UTC = time(12, 0)
MAX_AGE_DAYS = 21         # only positions found in the last 3 weeks
FRESH_DAYS = 3            # found this recently counts as new

ROOT = Path(__file__).resolve().parent.parent
RECORD = ROOT / "data" / "facebook-eng.json"
FOREST_RECORD = ROOT / "data" / "facebook.json"
SITE_URL = "https://nareshkhanal.com.np/engineering-assistantships-usa/"
PAD = 84

FIELD = {   # field: (emoji, hashtag)
    "Civil & Structural Engineering": ("🏗️", "#CivilEngineering"),
    "Geotechnical Engineering": ("⛰️", "#GeotechnicalEngineering"),
    "Transportation Engineering": ("🚦", "#TransportationEngineering"),
    "Construction Engineering & Management": ("🧱", "#ConstructionEngineering"),
    "Environmental Engineering": ("♻️", "#EnvironmentalEngineering"),
    "Water Resources & Coastal Engineering": ("🌊", "#WaterResources"),
    "Mechanical Engineering": ("⚙️", "#MechanicalEngineering"),
    "Aerospace Engineering": ("🚀", "#AerospaceEngineering"),
    "Electrical & Electronics Engineering": ("⚡", "#ElectricalEngineering"),
    "Computer Engineering & Robotics": ("🤖", "#Robotics"),
    "Chemical & Biomolecular Engineering": ("🧪", "#ChemicalEngineering"),
    "Materials Science & Engineering": ("🔬", "#MaterialsScience"),
    "Biomedical Engineering": ("🩺", "#BiomedicalEngineering"),
    "Industrial & Systems Engineering": ("🏭", "#IndustrialEngineering"),
    "Energy & Nuclear Engineering": ("🔋", "#EnergyEngineering"),
    "Agricultural & Biological Engineering": ("🌾", "#AgEngineering"),
}


def next_slot(now: datetime) -> datetime:
    t = datetime.combine(now.date(), SLOT_UTC, tzinfo=timezone.utc)
    return t if t >= now + MIN_LEAD else t + timedelta(days=1)


def pick(listings: list[dict], day: date, record: dict, forest_urls: set[str] | None = None,
         n: int = PER_POST) -> list[dict]:
    posted = set(record.get("posted", []))
    oldest = (day - timedelta(days=MAX_AGE_DAYS)).isoformat()
    fresh = (day - timedelta(days=FRESH_DAYS)).isoformat()
    week = (day - timedelta(days=7)).isoformat()
    shown = Counter(f for p in record.get("posts", []) if (p.get("for") or "") >= week for f in p.get("fields", []))
    pool = [x for x in listings if x.get("id") not in posted and _usable(x, day, forest_urls or set())
            and (x.get("first_seen") or "") >= oldest]
    pool.sort(key=lambda x: (shown[x.get("field")], x.get("field") not in FIELD, (x.get("first_seen") or "") < fresh,
                             -score(x), x.get("deadline") or "9999", x.get("title", "")))
    out, fields, unis = [], set(), set()
    for x in pool:
        uni = (x.get("university") or "").lower()
        if x.get("field") in fields or uni in unis:
            continue
        out.append(x)
        fields.add(x.get("field"))
        unis.add(uni)
        if len(out) == n:
            break
    return out


def compose(picks: list[dict], total: int, day: date) -> str:
    parts = [f"⚙️ ENGINEERING: {len(picks)} open MS & PhD positions, each from a different field"]
    for x in picks:
        field = x.get("field") or ""
        lines = [f"{FIELD.get(field, ('🎓', ''))[0]} {field if field in FIELD else 'Engineering'} ({short_degree(x.get('degree'))})",
                 x.get("title", "").strip(), f"📍 {x.get('university', '')}, {x.get('state', '')} {flag(x)}".rstrip()]
        if x.get("deadline"):
            year = f", {x['deadline'][:4]}" if x["deadline"][:4] != str(day.year) else ""
            when = f"⏰ Apply by {nice_date(x['deadline'])}{year}"
        else:
            when = "⏰ Open until filled, apply soon"
        lines.append(when + (" · 💰 Funded" if x.get("funding_status") == "Funded" else ""))
        parts.append("\n".join(lines))
    parts.append(f"👉 Details and apply links, plus all {total} open engineering positions:\n{SITE_URL}")
    parts.append("🔁 Know an engineer applying to grad school? Tag them or share this post.")
    tags = [FIELD[x["field"]][1] for x in picks if x.get("field") in FIELD]
    parts.append(" ".join(["#Engineering", "#GradSchool", "#PhD"] + tags))
    return "\n\n".join(parts)


def picture(picks: list[dict], total: int, day: date) -> bytes:
    t = THEMES["eng"]
    im = Image.new("RGB", (W, H), t["bg"])
    d = ImageDraw.Draw(im)
    _rings(d, W - 110, 190, 460, day.toordinal(), t["ring"])
    d.text((PAD, 62), "Engineering Assistantships", font=serif(34), fill=GOLD)
    d.text((PAD, 112), f"{len(picks)} open MS & PhD positions", font=serif(58), fill=PAPER)
    d.text((PAD, 192), "Each from a different field, US and Canada", font=sans(28, 600), fill=LICHEN)
    y, gap = 252, 14
    ch = (H - 140 - 22 - y - gap * (PER_POST - 1)) // PER_POST
    x1 = W - PAD
    for x in picks:
        d.rounded_rectangle([PAD, y, x1, y + ch], radius=22, fill=PAPER)
        tag = nice_deadline(x) + (", funded" if x.get("funding_status") == "Funded" else "")
        tw = d.textlength(tag, font=sans(20, 800)) + 26
        d.rounded_rectangle([x1 - 24 - tw, y + 16, x1 - 24, y + 50], radius=10, fill=GOLD_WASH)
        d.text((x1 - 11 - tw, y + 21), tag, font=sans(20, 800), fill="#8a5a00")
        head = (x.get("field") or "Engineering").replace("Other engineering field", "Engineering")
        room = x1 - 24 - tw - 16 - (PAD + 28)
        d.text((PAD + 28, y + 19), wrap(d, head, sans(22, 800), room, 1)[0], font=sans(22, 800), fill=t["pill"])
        ty = y + 58
        for ln in wrap(d, x.get("title", ""), serif(28), x1 - PAD - 56, 2):
            d.text((PAD + 28, ty), ln, font=serif(28), fill=INK)
            ty += 35
        where = f"{short_degree(x.get('degree'))} · {x.get('university', '')}, {x.get('state', '')}"
        d.text((PAD + 28, y + ch - 44), wrap(d, where, sans(23, 400), x1 - PAD - 56, 1)[0], font=sans(23, 400), fill=INK_SOFT)
        y += ch + gap
    d.rectangle([0, H - 140, W, H], fill=GOLD)
    d.text((PAD, H - 116), f"Browse all {total} engineering positions", font=serif(38), fill=t["bg"])
    d.text((PAD, H - 62), t["site"], font=sans(28, 600), fill=t["bg"])
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def run(listings: list[dict], total: int, record: dict, forest_urls: set[str], now: datetime, page_id: str,
        token: str, preview: bool = False) -> bool:
    """Schedule the next slot's post. Returns True when something was posted (record is updated)."""
    slot = next_slot(now)
    day = slot.date()
    if not preview and any(p.get("for") == day.isoformat() for p in record.get("posts", [])):
        print(f"Engineering post: the one for {day} is already scheduled.")
        return False
    picks = pick(listings, day, record, forest_urls)
    if len(picks) < MIN_PER_POST:
        print(f"Engineering post: only {len(picks)} suitable positions, so none for {day}.")
        return False
    text, png = compose(picks, total, day), picture(picks, total, day)
    if preview:
        (ROOT / "fb-eng.png").write_bytes(png)
        print(f"--- engineering post for {slot:%Y-%m-%d %H:%M} UTC, picture saved to fb-eng.png ---\n{text}")
        return False
    pid = send(GRAPH, page_id, token, text, png, slot)
    record["posts"] = ([{"for": day.isoformat(), "post_id": pid, "positions": [x["id"] for x in picks],
                         "fields": [x.get("field") for x in picks]}] + record.get("posts", []))[:60]
    record["posted"] = ([x["id"] for x in picks] + record.get("posted", []))[:1500]
    print(f"Engineering post: {len(picks)} positions scheduled for {slot:%Y-%m-%d %H:%M} UTC ({pid}).")
    return True


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", action="store_true", help="show the post, send nothing")
    a = ap.parse_args(argv)
    page_id, token = os.environ.get("FB_PAGE_ID", "").strip(), os.environ.get("FB_PAGE_TOKEN", "").strip()
    try:
        r = requests.get(SITE_URL + "data/listings.json", timeout=60)
        r.raise_for_status()
        data = r.json()
        record = load(RECORD, {})
        forest = {s.get("url") for s in load(FOREST_RECORD, {}).get("spotlight", [])}
        if run(data.get("listings", []), data.get("count", 0), record, forest, datetime.now(timezone.utc),
               page_id, token, preview=a.preview or not (page_id and token)):
            RECORD.write_text(json.dumps(record, indent=1, ensure_ascii=False), encoding="utf-8")
    except Exception as e:  # noqa: BLE001
        print(f"Engineering post: failed. {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
