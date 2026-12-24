"""Weekly Facebook reel: a 24-second vertical video (1080 x 1920) that makes students want to open the site.

What it shows:  a hook ("7 funded positions closing soon"), the map lighting up, four position cards
(title, university, funding, deadline countdown) and the website address. Everything is on screen as
text, so it works with the sound off. A soft tune made by this program (no copyrighted music) plays
under it.

How it works:  every frame is drawn with Pillow and piped into ffmpeg, which writes the .mp4.
Then the Reels API is used:  start an upload session -> upload the file -> finish and publish.

Run by .github/workflows/reel.yml once a week. A problem here never touches the website or the daily
posts: errors are printed as warnings and the run still ends normally.

    python -m pipeline.fbreel --preview            make the video only (reel-preview.mp4)
    python -m pipeline.fbreel                      make it and post it (skips if one went out this week)
    python -m pipeline.fbreel --force              post even if one went out this week
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
import wave
from array import array
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Callable, Iterator
from zoneinfo import ZoneInfo

import requests
from PIL import Image, ImageDraw

from . import present
from .fbimage import sans, serif, wrap
from .fbstory import (CREAM, DOT_OFF, FOREST, HEADER, INK, INK_SOFT, MAP, MAP_OFF, MAP_ON, ON_DARK, SAGE,
                      SHORT_FIELD, SITE_TEXT, STOPS, TERRA, themed,
                      _deadline_short, _diverse, _logo, _pill, _shadowed_card, _stipend_short)

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
LISTINGS = DATA / "listings.json"
REELS = DATA / "reels.json"
GRAPH = "https://graph.facebook.com/" + os.environ.get("FB_GRAPH_VERSION", "v26.0")
SITE_URL = "https://nareshkhanal.com.np/grad-assistantships-usa/"
ENG_URL = "https://nareshkhanal.com.np/engineering-assistantships-usa/"

W, H, FPS = 1080, 1920, 30
LEFT, RIGHT = 64, 940          # keep clear of the buttons Facebook draws down the right side and along the bottom
CW = RIGHT - LEFT
SAND = "#f3e7d6"

PICKS = 4                      # positions shown
NEW_MIN = 4                    # at least this many new positions in the week: "new this week", else "closing soon"
MIN_DAYS_TO_DEADLINE = 7
SOON_WINDOW_DAYS = 45
NO_REPEAT_DAYS = 28            # do not show the same position in two reels within four weeks
WEEK_GAP_DAYS = 2              # at least 2 days between reels (3 a week: Sunday, Tuesday, Thursday)
NEW_REEL_WEEKDAY = 6           # Sunday's reel shows "new this week"; the others show "closing soon" (Monday = 0)
ENG_WEEKDAYS = (1, 2)          # Tuesday's reel is engineering (Wednesday too, in case GitHub starts it after midnight)
AUDIO = True                   # the generated tune; False = silent reel

HOOK_S, MAP_S, CARD_S, CTA_S = 3.4, 4.6, 3.2, 3.6


# --------------------------------------------------------------------------- choosing
def choose(listings: list[dict], record: dict, today: date) -> tuple[str, list[dict], list[dict], int]:
    """Returns (kind, positions to show, open positions for the map, the number for the headline)."""
    from .fbspotlight import citizens_only, has_place, score
    listings = [x for x in listings if has_place(x)]
    iso = today.isoformat()
    cut = (today + timedelta(days=MIN_DAYS_TO_DEADLINE)).isoformat()
    hi = (today + timedelta(days=SOON_WINDOW_DAYS)).isoformat()
    week = (today - timedelta(days=7)).isoformat()
    open_ = [x for x in listings if x.get("category", "main") == "main" and (not x.get("deadline") or x["deadline"] >= iso)]
    usable = [x for x in open_ if (not x.get("deadline") or x["deadline"] >= cut) and not citizens_only(x)]

    seen: set[str] = set()
    since = (today - timedelta(days=NO_REPEAT_DAYS)).isoformat()
    for r in record.get("reels", []):
        if r.get("date", "") >= since:
            seen.update(r.get("positions", []))

    fresh = [x for x in usable if (x.get("first_seen") or "") >= week]
    if len(fresh) >= NEW_MIN and today.weekday() == NEW_REEL_WEEKDAY:
        kind, count = "new", len(fresh)
        pool = sorted(fresh, key=lambda x: (-score(x), x.get("deadline") or "9999", x.get("title", "")))
    else:
        soon = [x for x in usable if x.get("deadline") and x["deadline"] <= hi]
        kind, count = "soon", max(len(soon), 1)
        soon.sort(key=lambda x: (x["deadline"], -score(x)))
        rest = sorted((x for x in usable if x not in soon), key=lambda x: (-score(x), x.get("deadline") or "9999"))
        pool = soon + rest
    fresh_pool = [x for x in pool if x.get("id") not in seen]
    if len(fresh_pool) >= PICKS:
        pool = fresh_pool
    picks = _diverse(pool, PICKS)
    if kind == "soon":
        picks.sort(key=lambda x: x.get("deadline") or "9999")
    return kind, picks, open_, max(count, len(picks))


def caption(kind: str, picks: list[dict], count: int, n_open: int, today: date, site: str = "ag") -> str:
    from .facebook import hashtags, nice_date
    what, url = "MS & PhD positions", SITE_URL
    if site == "eng":
        from .fbeng import FIELD
        what, url = "MS & PhD engineering positions", ENG_URL
        tags = " ".join(["#Engineering", "#GradSchool", "#PhD"] + [FIELD[x["field"]][1] for x in picks if x.get("field") in FIELD])
    else:
        tags = hashtags(picks)
    if kind == "new":
        head = f"{count} new {what} this week, and {n_open} open right now."
    else:
        head = f"{count} {what} closing in the next few weeks."
    lines = []
    for i, x in enumerate(picks, 1):
        when = "apply by " + nice_date(x["deadline"]) if x.get("deadline") else "open until filled"
        where = ", ".join(p for p in [x.get("university"), x.get("state")] if p)
        lines.append(f"{i}. {x.get('title', '').strip()} ({where}), {when}")
    return "\n\n".join([head, "\n".join(lines),
                        f"All positions, free, with apply links:\n{url}",
                        "Know someone applying to grad school? Share this reel with them.",
                        tags])


# --------------------------------------------------------------------------- animation helpers
def clamp(x: float) -> float:
    return max(0.0, min(1.0, x))


def ease_out(x: float) -> float:
    return 1 - (1 - clamp(x)) ** 3


def ease_in(x: float) -> float:
    return clamp(x) ** 3


def pop(x: float) -> float:
    """Grows past 1 and settles back (a little bounce)."""
    x = clamp(x)
    if x in (0.0, 1.0):
        return x
    c1 = 1.70158
    c3 = c1 + 1
    return 1 + c3 * (x - 1) ** 3 + c1 * (x - 1) ** 2


def _gradient() -> Image.Image:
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
    return strip.resize((W, H))


class Slab:
    """A full-width horizontal strip of the video, drawn once and pasted onto many frames."""

    def __init__(self, base: Image.Image, y0: int, y1: int, draw: Callable[[Image.Image, ImageDraw.ImageDraw], None]):
        canvas = base.copy()
        draw(canvas, ImageDraw.Draw(canvas))
        self.y0, self.y1 = y0, y1
        self.img = canvas.crop((0, y0, W, y1))
        self.plain = base.crop((0, y0, W, y1))

    def put(self, frame: Image.Image, dx: int = 0, dy: int = 0, a: float = 1.0) -> None:
        if a <= 0.004:
            return
        img = self.img if a >= 0.996 else Image.blend(self.plain, self.img, a)
        frame.paste(img, (dx, self.y0 + dy))


def _ctext(d: ImageDraw.ImageDraw, cx: float, y: int, text: str, f, fill: str) -> None:
    d.text((cx - d.textlength(text, font=f) / 2, y), text, font=f, fill=fill)


def _lerp_hex(a: str, b: str, k: float) -> str:
    pa, pb = [int(a[i:i + 2], 16) for i in (1, 3, 5)], [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * k):02x}" for x, y in zip(pa, pb))


# --------------------------------------------------------------------------- the scenes
class Reel:
    def __init__(self, kind: str, picks: list[dict], on_map: list[dict], count: int, n_open: int, today: date):
        self.kind, self.picks, self.on_map, self.count, self.n_open, self.today = kind, picks, on_map, count, n_open, today
        self.base = self._base()
        self.scenes: list[tuple[float, float, Callable[[float, Image.Image], None]]] = []
        t = 0.0
        for dur, build in [(HOOK_S, self._hook())] + [(MAP_S, self._map_scene())] + \
                          [(CARD_S, self._card_scene(i)) for i in range(len(picks))] + [(CTA_S, self._cta())]:
            self.scenes.append((t, t + dur, build))
            t += dur
        self.duration = t
        self.frames = int(round(t * FPS))

    # ---- shared
    def _base(self) -> Image.Image:
        im = _gradient()
        d = ImageDraw.Draw(im)
        _logo(d, LEFT + 26, 252)
        d.text((LEFT + 70, 232), HEADER, font=sans(30, 800), fill=TERRA)
        day = (self.today.strftime("%b ") + str(self.today.day)).upper()
        d.text((RIGHT - d.textlength(day, font=sans(26, 600)), 236), day, font=sans(26, 600), fill=INK_SOFT)
        return im

    def render(self, i: int) -> Image.Image:
        t = i / FPS
        frame = self.base.copy()
        for start, end, scene in self.scenes:
            if start <= t < end or (i == self.frames - 1 and end >= self.duration - 1e-6):
                scene(min(t, end - 1e-3) - start, frame)
                break
        return frame

    def fade_out(self, frame: Image.Image, t: float, dur: float, fade: float = 0.35) -> None:
        a = clamp((dur - t) / fade)
        if a < 1:
            box = (0, 320, W, 1560)
            frame.paste(Image.blend(self.base.crop(box), frame.crop(box), a), box[:2])

    # ---- 1: the hook
    def _hook(self):
        b = self.base
        num, lines = str(self.count), (["new MS & PhD", "positions", "this week"] if self.kind == "new"
                                       else ["MS & PhD", "positions closing", "in weeks"])
        nf, tf = serif(330), serif(78)

        def draw_num(im, d):
            _ctext(d, (LEFT + RIGHT) / 2, 360, num, nf, FOREST)

        def draw_lines(im, d):
            for k, ln in enumerate(lines):
                _ctext(d, (LEFT + RIGHT) / 2, 800 + k * 100, ln, tf, INK)

        def draw_pill(im, d):
            label = "NEW THIS WEEK" if self.kind == "new" else "CLOSING SOON"
            f = sans(34, 800)
            w = int(d.textlength(label, font=f)) + 70
            _pill(d, int((LEFT + RIGHT) / 2 - w / 2), 1160, label, f, TERRA, "#ffffff", padx=35, h=70)

        def draw_sub(im, d):
            _ctext(d, (LEFT + RIGHT) / 2, 1290, f"{self.n_open} positions open right now", sans(34, 600), INK_SOFT)
            _ctext(d, (LEFT + RIGHT) / 2, 1344, "United States and Canada", sans(30, 400), INK_SOFT)

        parts = [(Slab(b, 350, 760, draw_num), 0.1), (Slab(b, 790, 1110, draw_lines), 0.55),
                 (Slab(b, 1140, 1250, draw_pill), 1.0), (Slab(b, 1270, 1410, draw_sub), 1.3)]

        def scene(t: float, frame: Image.Image) -> None:
            for slab, delay in parts:
                k = clamp((t - delay) / 0.5)
                slab.put(frame, dy=int((1 - ease_out(k)) * 60), a=ease_out(k))
            self.fade_out(frame, t, HOOK_S)
        return scene

    # ---- 2: the map
    def _map_scene(self):
        geo = json.loads(MAP.read_text(encoding="utf-8"))
        card_y = 400
        mw = CW - 36
        mh = int(mw * geo["h"] / geo["w"])
        card = (LEFT, card_y, RIGHT, card_y + mh + 36)
        mbox = (card[0] + 18, card[1] + 18, card[0] + 18 + mw, card[1] + 18 + mh)
        layer, spots = _map_parts(geo, mbox, self.on_map)
        spots.sort(key=lambda s: s[0])
        below = card[3] + 40
        tally: dict[str, int] = {}
        for x in self.on_map:
            f = x.get("field") or "Other related field"
            tally[f] = tally.get(f, 0) + 1
        rows = sorted(tally.items(), key=lambda kv: (-kv[1], kv[0]))[:3]

        def draw_label(im, d):
            d.text((LEFT, 338), "WHERE THEY ARE", font=sans(28, 800), fill=TERRA)

        def draw_card(im, d):
            _shadowed_card(im, card, 34)
            im.paste(layer, mbox[:2], layer)

        def draw_fields(im, d):
            y = below + 178
            for f, n in rows:
                color = present.field_style(f).get("color", "#647468")
                d.ellipse((LEFT, y + 10, LEFT + 26, y + 36), fill=color)
                d.text((LEFT + 44, y), SHORT_FIELD.get(f, f), font=sans(34, 600), fill=INK)
                cnt = str(n)
                d.text((RIGHT - d.textlength(cnt, font=sans(36, 800)), y - 2), cnt, font=sans(36, 800), fill=color)
                y += 52

        label = Slab(self.base, 320, 378, draw_label)
        cardslab = Slab(self.base, card_y - 22, card[3] + 50, draw_card)
        fields = Slab(self.base, below + 160, below + 178 + 52 * max(1, len(rows)) + 20, draw_fields)
        nf, tf = serif(150), serif(46)
        count_y = below

        def scene(t: float, frame: Image.Image) -> None:
            label.put(frame, a=ease_out(t / 0.4))
            k = ease_out((t - 0.1) / 0.55)
            cardslab.put(frame, dy=int((1 - k) * 90), a=k)
            d = ImageDraw.Draw(frame)
            # dots pop in from west to east
            n = len(spots)
            for j, (cx, cy, rad) in enumerate(spots):
                start = 0.7 + j * (2.2 / max(n, 1))
                k = (t - start) / 0.45
                if k <= 0:
                    continue
                r = rad * 1.25 * pop(k)
                x, y = mbox[0] + cx, mbox[1] + cy
                if k < 1.6:   # a ring that spreads out and fades into the map colour
                    rr = r + 34 * (k / 1.6)
                    d.ellipse((x - rr, y - rr, x + rr, y + rr), outline=_lerp_hex(TERRA, MAP_ON, clamp(k / 1.6)), width=4)
                d.ellipse((x - r, y - r, x + r, y + r), fill=TERRA, outline="#ffffff", width=3)
            # the counter
            if t > 0.7:
                val = round(self.n_open * ease_out((t - 0.7) / 2.4))
                s = str(val)
                d.text((LEFT, count_y), s, font=nf, fill=FOREST)
                nw = d.textbbox((0, 0), str(self.n_open), font=nf)[2]
                d.text((LEFT + nw + 44, count_y + 22), "positions open", font=tf, fill=INK)
                d.text((LEFT + nw + 44, count_y + 78), "right now", font=tf, fill=INK)
            fields.put(frame, a=ease_out((t - 2.9) / 0.5))
            self.fade_out(frame, t, MAP_S)
        return scene

    # ---- 3: one card per position
    def _card_scene(self, i: int):
        x = self.picks[i]
        n = len(self.picks)
        color = present.field_style(x.get("field")).get("color", "#647468")
        pad = 46
        left = LEFT + pad + 8
        tf, lh = serif(66), 84
        probe = ImageDraw.Draw(Image.new("RGB", (8, 8)))
        title = wrap(probe, x.get("title", ""), tf, RIGHT - left - pad, 5)
        has_dl = bool(x.get("deadline"))
        height = 250 + len(title) * lh + 30 + (290 if has_dl else 335)
        top = 380 + max(0, (960 - height) // 2)
        card = (LEFT, top, RIGHT, top + height)

        def draw(im, d):
            _shadowed_card(im, card, 40)
            d = ImageDraw.Draw(im)
            d.rounded_rectangle((card[0], card[1] + 30, card[0] + 16, card[3] - 30), radius=8, fill=color)
            cx, y = left, card[1]
            tag = "NEW THIS WEEK" if self.kind == "new" else "CLOSING SOON"
            _pill(d, cx, y + 38, tag, sans(24, 800), TERRA, "#ffffff", padx=18, h=48)
            pg = f"{i + 1} / {n}"
            d.text((card[2] - pad - d.textlength(pg, font=sans(30, 600)), y + 46), pg, font=sans(30, 600), fill=INK_SOFT)
            px = cx
            px += _pill(d, px, y + 112, present.degree_label(x.get("degree")), sans(26, 800), FOREST, "#ffffff", padx=18, h=48) + 12
            st = _stipend_short(x)
            if st:
                px += _pill(d, px, y + 112, st, sans(26, 800), "#fde6d9", "#9b3d12", padx=18, h=48) + 12
            if x.get("international") == "Open to international applicants":
                _pill(d, px, y + 112, "International OK", sans(26, 800), SAGE, FOREST, padx=18, h=48)
            fld = SHORT_FIELD.get(x.get("field"), x.get("field") or "")
            d.ellipse((cx, y + 196, cx + 22, y + 218), fill=color)
            d.text((cx + 36, y + 190), fld.upper(), font=sans(28, 800), fill=color)
            ty = y + 250
            for ln in title:
                d.text((cx, ty), ln, font=tf, fill=INK)
                ty += lh
            uy = ty + 30
            uni = wrap(d, x.get("university", ""), sans(38, 600), card[2] - cx - pad, 1)
            d.text((cx, uy), uni[0] if uni else "", font=sans(38, 600), fill=INK)
            loc = ", ".join(p for p in [x.get("state"), x.get("country")] if p)
            d.text((cx, uy + 54), loc, font=sans(32, 400), fill=INK_SOFT)
            d.line((cx, uy + 118, card[2] - pad, uy + 118), fill=SAND, width=3)
            if has_dl:
                dl = date.fromisoformat(x["deadline"])
                d.text((cx, uy + 140), "APPLY BY", font=sans(24, 800), fill=INK_SOFT)
                d.text((cx, uy + 174), present.nice_date(x["deadline"], with_year=True), font=serif(60), fill=FOREST)
                days = (dl - self.today).days
                if 0 < days <= 60:
                    lab = f"{days} days left"
                    f = sans(32, 800)
                    w = int(d.textlength(lab, font=f)) + 52
                    _pill(d, card[2] - pad - w, uy + 186, lab, f, "#fde6d9", "#9b3d12", padx=26, h=56)
            else:
                d.text((cx, uy + 140), "DEADLINE", font=sans(24, 800), fill=INK_SOFT)
                d.text((cx, uy + 174), "Open until filled", font=serif(60), fill=FOREST)
                d.text((cx, uy + 252), "Email the advisor soon", font=sans(30, 400), fill=INK_SOFT)

        slab = Slab(self.base, card[1] - 40, card[3] + 50, draw)
        dots_y = 1430

        def scene(t: float, frame: Image.Image) -> None:
            if t < 0.5:
                dx = int((1 - ease_out(t / 0.5)) * W)
            elif t > CARD_S - 0.4:
                dx = -int(ease_in((t - (CARD_S - 0.4)) / 0.4) * W)
            else:
                dx = 0
            slab.put(frame, dx=dx)
            d = ImageDraw.Draw(frame)
            gap = 34
            x0 = (LEFT + RIGHT) / 2 - (n * gap) / 2 + gap / 2
            for j in range(n):
                on = j == i
                r = 10 if on else 7
                d.ellipse((x0 + j * gap - r, dots_y - r, x0 + j * gap + r, dots_y + r), fill=TERRA if on else DOT_OFF)
        return scene

    # ---- 4: the address
    def _cta(self):
        b = self.base
        cx = (LEFT + RIGHT) / 2

        def draw_head(im, d):
            _ctext(d, cx, 470, "Every position,", serif(88), FOREST)
            _ctext(d, cx, 580, "free to browse.", serif(88), FOREST)
            _ctext(d, cx, 720, "Filter by field, state and degree", sans(36, 600), INK_SOFT)

        def draw_card(im, d):
            box = (LEFT, 860, RIGHT, 1030)
            _shadowed_card(im, box, 80, fill=FOREST)
            d = ImageDraw.Draw(im)
            size = 36
            for size in (36, 34, 32, 30, 28):
                uf = sans(size, 800)
                if d.textlength(SITE_TEXT, font=uf) <= CW - 50:
                    break
            _ctext(d, cx, 920, SITE_TEXT, sans(size, 800), "#ffffff")
            _ctext(d, cx, 975, "Updated every morning  ·  no sign-up", sans(26, 600), ON_DARK)

        def draw_follow(im, d):
            label = "Follow this page for new positions"
            f = sans(32, 800)
            w = int(d.textlength(label, font=f)) + 80
            _pill(d, int(cx - w / 2), 1150, label, f, TERRA, "#ffffff", padx=40, h=76)

        head, card, follow = Slab(b, 440, 790, draw_head), Slab(b, 830, 1060, draw_card), Slab(b, 1130, 1250, draw_follow)

        def scene(t: float, frame: Image.Image) -> None:
            for slab, delay in ((head, 0.0), (card, 0.5), (follow, 1.0)):
                k = clamp((t - delay) / 0.5)
                slab.put(frame, dy=int((1 - ease_out(k)) * 60), a=ease_out(k))
            self.fade_out(frame, t, CTA_S, fade=0.3)
        return scene


def _map_parts(geo: dict, box: tuple[int, int, int, int], positions: list[dict]):
    """The map without dots (an RGBA layer) and the dot positions [(x, y, radius)] inside the box."""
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
    spots = []
    for r in geo["regions"]:
        n = counts.get(r["name"], 0)
        if n and 0 <= ox + r["x"] * s <= bw and 0 <= oy + r["y"] * s <= bh:
            spots.append((ox + r["x"] * s, oy + r["y"] * s, 8 + 3.4 * math.sqrt(n)))
    return layer, spots


# --------------------------------------------------------------------------- the tune
def make_audio(path: Path, seconds: float, seed: int = 7) -> None:
    """A gentle original tune: soft chords underneath, a pentatonic pluck on top. Written as a 48 kHz stereo WAV.
    It is made from sine waves by this program, so there is nothing to license."""
    sr = 48000
    n = int(seconds * sr)
    left, right = [0.0] * n, [0.0] * n
    rnd = random.Random(seed)
    hz = lambda midi: 440.0 * 2 ** ((midi - 69) / 12)
    chords = [(48, 52, 55), (45, 48, 52), (53, 57, 60), (43, 47, 50)]       # C, Am, F, G
    seg = seconds / len(chords)
    for ci, ch in enumerate(chords):
        a, b = max(0.0, ci * seg - 0.8), min(seconds, (ci + 1) * seg + 0.8)
        for note in ch:
            f = hz(note + 12)
            for k in range(int(a * sr), min(n, int(b * sr))):
                t = k / sr
                env = math.sin(math.pi * clamp((t - a) / (b - a))) ** 2
                v = 0.040 * env * (math.sin(2 * math.pi * f * t) + 0.25 * math.sin(4 * math.pi * f * t))
                left[k] += v
                right[k] += v
    step = 0.375
    pat = [0, 1, 2, 1, 3, 2, 1, 2]
    for j in range(int(seconds / step)):
        t0 = j * step + 0.1
        ch = chords[min(len(chords) - 1, int(t0 / seg))]
        tones = [ch[0] + 24, ch[1] + 24, ch[2] + 24, ch[0] + 36]
        if rnd.random() < 0.18:
            continue
        f = hz(tones[pat[j % len(pat)]])
        pan = 0.35 if j % 2 else -0.35
        gl, gr = 1 - max(0, pan), 1 + min(0, pan)
        for k in range(int(t0 * sr), min(n, int((t0 + 0.8) * sr))):
            t = k / sr - t0
            env = math.exp(-t * 5.5) * min(1.0, t / 0.006)
            v = 0.10 * env * (math.sin(2 * math.pi * f * t) + 0.30 * math.sin(4 * math.pi * f * t) + 0.08 * math.sin(6 * math.pi * f * t))
            left[k] += v * gl
            right[k] += v * gr
    fade_in, fade_out = 0.6, 1.4
    buf = array("h")
    for k in range(n):
        t = k / sr
        g = min(1.0, t / fade_in) * min(1.0, (seconds - t) / fade_out)
        for ch in (left, right):
            buf.append(int(max(-1.0, min(1.0, ch[k] * g)) * 32000))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(buf.tobytes())


# --------------------------------------------------------------------------- the video file
def encode(frames: Iterator[Image.Image], out: Path, size: tuple[int, int], audio: Path | None, seconds: float) -> None:
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg is not installed")
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{size[0]}x{size[1]}",
           "-r", str(FPS), "-i", "-"]
    if audio:
        cmd += ["-i", str(audio)]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p", "-profile:v", "high",
            "-g", str(FPS * 2), "-keyint_min", str(FPS * 2), "-sc_threshold", "0", "-r", str(FPS)]
    if audio:
        cmd += ["-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2", "-t", f"{seconds:.3f}"]
    cmd += ["-movflags", "+faststart", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        for fr in frames:
            proc.stdin.write(fr.tobytes())
        proc.stdin.close()
    except BrokenPipeError:
        pass
    err = proc.stderr.read().decode("utf-8", "replace")
    proc.stderr.close()
    if proc.wait() != 0:
        raise RuntimeError(f"ffmpeg failed: {err[-400:]}")


def make_video(reel: Reel, out: Path) -> Path:
    with tempfile.TemporaryDirectory() as tmp:
        wav = None
        if AUDIO:
            wav = Path(tmp) / "tune.wav"
            make_audio(wav, reel.duration)
        encode((reel.render(i) for i in range(reel.frames)), out, (W, H), wav, reel.duration)
    return out


# --------------------------------------------------------------------------- posting
def _fail(r: requests.Response, what: str) -> RuntimeError:
    try:
        err = r.json().get("error", {})
    except ValueError:
        err = {}
    return RuntimeError(f"Facebook ({what}) said {r.status_code}: {err.get('message') or r.text[:300]}")


def post_reel(graph: str, page_id: str, token: str, mp4: Path, description: str, wait: float = 240.0) -> str:
    """Start a session, upload the file, publish. Returns the video id."""
    r = requests.post(f"{graph}/{page_id}/video_reels", data={"upload_phase": "start", "access_token": token}, timeout=60)
    body = r.json() if r.headers.get("content-type", "").startswith("application/json") or r.text.startswith("{") else {}
    if r.status_code != 200 or not body.get("video_id"):
        raise _fail(r, "start")
    video_id, upload_url = str(body["video_id"]), body.get("upload_url") or f"https://rupload.facebook.com/video-upload/v26.0/{body['video_id']}"
    data = mp4.read_bytes()
    last = None
    for attempt in (1, 2):
        r = requests.post(upload_url, headers={"Authorization": f"OAuth {token}", "offset": "0", "file_size": str(len(data)),
                                               "Content-Type": "application/octet-stream"}, data=data, timeout=300)
        if r.status_code == 200 and "true" in r.text.lower():
            break
        last = _fail(r, "upload")
        time.sleep(5)
    else:
        raise last
    r = requests.post(f"{graph}/{page_id}/video_reels",
                      data={"upload_phase": "finish", "video_id": video_id, "video_state": "PUBLISHED",
                            "description": description, "access_token": token}, timeout=120)
    if r.status_code != 200:
        raise _fail(r, "publish")
    end = time.time() + wait                  # processing takes a minute or two; report a failure if Facebook gives one
    while time.time() < end:
        time.sleep(10)
        try:
            s = requests.get(f"{graph}/{video_id}", params={"fields": "status", "access_token": token}, timeout=60).json()
        except (requests.RequestException, ValueError):
            continue
        status = (s.get("status") or {}).get("video_status")
        if status == "error":
            raise RuntimeError("Facebook could not process the reel: " + json.dumps(s.get("status"))[:300])
        if status == "ready":
            break
    return video_id


def run(listings: list[dict], record: dict, today: date, graph: str, page_id: str, token: str,
        preview: bool = False, out: Path | None = None, force: bool = False, site: str = "ag") -> bool:
    """Make (and post) this week's reel. Updates record["reels"]. Returns True when a reel was posted."""
    last = max((r.get("date", "") for r in record.get("reels", [])), default="")
    if not preview and not force and last and (today - date.fromisoformat(last)).days < WEEK_GAP_DAYS:
        print(f"Facebook reel: one was posted on {last}; waiting for the next reel day.")
        return False
    kind, picks, on_map, count = choose(listings, record, today)
    if not picks:
        print("Facebook reel: nothing to show.")
        return False
    n_open = len(on_map)
    path = out or (ROOT / "reel-preview.mp4" if preview else Path(tempfile.gettempdir()) / "reel.mp4")
    started = time.time()
    with themed(site, sys.modules[__name__]):
        reel = Reel(kind, picks, on_map, count, n_open, today)
        make_video(reel, path)
    print(f"Facebook reel ({site}, {kind}, {len(picks)} positions, {reel.duration:.1f}s): video made in {time.time() - started:.0f}s, "
          f"{path.stat().st_size / 1e6:.1f} MB -> {path}")
    if preview:
        return False
    vid = post_reel(graph, page_id, token, path, caption(kind, picks, count, n_open, today, site))
    record["reels"] = ([{"date": today.isoformat(), "kind": kind, "site": site, "video_id": vid, "positions": [x.get("id") for x in picks]}]
                       + record.get("reels", []))[:60]
    print(f"Facebook reel posted ({vid}).")
    return True


def _load(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", action="store_true", help="make the video only, do not post it")
    ap.add_argument("--force", action="store_true", help="post even if a reel already went out this week")
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--site", choices=["auto", "ag", "eng"], default="auto", help="auto = Tuesday engineering, else ag/forestry")
    args = ap.parse_args(argv)
    today = datetime.now(ZoneInfo("America/New_York")).date()
    site = args.site if args.site != "auto" else ("eng" if today.weekday() in ENG_WEEKDAYS else "ag")
    listings = []
    if site == "eng":
        from .instagram import load_listings
        listings = load_listings("eng")
        if not listings:
            print("Facebook reel: the engineering positions could not be read, so this one is ag/forestry.")
            site = "ag"
    if site == "ag":
        listings = _load(LISTINGS, {}).get("listings", [])
    record = _load(REELS, {"reels": []})
    page_id, token = os.environ.get("FB_PAGE_ID", "").strip(), os.environ.get("FB_PAGE_TOKEN", "").strip()
    preview = args.preview or not (page_id and token)
    if preview and not args.preview:
        print("Facebook reel: FB_PAGE_ID or FB_PAGE_TOKEN is not set, so the video is made but not posted.")
    try:
        if run(listings, record, today, GRAPH, page_id, token, preview=preview, out=args.out, force=args.force, site=site):
            REELS.write_text(json.dumps(record, indent=1, ensure_ascii=False), encoding="utf-8")
    except Exception as e:  # noqa: BLE001 - a reel problem must never break anything else
        print(f"::warning::Facebook reel skipped: {e}", file=sys.stderr)
        print(f"Facebook reel: skipped ({e}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
