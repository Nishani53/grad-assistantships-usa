"""Daily Facebook story: one tall picture (1080 x 1920) that makes people want to open the page.

Busy day (3+ new positions):  a big number ("12 new funded positions today"), a little map of where they
are, the top fields, three highlighted positions and the website address.
Quiet day:  "Still time to apply", the three best positions closing in the next few weeks, a map of every
open position.

Facebook stories can't carry a clickable link from the API, so the address is printed large and the text
invites people to tap the page name, where the day's posts have the links.

Called from pipeline/facebook.py. One story per day at most; a problem here never affects the posts.
"""
from __future__ import annotations

import io
import json
import math
import random
import re
import sys
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path

import requests
from PIL import Image, ImageDraw

from . import present
from .fbimage import sans, serif, wrap

W, H = 1080, 1920
ROOT = Path(__file__).resolve().parent.parent
MAP = ROOT / "assets" / "map.json"
SITE_TEXT = "nareshkhanal.com.np/grad-assistantships-usa"

# sunrise meadow palette (same as the website)
INK, INK_SOFT, FOREST, TERRA = "#2a2118", "#6c5d4f", "#2f6b46", "#e0703c"
CREAM, SAND, SAGE, PEACH = "#fffaf3", "#f3e7d6", "#dcebd2", "#ffe7d2"
STOPS = [(0, (255, 231, 210)), (0.45, (253, 242, 226)), (1, (227, 240, 220))]      # background, top to bottom
RINGS = ("#f6d9bf", "#d3e5c9")
MAP_ON, MAP_OFF = "#cfe3c6", "#f1e8db"                                              # places with / without positions
ON_DARK, DOT_OFF = "#d9ead2", "#e3d3bd"
HEADER = "GRAD ASSISTANTSHIPS USA"
CTA = "Links in today's posts  ·  tap our page name"

# The same pictures for the engineering site, in its blue colours. themed("eng") switches to these while drawing.
ENG_THEME = {
    "INK": "#1b2433", "INK_SOFT": "#556173", "FOREST": "#1f4e8c", "TERRA": "#d9651f", "SAND": "#e1e8f2", "SAGE": "#dbe7f6",
    "STOPS": [(0, (205, 224, 247)), (0.45, (240, 246, 253)), (1, (220, 233, 248))], "RINGS": ("#b9d1ee", "#c3d8f0"),
    "MAP_ON": "#bfd5ef", "MAP_OFF": "#e9eff7", "ON_DARK": "#dbe7f6", "DOT_OFF": "#c5d3e6",
    "HEADER": "ENGINEERING ASSISTANTSHIPS", "SITE_TEXT": "nareshkhanal.com.np/engineering-assistantships-usa",
}
ENG_COLORS = {
    "Civil & Structural Engineering": "#1f4e8c",
    "Geotechnical Engineering": "#8a5a3a",
    "Transportation Engineering": "#4f5596",
    "Construction Engineering & Management": "#b06a12",
    "Environmental Engineering": "#2f7d4f",
    "Water Resources & Coastal Engineering": "#1f7a8c",
    "Mechanical Engineering": "#b4521f",
    "Aerospace Engineering": "#2f6db0",
    "Electrical & Electronics Engineering": "#9a7400",
    "Computer Engineering & Robotics": "#6b3fa0",
    "Chemical & Biomolecular Engineering": "#a6366b",
    "Materials Science & Engineering": "#4f6470",
    "Biomedical Engineering": "#c0392b",
    "Industrial & Systems Engineering": "#3d7a6a",
    "Energy & Nuclear Engineering": "#c25e00",
    "Agricultural & Biological Engineering": "#5f7f22",
    "Other engineering field": "#647468",
}


@contextmanager
def themed(site: str, *modules):
    """Draw with the engineering look: with themed("eng", fbstory): ...  ("ag" changes nothing)."""
    if site != "eng":
        yield
        return
    mods = [sys.modules[__name__], *modules]
    saved = [{k: getattr(m, k) for k in ENG_THEME if hasattr(m, k)} for m in mods]
    styles = dict(present.FIELD_STYLE)
    try:
        for m, old in zip(mods, saved):
            for k in old:
                setattr(m, k, ENG_THEME[k])
        present.FIELD_STYLE.update({f: {"color": c} for f, c in ENG_COLORS.items()})
        yield
    finally:
        for m, old in zip(mods, saved):
            for k, v in old.items():
                setattr(m, k, v)
        present.FIELD_STYLE.clear()
        present.FIELD_STYLE.update(styles)

STORY_MIN_NEW = 3            # fewer new positions than this: show "closing soon" instead
EVENING_REPEAT_DAYS = 7      # evening story: no position shown in a story during the last week
SOON_DAYS = (7, 45)          # "closing soon" = deadline between 1 and ~6 weeks away

# Facebook draws its own bar at the top and a reply box at the bottom of a story: keep text clear of both.
TOP, BOTTOM = 210, 1730


# --------------------------------------------------------------------------- picking
def _diverse(pool: list[dict], n: int) -> list[dict]:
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
    for x in pool:                      # not enough variety: fill up with the next best
        if len(out) == n:
            break
        if x not in out:
            out.append(x)
    return out


def choose(new: list[dict], listings: list[dict], today: date) -> tuple[str, list[dict], list[dict]]:
    """Returns (kind, three positions to show, positions to put on the map)."""
    from .fbspotlight import citizens_only, has_place, score
    new, listings = [x for x in new if has_place(x)], [x for x in listings if has_place(x)]
    cut = (today + timedelta(days=SOON_DAYS[0])).isoformat()
    open_ = [x for x in listings if x.get("category", "main") == "main" and (not x.get("deadline") or x["deadline"] >= today.isoformat())]
    fresh = [x for x in new if x.get("category", "main") == "main" and not citizens_only(x)
             and (not x.get("deadline") or x["deadline"] >= cut)]
    if len(new) >= STORY_MIN_NEW and fresh:
        pool = sorted(fresh, key=lambda x: (-score(x), x.get("deadline") or "9999", x.get("title", "")))
        return "new", _diverse(pool, 3), new
    hi = (today + timedelta(days=SOON_DAYS[1])).isoformat()
    soon = [x for x in open_ if x.get("deadline") and cut <= x["deadline"] <= hi and not citizens_only(x)]
    soon.sort(key=lambda x: (x["deadline"], -score(x)))
    if len(soon) < 3:                   # few deadlines coming up: add the best of the rest
        rest = [x for x in open_ if x not in soon and not citizens_only(x) and (not x.get("deadline") or x["deadline"] >= cut)]
        soon += sorted(rest, key=lambda x: (-score(x), x.get("deadline") or "9999"))
    return "soon", _diverse(soon, 3), open_


# --------------------------------------------------------------------------- drawing helpers
def _background() -> Image.Image:
    """Peach at the top, cream in the middle, sage at the bottom, with faint tree rings in two corners."""
    stops = STOPS
    col = []
    for y in range(H):
        t = y / (H - 1)
        for (t0, c0), (t1, c1) in zip(stops, stops[1:]):
            if t0 <= t <= t1:
                k = (t - t0) / (t1 - t0)
                col.append(tuple(round(a + (b - a) * k) for a, b in zip(c0, c1)))
                break
    strip = Image.new("RGB", (1, H))
    strip.putdata(col)
    im = strip.resize((W, H))
    d = ImageDraw.Draw(im)
    _rings(d, W + 40, 300, 420, 7, RINGS[0])
    _rings(d, -60, H - 260, 380, 11, RINGS[1])
    return im


def _rings(d: ImageDraw.ImageDraw, cx: float, cy: float, rmax: int, seed: int, color: str, width: int = 3) -> None:
    rnd = random.Random(seed)
    r = 14
    while r < rmax:
        r += rnd.randint(14, 30)
        wob = [rnd.uniform(-1, 1) for _ in range(5)]
        pts = []
        for i in range(181):
            a = i / 180 * 2 * math.pi
            k = 1 + 0.035 * sum(wob[j] * math.sin((j + 2) * a + j) for j in range(5)) * (r / rmax)
            pts.append((cx + r * k * math.cos(a), cy + r * 0.94 * k * math.sin(a)))
        d.line(pts, fill=color, width=width, joint="curve")


def _shadowed_card(im: Image.Image, box: tuple[int, int, int, int], radius: int, fill: str = "#ffffff") -> None:
    x0, y0, x1, y1 = box
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((x0, y0 + 10, x1, y1 + 10), radius=radius, fill=(90, 60, 30, 34))
    from PIL import ImageFilter
    sh = sh.filter(ImageFilter.GaussianBlur(14))
    im.paste(sh, (0, 0), sh)
    ImageDraw.Draw(im).rounded_rectangle(box, radius=radius, fill=fill)


def _pill(d: ImageDraw.ImageDraw, x: int, y: int, text: str, f, bg: str, fg: str, padx: int = 18, h: int = 46) -> int:
    w = int(d.textlength(text, font=f)) + 2 * padx
    d.rounded_rectangle((x, y, x + w, y + h), radius=h // 2, fill=bg)
    bb = d.textbbox((0, 0), text, font=f)
    d.text((x + padx, y + (h - (bb[3] - bb[1])) / 2 - bb[1]), text, font=f, fill=fg)
    return w


def _center(d: ImageDraw.ImageDraw, y: int, text: str, f, fill: str) -> None:
    d.text(((W - d.textlength(text, font=f)) / 2, y), text, font=f, fill=fill)


def _stipend_short(x: dict) -> str:
    s = (x.get("stipend") or "").strip()
    if s:
        s = re.sub(r"\s*(per|/)\s*(year|yr|annum)\b.*", "/yr", s, flags=re.I)
        s = re.sub(r"\s*(per|/)\s*month\b.*", "/mo", s, flags=re.I)
        s = re.sub(r"\s*(per|/)\s*(hour|hr)\b.*", "/hr", s, flags=re.I)
        return s if len(s) <= 22 else "Funded"
    if x.get("funding_status") in ("Funded", "Partially funded") or x.get("funding"):
        return "Funded"
    return ""


def _deadline_short(x: dict, today: date) -> str:
    if not x.get("deadline"):
        return "Open until filled"
    d = date.fromisoformat(x["deadline"])
    left = (d - today).days
    label = present.nice_date(x["deadline"], with_year=d.year != today.year)
    return f"Apply by {label}" + (f" ({left} days left)" if 0 < left <= 30 else "")


# --------------------------------------------------------------------------- the map
SHORT_FIELD = {
    "Forestry & Forest Ecology": "Forestry", "Wildlife & Fisheries": "Wildlife & Fisheries",
    "Ecology & Conservation": "Ecology", "Agronomy & Crop Science": "Agronomy & Crops",
    "Soil Science": "Soil Science", "Plant Science, Breeding & Genetics": "Plant Science",
    "Plant Pathology, Entomology & Weed Science": "Plant Health", "Horticulture": "Horticulture",
    "Animal, Dairy & Poultry Science": "Animal Science", "Food Science & Nutrition": "Food Science",
    "Water, Hydrology & Watersheds": "Water & Hydrology", "Remote Sensing, GIS & Data Science": "Remote Sensing & GIS",
    "Climate, Carbon & Environmental Science": "Climate & Carbon", "Agricultural & Resource Economics, Policy": "Ag Economics",
    "Rangeland & Grassland Science": "Rangeland", "Agricultural & Biological Engineering": "Ag Engineering",
    "Other related field": "Related fields",
    # engineering site
    "Civil & Structural Engineering": "Civil & Structural", "Geotechnical Engineering": "Geotechnical",
    "Transportation Engineering": "Transportation", "Construction Engineering & Management": "Construction",
    "Environmental Engineering": "Environmental", "Water Resources & Coastal Engineering": "Water & Coastal",
    "Mechanical Engineering": "Mechanical", "Aerospace Engineering": "Aerospace",
    "Electrical & Electronics Engineering": "Electrical", "Computer Engineering & Robotics": "Computer & Robotics",
    "Chemical & Biomolecular Engineering": "Chemical", "Materials Science & Engineering": "Materials",
    "Biomedical Engineering": "Biomedical", "Industrial & Systems Engineering": "Industrial",
    "Energy & Nuclear Engineering": "Energy & Nuclear", "Other engineering field": "Other engineering",
}


def _map(box: tuple[int, int, int, int], positions: list[dict]) -> Image.Image:
    """The US and Canada (same outlines and framing as the website), cropped to `box`, with a glowing dot
    for every state or province that has positions. Returns an RGBA layer the size of the box."""
    geo = json.loads(MAP.read_text(encoding="utf-8"))
    bw, bh = box[2] - box[0], box[3] - box[1]
    s = min(bw / geo["w"], bh / geo["h"])
    ox, oy = (bw - geo["w"] * s) / 2, (bh - geo["h"] * s) / 2
    counts: dict[str, int] = {}
    for x in positions:
        if x.get("state"):
            counts[x["state"]] = counts.get(x["state"], 0) + 1
    layer = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for r in geo["regions"]:
        has = counts.get(r["name"], 0) > 0
        for part in re.split(r"[Mm]", r["d"]):
            pts = [(ox + float(a) * s, oy + float(b) * s) for a, b in re.findall(r"(-?[\d.]+),(-?[\d.]+)", part)]
            if len(pts) >= 3:
                d.polygon(pts, fill=MAP_ON if has else MAP_OFF, outline="#ffffff")
    glow = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    g = ImageDraw.Draw(glow)
    spots = []
    for r in geo["regions"]:
        n = counts.get(r["name"], 0)
        cx, cy = ox + r["x"] * s, oy + r["y"] * s
        if n and 0 <= cx <= bw and 0 <= cy <= bh:
            rad = 6 + 3 * math.sqrt(n)
            spots.append((cx, cy, rad))
            g.ellipse((cx - rad * 2.3, cy - rad * 2.3, cx + rad * 2.3, cy + rad * 2.3), fill=(224, 112, 60, 46))
    layer.alpha_composite(glow)
    d = ImageDraw.Draw(layer)
    for cx, cy, rad in spots:
        d.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), fill=TERRA, outline="#ffffff", width=3)
    return layer


# --------------------------------------------------------------------------- the picture
def _logo(d: ImageDraw.ImageDraw, cx: int, cy: int) -> None:
    for r, w in ((26, 4), (17, 3), (9, 3)):
        d.ellipse((cx - r, cy - r * 0.94, cx + r, cy + r * 0.94), outline=FOREST, width=w)
    d.ellipse((cx - 3, cy - 3, cx + 3, cy + 3), fill=FOREST)


def make_story(kind: str, picks: list[dict], on_map: list[dict], today: date, n_new: int, n_open: int) -> bytes:
    im = _background()
    d = ImageDraw.Draw(im)
    pad = 64

    # header: ring logo, name, date
    _logo(d, pad + 26, TOP + 24)
    d.text((pad + 70, TOP + 6), HEADER, font=sans(30, 800), fill=TERRA)
    day = (today.strftime("%a · %b ") + str(today.day)).upper()
    d.text((W - pad - d.textlength(day, font=sans(26, 600)), TOP + 10), day, font=sans(26, 600), fill=INK_SOFT)
    y = TOP + 92

    # headline
    if kind == "new":
        num, nf, tf = str(n_new), serif(240), serif(60)
        nb = d.textbbox((0, 0), num, font=nf)
        lines = ["new MS & PhD", "positions", "today"]
        line_h = 70
        block = len(lines) * line_h - 18
        num_h = nb[3] - nb[1]
        head_h = max(num_h, block)
        y += 20
        d.text((pad - nb[0], y + (head_h - num_h) / 2 - nb[1]), num, font=nf, fill=FOREST)
        ty = y + (head_h - block) / 2
        tx = pad + (nb[2] - nb[0]) + 36
        for ln in lines:
            lb = d.textbbox((0, 0), ln, font=tf)
            d.text((tx, ty - lb[1]), ln, font=tf, fill=INK)
            ty += line_h
        y += head_h + 40
        sub = f"{n_open} positions open right now"
    else:
        _pill(d, pad, y, "CLOSING SOON", sans(26, 800), TERRA, "#ffffff")
        y += 74
        tf = serif(96)
        for ln in ["Still time", "to apply."]:
            lb = d.textbbox((0, 0), ln, font=tf)
            d.text((pad, y - lb[1]), ln, font=tf, fill=FOREST)
            y += 112
        y += 16
        sub = f"{n_open} positions open right now"
    d.text((pad, y), sub, font=sans(32, 600), fill=INK_SOFT)
    y += 40 + 30

    # fixed space below: label, three cards, call to action. The map card gets what is left.
    card_h, gap = 166, 16
    cards_top = BOTTOM - 140 - 24 - (3 * card_h + 2 * gap) - 46
    map_h = max(300, min(400, cards_top - 34 - y))
    card = (pad - 10, y, W - pad + 10, y + map_h)
    _shadowed_card(im, card, 34)
    mbox = (card[0] + 14, card[1] + 18, card[0] + 540, card[3] - 18)
    layer = _map(mbox, on_map)
    im.paste(layer, mbox[:2], layer)
    d = ImageDraw.Draw(im)
    fx = card[0] + 560
    d.text((fx, card[1] + 32), "TOP FIELDS" if kind == "new" else "MOST OPENINGS", font=sans(24, 800), fill=TERRA)
    tally: dict[str, int] = {}
    for x in on_map:
        f = x.get("field") or "Other related field"
        tally[f] = tally.get(f, 0) + 1
    rows = sorted(tally.items(), key=lambda kv: (-kv[1], kv[0]))[:4]
    step = min(66, (map_h - 100) // max(1, len(rows)))
    fy = card[1] + 82
    for f, n in rows:
        color = present.field_style(f).get("color", "#647468")
        d.ellipse((fx, fy + 9, fx + 20, fy + 29), fill=color)
        ln = wrap(d, SHORT_FIELD.get(f, f), sans(27, 600), card[2] - fx - 100, 1)
        d.text((fx + 34, fy + 2), ln[0] if ln else "", font=sans(27, 600), fill=INK)
        cnt = str(n)
        d.text((card[2] - 30 - d.textlength(cnt, font=sans(30, 800)), fy), cnt, font=sans(30, 800), fill=color)
        fy += step

    # three positions
    y = cards_top
    d.text((pad, y), "TODAY'S HIGHLIGHTS" if kind == "new" else "DEADLINES COMING UP", font=sans(26, 800), fill=INK_SOFT)
    y += 46
    for x in picks[:3]:
        box = (pad - 10, y, W - pad + 10, y + card_h)
        _shadowed_card(im, box, 28)
        d = ImageDraw.Draw(im)
        color = present.field_style(x.get("field")).get("color", "#647468")
        d.rounded_rectangle((box[0], box[1], box[0] + 14, box[3]), radius=7, fill=color)
        cx = box[0] + 40
        px = cx + _pill(d, cx, y + 20, present.degree_label(x.get("degree")), sans(22, 800), FOREST, "#ffffff", padx=14, h=38) + 12
        st = _stipend_short(x)
        if st:
            _pill(d, px, y + 20, st, sans(22, 800), "#fde6d9", "#9b3d12", padx=14, h=38)
        if x.get("international") == "Open to international applicants":
            g, gf = "International OK", sans(22, 800)
            _pill(d, box[2] - 28 - int(d.textlength(g, font=gf)) - 28, y + 20, g, gf, SAGE, FOREST, padx=14, h=38)
        tl = wrap(d, x.get("title", ""), serif(34), box[2] - cx - 30, 1)
        d.text((cx, y + 68), tl[0] if tl else "", font=serif(34), fill=INK)
        where = ", ".join(p for p in [x.get("university"), x.get("state")] if p)
        dl = _deadline_short(x, today)
        meta = wrap(d, f"{where}  ·  {dl}" if where else dl, sans(25, 400), box[2] - cx - 30, 1)
        d.text((cx, y + 118), meta[0] if meta else "", font=sans(25, 400), fill=INK_SOFT)
        y += card_h + gap

    # call to action, ending just above Facebook's reply box
    y = BOTTOM - 140
    box = (pad - 10, y, W - pad + 10, BOTTOM)
    _shadowed_card(im, box, 70, fill=FOREST)
    d = ImageDraw.Draw(im)
    _center(d, y + 24, CTA, sans(27, 600), ON_DARK)
    for size in (36, 34, 32, 30):
        uf = sans(size, 800)
        if d.textlength(SITE_TEXT, font=uf) <= box[2] - box[0] - 60:
            break
    _center(d, y + 72, SITE_TEXT, uf, "#ffffff")

    buf = io.BytesIO()
    im.save(buf, "PNG", optimize=True)
    return buf.getvalue()


# --------------------------------------------------------------------------- posting
def post_story(graph: str, page_id: str, token: str, png: bytes) -> str:
    """Upload the picture without publishing it, then publish it as a story."""
    from .facebook import _check
    r = requests.post(f"{graph}/{page_id}/photos", data={"published": "false", "access_token": token},
                      files={"source": ("story.png", png, "image/png")}, timeout=120)
    photo_id = _check(r)
    r = requests.post(f"{graph}/{page_id}/photo_stories", data={"photo_id": photo_id, "access_token": token}, timeout=60)
    return _check(r)


def run(new: list[dict], listings: list[dict], record: dict, today: date, graph: str, page_id: str, token: str,
        preview: bool = False, out: Path | None = None, slot: str = "morning") -> bool:
    """Make (and post) one of today's stories. Updates record["stories"]. Returns True when something was posted.

    slot "morning" (with the daily update): today's new positions, or deadlines coming up on a quiet day.
    slot "evening" (.github/workflows/story-evening.yml): deadlines coming up, never repeating the morning's positions.
    """
    todays = [s for s in record.get("stories", []) if s.get("date") == today.isoformat()]
    if any(s.get("slot", "morning") == slot for s in todays):
        print(f"Facebook story: the {slot} story was already posted today.")
        return False
    if slot == "evening":
        # nothing from any story of the last few days, so the same three positions don't come back every evening
        since = (today - timedelta(days=EVENING_REPEAT_DAYS)).isoformat()
        shown = {i for s in record.get("stories", []) if (s.get("date") or "") >= since for i in s.get("positions", [])}
        kind, picks, on_map = choose([], [x for x in listings if x.get("id") not in shown], today)
    else:
        kind, picks, on_map = choose(new, listings, today)
    if not picks:
        print("Facebook story: nothing to show today.")
        return False
    n_open = sum(1 for x in listings if x.get("category", "main") == "main"
                 and (not x.get("deadline") or x["deadline"] >= today.isoformat()))
    png = make_story(kind, picks, on_map, today, len(new), n_open)
    if preview:
        path = out or ROOT / "fb-story.png"
        path.write_bytes(png)
        print(f"Facebook story ({kind}): picture saved to {path}")
        return False
    pid = post_story(graph, page_id, token, png)
    record["stories"] = ([{"date": today.isoformat(), "slot": slot, "kind": kind, "post_id": pid,
                           "positions": [x.get("id") for x in picks]}] + record.get("stories", []))[:60]
    print(f"Facebook {slot} story ({kind}) posted ({pid}).")
    return True


def main(argv=None) -> int:
    """python -m pipeline.fbstory --evening [--preview]: the second story of the day."""
    import argparse
    import json
    import os
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from . import facebook
    ap = argparse.ArgumentParser()
    ap.add_argument("--evening", action="store_true", help="post the evening story (deadlines coming up)")
    ap.add_argument("--preview", action="store_true", help="save the picture without posting")
    a = ap.parse_args(argv)
    today = datetime.now(ZoneInfo("America/New_York")).date()
    listings = facebook.load(facebook.LISTINGS, {}).get("listings", [])
    record = facebook.load(facebook.POSTED, {"posted": [], "history": []})
    page_id, token = os.environ.get("FB_PAGE_ID", "").strip(), os.environ.get("FB_PAGE_TOKEN", "").strip()
    live = bool(page_id and token) and not a.preview
    if run([], listings, record, today, facebook.GRAPH, page_id, token, preview=not live,
           slot="evening" if a.evening else "morning"):
        facebook.POSTED.write_text(json.dumps(record, indent=1, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
