"""Tall picture (1080 x 1350, 4:5, the biggest Instagram shows in the feed) for one position.
Green for ag/forestry, steel blue for engineering, in the style of the daily Facebook picture."""
from __future__ import annotations

import io
from datetime import date

from PIL import Image, ImageDraw

from .tags import FOLLOW
from . import present
from .fbimage import GOLD, GOLD_WASH, INK, INK_SOFT, LICHEN, PAPER, H, W, sans, serif, short_degree, wrap
import random
import math

PAD = 84
THEMES = {
    "ag": {"bg": "#1f4231", "ring": "#3b6d53", "pill": "#2d5a43", "sub": "Forestry, agriculture and natural resources",
           "site": "nareshkhanal.com.np/grad-assistantships-usa"},
    "eng": {"bg": "#1b3047", "ring": "#35577a", "pill": "#2b4a6b", "sub": "Engineering",
            "site": "nareshkhanal.com.np/engineering-assistantships-usa"},
}


def _rings(d: ImageDraw.ImageDraw, cx: int, cy: int, rmax: int, seed: int, color: str) -> None:
    rnd = random.Random(seed)
    r = 18
    while r < rmax:
        r += rnd.randint(14, 30)
        wob = [rnd.uniform(-1, 1) for _ in range(5)]
        pts = []
        for i in range(181):
            a = i / 180 * 2 * math.pi
            k = 1 + 0.035 * sum(wob[j] * math.sin((j + 2) * a + j) for j in range(5)) * (r / rmax)
            pts.append((cx + r * k * math.cos(a), cy + r * 0.94 * k * math.sin(a)))
        d.line(pts, fill=color, width=3 if rnd.random() < 0.8 else 6, joint="curve")


def make_card(kind: str, x: dict, today: date) -> bytes:
    t = THEMES[kind]
    im = Image.new("RGB", (W, H), t["bg"])
    d = ImageDraw.Draw(im)
    _rings(d, W - 110, 230, 520, sum(map(ord, x.get("id", "x"))), t["ring"])

    d.text((PAD, 82), "Grad Assistantships", font=serif(34), fill=GOLD)
    d.text((PAD, 126), t["sub"], font=sans(26, 400), fill=LICHEN)

    # degree pill + field
    y = 230
    pill = short_degree(x.get("degree"))
    pw = d.textlength(pill, font=sans(28, 800)) + 40
    d.rounded_rectangle([PAD, y, PAD + pw, y + 50], radius=25, fill=GOLD)
    d.text((PAD + 20, y + 8), pill, font=sans(28, 800), fill=INK)
    field = (x.get("field") or "").replace("Other related field", "")
    if field:
        fl = wrap(d, field, sans(26, 600), W - 2 * PAD - pw - 20, 1)
        d.text((PAD + pw + 20, y + 10), fl[0], font=sans(26, 600), fill=LICHEN)

    # title (shrinks for long titles)
    y += 86
    for size, n in ((62, 4), (52, 5), (44, 6)):
        lines = wrap(d, x.get("title", "").strip(), serif(size), W - 2 * PAD, n)
        if not lines or not lines[-1].endswith("…"):
            break
    for ln in lines:
        d.text((PAD, y), ln, font=serif(size), fill=PAPER)
        y += int(size * 1.2)
    where = ", ".join(p for p in [x.get("university"), x.get("state") or x.get("country")] if p)
    if where:
        y += 14
        for ln in wrap(d, where, sans(32, 600), W - 2 * PAD, 2):
            d.text((PAD, y), ln, font=sans(32, 600), fill=LICHEN)
            y += 42

    # facts card
    rows = []
    fund, _ = present.funding_message(x)
    if fund != "Funding not mentioned":
        rows.append(("Funding", fund))
    elig, _ = present.eligibility_message(x)
    if elig != "Not stated":
        rows.append(("Who can apply", elig))
    if x.get("deadline"):
        dl = date.fromisoformat(x["deadline"])
        rows.append(("Deadline", f"{dl.strftime('%B')} {dl.day}, {dl.year}"))
    else:
        rows.append(("Deadline", "Open until filled, apply soon"))
    if x.get("start_term"):
        st = x["start_term"]
        try:
            sd = date.fromisoformat(st)
            st = f"{sd.strftime('%B')} {sd.year}"
        except ValueError:
            pass
        rows.append(("Start", st))
    band_top = H - 170
    top = max(y + 40, 700)
    inner = W - 2 * PAD - 64
    body = []
    for label, val in rows:
        vl = wrap(d, val, sans(30, 600), inner, 2)
        body.append((label, vl))
    h = 30 + sum(34 + 40 * len(vl) + 22 for _, vl in body) + 8
    while body and top + h > band_top - 30:      # drop the last rows if space runs out
        label, vl = body.pop()
        h -= 34 + 40 * len(vl) + 22
    d.rounded_rectangle([PAD, top, W - PAD, top + h], radius=26, fill=PAPER)
    cy = top + 30
    for label, vl in body:
        d.text((PAD + 32, cy), label.upper(), font=sans(22, 800), fill=INK_SOFT)
        cy += 34
        for ln in vl:
            d.text((PAD + 32, cy), ln, font=sans(30, 600), fill=INK)
            cy += 40
        cy += 22

    # bottom band
    d.rectangle([0, band_top, W, H], fill=GOLD)
    d.text((PAD, band_top + 32), "How to apply: link in bio", font=serif(46), fill=INK)
    d.text((PAD, band_top + 100), FOLLOW, font=sans(28, 600), fill=INK)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()
