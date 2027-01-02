"""Draw the picture that goes with each Facebook post (1080 x 1350, the size Facebook shows in full)."""
from __future__ import annotations

import math
import random
from datetime import date
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .tags import FOLLOW

FONTS = Path(__file__).resolve().parent.parent / "assets" / "fonts"
W, H = 1080, 1350
PAD = 84

SPRUCE_DEEP = "#1f4231"
SPRUCE = "#2d5a43"
LICHEN = "#e9efe2"
PAPER = "#fcfcf9"
INK = "#1e2b24"
INK_SOFT = "#55645b"
GOLD = "#e2a52a"
GOLD_WASH = "#fbefd3"
RING = "#3b6d53"


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / name), size)


def serif(size):
    return font("YoungSerif.ttf", size)


def sans(size, weight=400):
    return font(f"PublicSans-{weight}.ttf", size)


def wrap(draw: ImageDraw.ImageDraw, text: str, f, width: int, max_lines: int) -> list[str]:
    words, lines, line = text.split(), [], ""
    for w in words:
        test = (line + " " + w).strip()
        if draw.textlength(test, font=f) <= width:
            line = test
            continue
        if line:
            lines.append(line)
        line = w
        if len(lines) == max_lines:
            break
    if line and len(lines) < max_lines:
        lines.append(line)
    if len(lines) == max_lines and " ".join(lines) != " ".join(words):
        last = lines[-1]
        while last and draw.textlength(last + "…", font=f) > width:
            last = last.rsplit(" ", 1)[0] if " " in last else last[:-1]
        lines[-1] = last.rstrip(",;:–- ") + "…"
    return lines


def tree_rings(draw: ImageDraw.ImageDraw, cx: int, cy: int, rmax: int, seed: int) -> None:
    """Wobbly growth rings, slightly different every day."""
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
        draw.line(pts, fill=RING, width=3 if rnd.random() < 0.8 else 6, joint="curve")


def short_degree(d: str) -> str:
    return {"Graduate (unspecified)": "Graduate", "MS or PhD": "MS / PhD"}.get(d or "", d or "Graduate")


def nice_deadline(x: dict) -> str:
    if x.get("deadline"):
        d = date.fromisoformat(x["deadline"])
        return f"Apply by {d.strftime('%b')} {d.day}"
    return "Rolling review"


def make_image(featured: list[dict], count: int, total_open: int, today: date, first: bool, out: Path,
               max_in_post: int = 8) -> Path:
    im = Image.new("RGB", (W, H), SPRUCE_DEEP)
    d = ImageDraw.Draw(im)

    # header band with tree rings
    tree_rings(d, W - 120, 250, 520, seed=today.toordinal())
    d.text((PAD, 82), "Grad Assistantships", font=serif(34), fill=GOLD)
    d.text((PAD, 126), "Forestry, agriculture and natural resources", font=sans(26, 400), fill=LICHEN)

    big = str(count)
    bf = serif(200)
    d.text((PAD - 6, 150), big, font=bf, fill=PAPER)
    bw = d.textlength(big, font=bf)
    line1 = "open MS & PhD" if first else ("new MS & PhD" if count != 1 else "new MS or PhD")
    line2 = "positions right now" if first else ("positions today" if count != 1 else "position today")
    d.text((PAD + bw + 22, 200), line1, font=serif(54), fill=PAPER)
    d.text((PAD + bw + 22, 266), line2, font=serif(54), fill=PAPER)
    d.text((PAD, 428), f"{today.strftime('%A')}, {today.strftime('%B')} {today.day}, US and Canada",
           font=sans(28, 600), fill=LICHEN)

    # up to three position cards
    y = 488
    card_w = W - 2 * PAD
    inner = card_w - 60
    shown = 0
    for x in featured[:3]:
        tf = serif(32)
        lines = wrap(d, x.get("title", ""), tf, inner, 2)
        h = 26 + 38 + 14 + len(lines) * 40 + 8 + 30 + 26
        d.rounded_rectangle([PAD, y, PAD + card_w, y + h], radius=24, fill=PAPER)
        cy = y + 26
        # degree pill on the left, deadline tag on the right
        pill = short_degree(x.get("degree"))
        pw = d.textlength(pill, font=sans(22, 800)) + 32
        d.rounded_rectangle([PAD + 30, cy, PAD + 30 + pw, cy + 38], radius=19, fill=SPRUCE)
        d.text((PAD + 46, cy + 6), pill, font=sans(22, 800), fill=PAPER)
        tag = nice_deadline(x) + (", funded" if x.get("funding_status") == "Funded" else "")
        tw = d.textlength(tag, font=sans(22, 800)) + 28
        d.rounded_rectangle([PAD + card_w - 30 - tw, cy, PAD + card_w - 30, cy + 38], radius=10, fill=GOLD_WASH)
        d.text((PAD + card_w - 30 - tw + 14, cy + 6), tag, font=sans(22, 800), fill="#8a5a00")
        field = (x.get("field") or "").replace("Other related field", "Related field")
        room = inner - pw - tw - 40
        if field and room > 80:
            fl = wrap(d, field, sans(22, 600), room, 1)
            d.text((PAD + 30 + pw + 14, cy + 7), fl[0] if fl else "", font=sans(22, 600), fill=INK_SOFT)
        ty = cy + 38 + 14
        for ln in lines:
            d.text((PAD + 30, ty), ln, font=tf, fill=INK)
            ty += 40
        where = ", ".join(p for p in [x.get("university"), x.get("state")] if p)
        if where:
            d.text((PAD + 30, ty + 8), wrap(d, where, sans(25, 400), inner, 1)[0], font=sans(25, 400), fill=INK_SOFT)
        y += h + 16
        shown += 1

    more = count - shown
    if more > 0 and y + 44 < H - 140:
        where = "listed in this post" if count <= max_in_post else "on the website"
        d.text((PAD, y + 4), f"+ {more} more {where}", font=sans(28, 600), fill=LICHEN)

    # footer
    d.rectangle([0, H - 140, W, H], fill=GOLD)
    d.text((PAD, H - 116), FOLLOW, font=serif(40), fill=SPRUCE_DEEP)
    d.text((PAD, H - 62), f"{total_open} open now: nareshkhanal.com.np/grad-assistantships-usa", font=sans(28, 600), fill=SPRUCE_DEEP)

    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out, "PNG", optimize=True)
    return out
