"""Give every position its own web page, so it can be shared and found on Google.

For each position this writes:
    p/<id>/index.html   a page with the details, share buttons and similar positions
    p/<id>/share.png    the 1200 x 630 picture LinkedIn, Facebook, X and WhatsApp show in a preview
plus sitemap.xml (a list of all pages, for Google).

When a position leaves the list, its page stays for a while and says it is no longer listed, so links
people shared keep working. It is deleted after config.KEEP_CLOSED_PAGES_DAYS.

Runs at the end of every daily update (pipeline/run.py). A problem here never stops the data update.
"""
from __future__ import annotations

import html
import io
import json
import os
import shutil
import subprocess
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import quote, urlencode

from PIL import Image, ImageDraw

from . import config, fbimage, mailer, present, store
from .searchtitle import search_title

PAGES = Path("p")
SITEMAP = Path("sitemap.xml")
CLOSED = store.DATA / "closed.json"
SITE = config.SITE_URL
ASSET_VERSION = "7"
KEEP_FIELDS = ("id", "title", "university", "department", "advisor", "city", "state", "country", "degree", "field",
               "topics", "funding_status", "funding", "stipend", "tuition", "deadline", "deadline_note", "start_term",
               "international", "how_to_apply", "summary", "url", "sources", "first_seen", "last_checked", "category")

esc = html.escape


# --------------------------------------------------------------------------- share picture
OG_W, OG_H = 1200, 630


# share-picture colours: the website's "sunrise meadow" palette
INK, INK_SOFT, FOREST, TERRA = "#2a2118", "#6c5d4f", "#2f6b46", "#e0703c"


def _meadow_background() -> Image.Image:
    """Peach in the top-left fading to sage in the bottom-right, with faint tree rings on the right."""
    top, bottom = (255, 231, 210), (227, 240, 220)
    grad = Image.linear_gradient("L").resize((OG_W, OG_H))          # 0 at the top, 255 at the bottom
    diag = Image.linear_gradient("L").rotate(90, expand=True).resize((OG_W, OG_H))
    mix = Image.blend(grad, diag, 0.5)
    im = Image.composite(Image.new("RGB", (OG_W, OG_H), bottom), Image.new("RGB", (OG_W, OG_H), top), mix)
    return im


def _rings(d: ImageDraw.ImageDraw, cx: int, cy: int, rmax: int, seed: int, color: str) -> None:
    import math
    import random
    rnd = random.Random(seed)
    r = 18
    while r < rmax:
        r += rnd.randint(16, 32)
        wob = [rnd.uniform(-1, 1) for _ in range(5)]
        pts = []
        for i in range(181):
            a = i / 180 * 2 * math.pi
            k = 1 + 0.035 * sum(wob[j] * math.sin((j + 2) * a + j) for j in range(5)) * (r / rmax)
            pts.append((cx + r * k * math.cos(a), cy + r * 0.94 * k * math.sin(a)))
        d.line(pts, fill=color, width=3, joint="curve")


def share_picture(x: dict, follow: bool = False) -> bytes:
    """Draw the preview picture for one position (PNG bytes). No dates that change daily, so the file stays put.
    follow=True adds the small "follow" label, for the picture posted on the Facebook page."""
    im = _meadow_background()
    d = ImageDraw.Draw(im)
    _rings(d, OG_W - 60, OG_H // 2 + 20, 400, seed=int(x["id"][:6], 16), color="#e9d8c2")
    color = present.field_style(x.get("field")).get("color", "#647468")
    d.rectangle([0, 0, 16, OG_H], fill=color)

    pad = 76
    d.text((pad, 56), "Grad Assistantships USA", font=fbimage.serif(30), fill=TERRA)
    # degree pill + field
    pill = present.degree_label(x.get("degree"))
    pf = fbimage.sans(24, 800)
    pw = d.textlength(pill, font=pf) + 36
    d.rounded_rectangle([pad, 116, pad + pw, 116 + 44], radius=22, fill=FOREST)
    d.text((pad + 18, 123), pill, font=pf, fill="#ffffff")
    field = (x.get("field") or "").replace("Other related field", "Related field")
    if field:
        line = fbimage.wrap(d, field, fbimage.sans(25, 600), OG_W - 2 * pad - pw - 30, 1)
        d.text((pad + pw + 18, 125), line[0] if line else "", font=fbimage.sans(25, 600), fill=color)

    # title: as large as fits in three lines
    width = OG_W - 2 * pad - 40
    for size in (60, 54, 48, 44):
        tf = fbimage.serif(size)
        lines = fbimage.wrap(d, x.get("title", ""), tf, width, 3)
        if len(lines) < 3 or size == 44:
            break
    y = 196
    for ln in lines:
        d.text((pad, y), ln, font=tf, fill=INK)
        y += int(size * 1.2)
    where = ", ".join(p for p in [x.get("university"), x.get("state")] if p)
    if where:
        d.text((pad, y + 12), fbimage.wrap(d, where, fbimage.sans(30, 400), width, 1)[0],
               font=fbimage.sans(30, 400), fill=INK_SOFT)

    # bottom chips
    chips = []
    if x.get("deadline"):
        chips.append(("Apply by " + present.nice_date(x["deadline"]), "#fde6d9", "#9b3d12"))
    else:
        chips.append((present.deadline_info(x, date.today())["label"], "#fde6d9", "#9b3d12"))
    head, _ = present.funding_message(x)
    if x.get("stipend") or x.get("funding_status") in ("Funded", "Partially funded"):
        pay = f"Stipend: {x['stipend']}" if x.get("stipend") else ""
        short = next((t for t in (head, pay, x.get("stipend") or "") if t and len(t) <= 42), "Funded")
        chips.append((short, "#ffffff", FOREST))
    if x.get("international") == "Open to international applicants":
        chips.append(("International students can apply", "#ffffff", FOREST))
    cx, cy, cf = pad, OG_H - 118, fbimage.sans(23, 800)
    for text, bg, fg in chips:
        w = d.textlength(text, font=cf) + 36
        if cx + w > OG_W - pad and text.startswith("International"):
            text = "International OK"      # a long stipend leaves less room
            w = d.textlength(text, font=cf) + 36
        if cx + w > OG_W - pad:
            break
        d.rounded_rectangle([cx, cy, cx + w, cy + 46], radius=12, fill=bg)
        d.text((cx + 18, cy + 9), text, font=cf, fill=fg)
        cx += w + 12
    d.text((pad, OG_H - 50), SITE.replace("https://", "").rstrip("/"), font=fbimage.sans(21, 400), fill="#8a7a69")
    if follow:
        from .tags import FOLLOW_SHORT
        ff = fbimage.sans(24, 800)
        w = d.textlength(FOLLOW_SHORT, font=ff) + 44
        d.rounded_rectangle([OG_W - pad - w, OG_H - 64, OG_W - pad, OG_H - 18], radius=23, fill=TERRA)
        d.text((OG_W - pad - w + 22, OG_H - 56), FOLLOW_SHORT, font=ff, fill="#ffffff")

    buf = io.BytesIO()
    im.quantize(colors=96, method=Image.Quantize.MEDIANCUT).save(buf, "PNG", optimize=True)
    return buf.getvalue()


# --------------------------------------------------------------------------- page html
def icon_svg(field: str, size: int = 26) -> str:
    path = present.ICONS[present.field_style(field)["icon"]]
    return (f'<svg viewBox="0 0 24 24" width="{size}" height="{size}" aria-hidden="true" fill="none" stroke="currentColor" '
            f'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="{path}"/></svg>')


def issue_link(x: dict) -> str:
    q = urlencode({"template": "listing-problem.yml", "title": f"Problem with listing: {x['title']}"[:200],
                   "listing": f"{x['title']} | {x['url']} | id {x['id']}"})
    return f"https://github.com/{config.REPO}/issues/new?{q}"


SHARE_ICONS = {
    "linkedin": '<path d="M5 3.5a2.4 2.4 0 1 1 0 4.8 2.4 2.4 0 0 1 0-4.8zM3 9.7h4V21H3zm6.5 0h3.8v1.6c.6-1 1.9-2 3.8-2 4 0 4.8 2.6 4.8 6.1V21h-4v-5c0-1.2 0-2.8-1.7-2.8s-2 1.3-2 2.7V21h-4z"/>',
    "facebook": '<path d="M13.5 22v-8.2h2.8l.4-3.3h-3.2V8.4c0-.9.3-1.6 1.6-1.6h1.7V3.9a23 23 0 0 0-2.5-.1c-2.5 0-4.2 1.5-4.2 4.3v2.4H7.3v3.3h2.8V22z"/>',
    "x": '<path d="M18.9 1.2h3.7l-8 9.2L24 22.8h-7.4l-5.8-7.6-6.6 7.6H.5l8.6-9.8L0 1.2h7.6l5.2 6.9zm-1.3 19.5h2L6.5 3.2H4.3z"/>',
    "whatsapp": '<path fill-rule="evenodd" d="M12 2a10 10 0 0 0-8.6 15.1L2 22l5-1.3A10 10 0 1 0 12 2zm0 1.8a8.2 8.2 0 1 1-4.2 15.3l-.3-.2-3 .8.8-2.9-.2-.3A8.2 8.2 0 0 1 12 3.8zM8.9 7.3c-.2 0-.5 0-.8.4-.3.3-1 1-1 2.4s1 2.8 1.2 3c.1.2 2 3.1 4.9 4.3 2.4 1 2.9.8 3.4.7.5 0 1.7-.7 1.9-1.4.2-.7.2-1.2.2-1.4l-.5-.3-1.7-.8c-.2-.1-.4-.1-.6.1l-.8 1c-.1.2-.3.2-.5.1a6.7 6.7 0 0 1-3.3-2.9c-.3-.4.2-.4.7-1.3.1-.2 0-.3 0-.5l-.8-1.9c-.2-.5-.4-.4-.6-.4z"/>',
    "email": '<g fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3.5 6 8.5 7 8.5-7"/></g>',
    "link": '<g fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M10 14a4.5 4.5 0 0 0 6.4 0l3.2-3.2a4.5 4.5 0 0 0-6.4-6.4L11.6 6"/><path d="M14 10a4.5 4.5 0 0 0-6.4 0l-3.2 3.2a4.5 4.5 0 0 0 6.4 6.4l1.6-1.6"/></g>',
    "more": '<g fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v12M7 8l5-5 5 5"/><path d="M5 13v6a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-6"/></g>',
}


def share_row(url: str, text: str) -> str:
    u, t = quote(url, safe=""), quote(text, safe="")
    links = [
        ("linkedin", "LinkedIn", f"https://www.linkedin.com/sharing/share-offsite/?url={u}"),
        ("facebook", "Facebook", f"https://www.facebook.com/sharer/sharer.php?u={u}"),
        ("x", "X", f"https://x.com/intent/post?text={t}&url={u}"),
        ("whatsapp", "WhatsApp", f"https://wa.me/?text={t}%20{u}"),
        ("email", "Email", f"mailto:?subject={t}&body={t}%0A%0A{u}"),
    ]
    out = []
    for key, label, href in links:
        target = "" if key == "email" else ' target="_blank" rel="noopener"'
        out.append(f'<a class="share-btn" data-net="{key}" href="{esc(href)}"{target} aria-label="Share on {label}">'
                   f'<svg viewBox="0 0 24 24" aria-hidden="true">{SHARE_ICONS[key]}</svg><span>{label}</span></a>')
    out.append(f'<button class="share-btn" type="button" data-copy="{esc(url)}"><svg viewBox="0 0 24 24" aria-hidden="true">'
               f'{SHARE_ICONS["link"]}</svg><span>Copy link</span></button>')
    out.append(f'<button class="share-btn share-native" type="button" hidden><svg viewBox="0 0 24 24" aria-hidden="true">'
               f'{SHARE_ICONS["more"]}</svg><span>More</span></button>')
    return "\n        ".join(out)


def fact(label: str, head: str, detail: str = "", cls: str = "") -> str:
    if not head:
        return ""
    more = f'<span class="fact-more">{esc(detail)}</span>' if detail else ""
    return f'<div class="fact {cls}"><dt>{esc(label)}</dt><dd><span class="fact-head">{esc(head)}</span>{more}</dd></div>'


def similar_cards(x: dict, pool: list[dict], today: date) -> str:
    same = [y for y in pool if y["id"] != x["id"] and y.get("field") == x.get("field")]
    same.sort(key=lambda y: (y.get("state") != x.get("state"), y.get("deadline") or "9999"))
    if len(same) < 4:
        same += [y for y in pool if y["id"] != x["id"] and y not in same]
    cards = []
    for y in same[:4]:
        info = present.deadline_info(y, today)
        style = present.field_style(y.get("field"))
        due = f"Apply by {present.nice_date(y['deadline'], False)}" if y.get("deadline") else info["label"]
        cards.append(
            f'<a class="mini" href="../{esc(y["id"])}/" style="--field:{style["color"]}">'
            f'<span class="ficon">{icon_svg(y.get("field"), 20)}</span>'
            f'<span class="mini-body"><span class="mini-kicker">{esc(present.degree_label(y.get("degree")))}</span>'
            f'<span class="mini-title">{esc(y["title"])}</span>'
            f'<span class="mini-where">{esc(y.get("university", ""))}</span>'
            f'<span class="mini-due">{esc(due)}</span></span></a>')
    return "\n      ".join(cards)


def page_html(x: dict, pool: list[dict], today: date, closed_on: str = "") -> str:
    url = f"{SITE}p/{x['id']}/"
    style = present.field_style(x.get("field"))
    info = present.deadline_info(x, today)
    degree = present.degree_label(x.get("degree"))
    field = x.get("field") or "Related field"
    where = ", ".join(p for p in [x.get("university"), x.get("department")] if p)
    loc = ", ".join(p for p in [present.place(x), x.get("country")] if p)
    desc = (x.get("summary") or f"{degree} position at {x.get('university', '')}.")[:180]
    title_tag = search_title(x, "Grad Assistantships USA")      # only what Google shows; the page keeps the position's own name
    share_text = f"{degree} position: {x['title']} ({x.get('university', '')})"

    fund_head, fund_more = present.funding_message(x)
    elig_head, elig_more = present.eligibility_message(x)
    deadline_head = info["label"] if info["left"] is None else present.nice_date(x["deadline"])
    deadline_more = info["note"] if info["note"] and info["note"] != info["label"] else ""
    facts = "".join([
        fact("Deadline", deadline_head, deadline_more, "fact-deadline"),
        fact("Funding", fund_head, fund_more, "fact-funding" + (" is-missing" if fund_head == "Funding not mentioned" else "")),
        fact("Who can apply", elig_head, elig_more, "is-missing" if elig_head == "Not stated" else ""),
        fact("Starts", x.get("start_term", "")),
        fact("Advisor", x.get("advisor", "")),
        fact("How to apply", x.get("how_to_apply", "")),
    ])
    topics = "".join(f'<a class="topic" href="../../?q={quote(t)}">{esc(t)}</a>' for t in x.get("topics") or [])
    original = esc(x["url"]) if x.get("url", "").startswith(("http://", "https://")) else ""
    sources = ", ".join(x.get("sources") or []) or "the web"

    if closed_on:
        status = (f'<p class="status status-closed">No longer listed since {esc(present.nice_date(closed_on))}</p>'
                  '<p class="closed-note">This position left the list: its deadline passed long ago, the posting says it is '
                  'filled, or the posting was taken down. The open positions below may suit you.</p>')
    elif info["left"] is None:
        status = f'<p class="status status-rolling">{esc(info["label"])}</p>'
    else:
        status = (f'<p class="status status-{info["status"]}" data-deadline="{esc(x["deadline"])}">'
                  f'{esc("Apply by " + present.nice_date(x["deadline"]))}</p>')

    actions = []
    if original:
        label = "Original posting (may no longer work)" if closed_on else "Read the full posting"
        actions.append(f'<a class="btn btn-primary" href="{original}" target="_blank" rel="noopener noreferrer">{label}'
                       '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 17 17 7M9 7h8v8"/></svg></a>')
    if not closed_on and x.get("deadline") and info["left"] is not None and info["left"] >= 0:
        actions.append(f'<button class="btn" type="button" data-ics data-title="{esc(x["title"])}" '
                       f'data-date="{esc(x["deadline"])}" data-url="{esc(url)}" data-uni="{esc(x.get("university", ""))}">'
                       '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3.5" y="5" width="17" height="15.5" rx="2.5"/>'
                       '<path d="M3.5 10h17M8 3v4M16 3v4"/></svg>Add deadline to calendar</button>')
    if not closed_on:
        actions.append(f'<button class="btn btn-save" type="button" data-save="{esc(x["id"])}" aria-pressed="false">'
                       '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10z"/></svg>'
                       '<span>Save</span></button>')

    similar = similar_cards(x, pool, today)
    similar_block = (f'<section class="similar" aria-labelledby="sim-h"><h2 id="sim-h">'
                     f'{"Open positions you may like" if closed_on else "More positions like this"}</h2>'
                     f'<div class="mini-grid">\n      {similar}\n    </div></section>') if similar else ""
    robots = '<meta name="robots" content="noindex">' if closed_on else ""
    a = f"../../assets"
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title_tag)}</title>
<meta name="description" content="{esc(desc)}">
{robots}
<link rel="canonical" href="{esc(url)}">
<meta property="og:type" content="article">
<meta property="og:site_name" content="Grad Assistantships USA">
<meta property="og:title" content="{esc(x['title'])} · {esc(x.get('university', ''))}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{esc(url)}">
<meta property="og:image" content="{esc(url)}share.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="{esc(degree)} position: {esc(x['title'])}">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="{a}/favicon.svg" type="image/svg+xml">
<link rel="preload" href="{a}/fonts/YoungSerif.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="{a}/style.css?v={ASSET_VERSION}">
</head>
<body class="page-position">
<header class="bar">
  <div class="wrap bar-inner">
    <a class="brand" href="../../"><span class="brand-mark" aria-hidden="true"></span>Grad Assistantships USA</a>
    <nav aria-label="Site"><a href="../../#list-top" class="hide-sm">All positions</a><a href="../../?view=saved#list-top">Saved <span class="badge" data-saved-count hidden></span></a></nav>
  </div>
</header>
<main class="wrap pos">
  <a class="back" href="../../#list-top"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M19 12H5M11 6l-6 6 6 6"/></svg>All positions</a>
  <article class="pos-card{' is-closed' if closed_on else ''}" style="--field:{style['color']}">
    <div class="pos-head">
      <span class="ficon ficon-lg">{icon_svg(x.get('field'), 30)}</span>
      <p class="kicker"><span class="deg">{esc(degree)}</span>{esc(field)}</p>
    </div>
    <h1>{esc(x['title'])}</h1>
    <p class="pos-where">{esc(where)}</p>
    <p class="pos-place"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 21s-6-5.5-6-11a6 6 0 0 1 12 0c0 5.5-6 11-6 11z"/><circle cx="12" cy="10" r="2"/></svg>{esc(loc)}</p>
    {status}
    <dl class="facts">{facts}</dl>
    {f'<section class="about"><h2>About the project</h2><p>{esc(x["summary"])}</p></section>' if x.get("summary") else ""}
    {f'<div class="topics">{topics}</div>' if topics else ""}
    <div class="pos-actions">
      {"".join(actions)}
    </div>
    {"" if closed_on else mailer.helper(x, info["left"])}
    {mailer.SOP}
    <section class="share" aria-label="Share this position">
      <p class="share-label">Share with a friend who should apply</p>
      <div class="share-row">
        {share_row(url, share_text)}
      </div>
    </section>
    <p class="meta">Found {esc(present.nice_date(x['first_seen']))} on {esc(sources)}. Last checked {esc(present.nice_date(x['last_checked']))}.
      Details are pulled from the posting automatically and can be wrong, so always read the original and email the advisor before you apply.
      <a href="{esc(mailer.problem_link(x, url))}">Report a problem by email</a> or <a href="{esc(issue_link(x))}" target="_blank" rel="noopener">on GitHub</a>.</p>
  </article>
  {similar_block}
</main>
<footer class="foot">
  <div class="wrap foot-inner">
    <p>Developed by <a href="https://nareshkhanal.com.np/" target="_blank" rel="noopener">Naresh Khanal</a>. Free for every student, no sign-up.</p>
    <a href="../../">See every open position</a>
  </div>
</footer>
<script src="{a}/common.js?v={ASSET_VERSION}" defer></script>
<script src="{a}/position.js?v={ASSET_VERSION}" defer></script>
</body>
</html>
"""


# --------------------------------------------------------------------------- build
def _write_if_changed(path: Path, data: bytes) -> bool:
    if path.exists() and path.read_bytes() == data:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return True


def build(listings: list[dict], today: date | None = None, previous: dict[str, dict] | None = None) -> dict:
    """Write/refresh every position page. `previous` = yesterday's listings by id (to write 'no longer listed' pages)."""
    previous = previous or {}
    today = today or date.today()
    _remove_wrong_case_folder()
    PAGES.mkdir(exist_ok=True)
    live = {x["id"]: x for x in listings if x.get("id")}
    open_pool = [x for x in listings if x.get("category", "main") == "main"
                 and (not x.get("deadline") or x["deadline"] >= today.isoformat())]
    closed = store.read_json(CLOSED, {})
    stats = dict(pages=0, written=0, pictures=0, closed=0, removed=0)

    for x in live.values():
        closed.pop(x["id"], None)
        folder = PAGES / x["id"]
        if _write_if_changed(folder / "index.html", page_html(x, open_pool, today).encode("utf-8")):
            stats["written"] += 1
        if _write_if_changed(folder / "share.png", share_picture(x)):
            stats["pictures"] += 1
        stats["pages"] += 1

    # positions that left the list: keep a "no longer listed" page for a while
    for folder in sorted(PAGES.iterdir()):
        pid = folder.name
        if not folder.is_dir() or pid in live:
            continue
        info = closed.get(pid)
        if info is None:
            old = previous.get(pid)
            if old is None:
                shutil.rmtree(folder, ignore_errors=True)
                stats["removed"] += 1
                continue
            info = {"closed_on": today.isoformat(), "listing": {k: old.get(k) for k in KEEP_FIELDS if k in old}}
            closed[pid] = info
        if (today - date.fromisoformat(info["closed_on"])).days > config.KEEP_CLOSED_PAGES_DAYS:
            shutil.rmtree(folder, ignore_errors=True)
            closed.pop(pid, None)
            stats["removed"] += 1
            continue
        html_text = page_html(info["listing"], open_pool, today, closed_on=info["closed_on"])
        _write_if_changed(folder / "index.html", html_text.encode("utf-8"))
        stats["closed"] += 1
    closed = {k: v for k, v in closed.items() if (PAGES / k).is_dir()}
    store.write_json(CLOSED, closed)

    _write_if_changed(SITEMAP, sitemap(open_pool + [x for x in live.values() if x not in open_pool]).encode("utf-8"))
    _stage_for_commit()
    print(f"[PAGES] {stats}")
    return stats


def _remove_wrong_case_folder() -> None:
    """A folder uploaded by hand as 'P' (capital) is invisible at the /p/ web address. Remove it; the pages
    are rebuilt in the correct 'p' folder below."""
    names = {x.name for x in Path(".").iterdir() if x.is_dir()}
    for wrong in names:
        if wrong.lower() == PAGES.name and wrong != PAGES.name:
            shutil.rmtree(wrong, ignore_errors=True)
            print(f"[PAGES] removed folder '{wrong}' (web addresses need lowercase '{PAGES.name}')")
            if os.environ.get("GITHUB_ACTIONS") == "true":
                subprocess.run(["git", "add", "-A", wrong], check=False, timeout=120)


def sitemap(items: list[dict]) -> str:
    rows = [f"<url><loc>{esc(SITE)}</loc></url>", f"<url><loc>{esc(SITE)}sop-help.html</loc></url>"]
    for x in items:
        rows.append(f"<url><loc>{esc(SITE)}p/{esc(x['id'])}/</loc><lastmod>{esc(x.get('first_seen', ''))}</lastmod></url>")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "\n".join(rows) + "\n</urlset>\n")


def _stage_for_commit() -> None:
    """On GitHub, add the pages to the daily commit (the workflow itself only adds data/)."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return
    try:
        subprocess.run(["git", "add", "-A", str(PAGES), str(SITEMAP)], check=False, timeout=120)
    except Exception as exc:  # noqa: BLE001
        print(f"[PAGES] could not stage pages for commit: {exc}")
