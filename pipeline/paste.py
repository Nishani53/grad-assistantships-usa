"""Paste a posting: add positions the daily robot cannot find on its own (LinkedIn posts, flyers, emails...).

How it is used
--------------
The site owner opens the "Paste a posting" form (a GitHub issue) and gives any of:
  * the text of the post,
  * a screenshot or the flyer picture,
  * a link (the LinkedIn post link, or a university page).
.github/workflows/paste.yml then runs this module, which
  1. reads the text, downloads the pictures and follows lnkd.in short links to the real university page
     (LinkedIn itself is never opened: it blocks robots),
  2. asks Gemini ONCE (text + pictures in the same request) to write the listing like every other one,
  3. publishes it (position page + share picture), replies on the issue and closes it.

Your API keys are protected:
  * Tavily is never used here.
  * Each posting uses exactly one Gemini request, at most config.PASTE_AI_PER_DAY a day (more wait for tomorrow).
  * If Gemini says its daily limit is used up, the posting is still added using free OCR + keyword rules and is
    rewritten by Gemini on a later run.
  * Only the repository owner (or names in the PASTE_USERS variable) can add postings this way.

Run locally (nothing is published with --dry-run):
  python -m pipeline.paste --text-file post.txt --image flyer.png --link https://lnkd.in/... --dry-run
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import shutil
import subprocess
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from . import ai, config, rules, store, web
from . import pages as position_pages

LABEL = "paste"
PASTES = store.DATA / "pastes.json"
SOURCE_LINKEDIN = "LinkedIn (added by hand)"
SOURCE_OTHER = "Added by hand"
MAX_IMAGES = 4
MAX_IMAGE_BYTES = 10_000_000
MAX_LINKED_PAGES = 2
RETRY_PER_RUN = 3          # simpler (no-AI) listings rewritten by Gemini per run
RETRY_FOR_DAYS = 14

URL_IN_TEXT = re.compile(r"https?://[^\s<>()\"'\]]+")
EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
MD_IMAGE = re.compile(r"!\[[^\]]*\]\((https?://[^)\s]+)\)")
HTML_IMAGE = re.compile(r"<img[^>]+src=[\"'](https?://[^\"']+)[\"'][^>]*>", re.I)
BARE_ATTACHMENT = re.compile(r"https://(?:github\.com/user-attachments/assets|user-images\.githubusercontent\.com|"
                             r"private-user-images\.githubusercontent\.com)/[^\s)\"'<>]+")
MD_LINK = re.compile(r"\[([^\]]*)\]\((https?://[^)\s]+)\)")
LINKEDIN_HOSTS = ("linkedin.com", "lnkd.in", "licdn.com")


def now_et() -> datetime:
    return datetime.now(ZoneInfo("America/New_York"))


# --------------------------------------------------------------------------
# Reading the form
# --------------------------------------------------------------------------
def parse_issue_body(body: str) -> dict:
    """Split a 'Paste a posting' issue into text, link and picture URLs.

    Works with the form's '### Heading' sections and also with a plain free-text issue.
    """
    body = body or ""
    images = []
    for rx in (MD_IMAGE, HTML_IMAGE, BARE_ATTACHMENT):
        for u in rx.findall(body):
            if u not in images:
                images.append(u)
    stripped = HTML_IMAGE.sub(" ", MD_IMAGE.sub(" ", body))
    stripped = BARE_ATTACHMENT.sub(" ", stripped)

    sections, current = {}, "text"
    for line in stripped.splitlines():
        m = re.match(r"^###\s+(.+?)\s*$", line)
        if m:
            head = m.group(1).lower()
            current = "link" if "link" in head else "images" if re.search(r"screenshot|photo|picture|image", head) \
                else "text"
            sections.setdefault(current, [])
            continue
        sections.setdefault(current, []).append(line)

    def section(name):
        val = "\n".join(sections.get(name, [])).strip()
        return "" if val in ("_No response_", "") else val

    link = ""
    for u in URL_IN_TEXT.findall(section("link")):
        link = u.rstrip(".,;")
        break
    text = section("text")
    extra = section("images")  # someone may type words in the picture box too
    if extra and not URL_IN_TEXT.fullmatch(extra):
        text = (text + "\n\n" + extra).strip()
    return {"text": text, "link": link, "image_urls": images[:MAX_IMAGES]}


def tidy_post_text(text: str) -> str:
    """Remove LinkedIn clutter: '[#Tag](search link)' -> '#Tag', 'Show less', '… more'."""
    text = MD_LINK.sub(lambda m: m.group(1) if "linkedin.com" in m.group(2) else f"{m.group(1)} {m.group(2)}", text)
    text = re.sub(r"(?im)^\s*(show less|…\s*more|see more|follow|\d+[dhwmo]\s*•.*)\s*$", "", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


# --------------------------------------------------------------------------
# Links: never open LinkedIn itself, but follow lnkd.in short links to the real page
# --------------------------------------------------------------------------
def is_linkedin(url: str) -> bool:
    host = web.host_of(url)
    return any(host == h or host.endswith("." + h) for h in LINKEDIN_HOSTS)


def is_post_link(url: str) -> bool:
    """A link to the LinkedIn post itself (cannot be read by robots)."""
    host, path = web.host_of(url), (requests.utils.urlparse(url).path or "")
    return "linkedin.com" in host or (host == "lnkd.in" and re.match(r"^/(p|d|feed)/", path) is not None)


def external_link_in(html: str) -> str:
    """LinkedIn's 'you are leaving LinkedIn' page: return the address it points to."""
    soup = web.soup_of(html)
    tagged = soup.select_one('a[data-tracking-control-name="external_url_click"][href]')
    candidates = [tagged["href"]] if tagged else []
    candidates += [a["href"] for a in soup.select("a[href]")]
    for href in candidates:
        if web.safe_url(href) and not is_linkedin(href):
            return href
    return ""


def resolve_short_link(url: str) -> str:
    """lnkd.in/xxxx -> the page it points to ('' if it cannot be worked out)."""
    try:
        r = web._session.get(url, timeout=web.TIMEOUT, allow_redirects=True)
    except requests.RequestException as exc:
        print(f"[PASTE] could not open short link {url}: {str(exc)[:80]}")
        return ""
    if web.safe_url(r.url) and not is_linkedin(r.url):
        return r.url
    return external_link_in(r.text[:500_000]) if r.ok else ""


def linked_pages(text: str, link: str) -> tuple[list[dict], list[str]]:
    """Read up to MAX_LINKED_PAGES real web pages linked from the post. Returns (pages, every link seen)."""
    urls = []
    for u in ([link] if link else []) + URL_IN_TEXT.findall(text):
        u = u.rstrip(".,;:!?")
        if web.safe_url(u) and u not in urls:
            urls.append(u)
    out = []
    for u in urls[:8]:
        if len(out) >= MAX_LINKED_PAGES or is_post_link(u):
            continue
        target = resolve_short_link(u) if web.host_of(u) == "lnkd.in" else u
        if not target or is_linkedin(target) or "github.com" in web.host_of(target):
            continue
        try:
            title, page_text = web.fetch_text(target)
        except web.FetchError as exc:
            print(f"[PASTE] could not read {target[:90]}: {exc}")
            continue
        if len(page_text) >= 200:
            out.append({"url": target, "title": title, "text": page_text})
            print(f"[PASTE] read linked page {target[:90]} ({len(page_text)} characters)")
    return out, urls


# --------------------------------------------------------------------------
# Pictures
# --------------------------------------------------------------------------
def download_image(url: str) -> bytes | None:
    headers = {"Accept": "image/*"}
    token = os.environ.get("GITHUB_TOKEN")
    if token and web.host_of(url) == "github.com":  # needed for private repos; dropped on redirect to other hosts
        headers["Authorization"] = f"Bearer {token}"
    try:
        r = requests.get(url, headers=headers, timeout=30, stream=True)
        data = r.raw.read(MAX_IMAGE_BYTES + 1, decode_content=True)
    except requests.RequestException as exc:
        print(f"[PASTE] could not download picture: {str(exc)[:80]}")
        return None
    if r.status_code >= 400 or len(data) > MAX_IMAGE_BYTES:
        print(f"[PASTE] picture skipped (HTTP {r.status_code}, {len(data)} bytes)")
        return None
    return data


def prepare_image(data: bytes) -> bytes | None:
    """Any picture -> a JPEG no larger than 1600 px (small request, still sharp enough to read)."""
    try:
        from PIL import Image
        img = Image.open(io.BytesIO(data))
        img = img.convert("RGB")
        img.thumbnail((1600, 1600))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=88)
        return buf.getvalue()
    except Exception as exc:  # noqa: BLE001 - not a picture
        print(f"[PASTE] not a readable picture: {str(exc)[:80]}")
        return None


def ocr(images: list[bytes]) -> str:
    """Free text recognition (Tesseract) for the no-AI fallback and to find contact emails."""
    if not images or not shutil.which("tesseract"):
        return ""
    out = []
    for data in images:
        try:
            from PIL import Image, ImageOps
            base = Image.open(io.BytesIO(data)).convert("L")
            texts = []
            # Two sizes and light/dark versions: logos read best small, thin print reads best large.
            for width in (1400, 2000):
                scale = max(1.0, width / base.width)
                img = base.resize((int(base.width * scale), int(base.height * scale)))
                for variant in (img, ImageOps.invert(img)):
                    buf = io.BytesIO()
                    variant.save(buf, "PNG")
                    r = subprocess.run(["tesseract", "stdin", "stdout", "--psm", "3"], input=buf.getvalue(),
                                       capture_output=True, timeout=90)
                    texts.append(r.stdout.decode("utf-8", "ignore"))
            out.append(_merge_ocr(texts))
        except Exception as exc:  # noqa: BLE001
            print(f"[PASTE] OCR failed: {str(exc)[:80]}")
    return "\n".join(out).strip()


def _merge_ocr(texts: list[str]) -> str:
    """Keep every sensible line from both passes once."""
    seen, lines = set(), []
    for t in texts:
        for line in t.splitlines():
            line = re.sub(r"^[^\w$(]+", "", web.clean(line))  # OCR noise such as '| ' before a line
            key = re.sub(r"\W+", "", line.lower())
            if len(key) >= 4 and key not in seen and sum(c.isalnum() for c in line) >= 0.6 * len(line.replace(' ', '')):
                seen.add(key)
                lines.append(line)
    return "\n".join(lines)


# --------------------------------------------------------------------------
# Turning a paste into listings
# --------------------------------------------------------------------------
def combined_text(post: str, picture_text: str, pages: list[dict]) -> str:
    parts = []
    if post:
        parts.append("POST (copied by the site owner from LinkedIn or a similar site):\n" + post)
    if picture_text:
        parts.append("TEXT READ FROM THE ATTACHED PICTURE:\n" + picture_text)
    for p in pages:
        parts.append(f"LINKED PAGE {p['url']} ({p['title']}):\n{p['text'][:12000]}")
    return "\n\n".join(parts)


def pick_url(pages: list[dict], link: str, links_seen: list[str], emails: list[str], fallback: str) -> str:
    """The address behind 'Read the full posting': the real university page if found, else the post link."""
    if pages:
        return pages[0]["url"]
    if link and web.safe_url(link):
        return link
    for u in links_seen:
        if not is_linkedin(u) or is_post_link(u):
            return u
    if emails:
        return f"mailto:{emails[0]}"
    return fallback


EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200d]+")
SENTENCE_END = re.compile(r"(?<!\bPh)(?<!\bDr)(?<!\bM)(?<!\bDrs)(?<![A-Z])[.!?]+\s+")


def sentences(text: str) -> list[str]:
    return [web.clean(s) for s in SENTENCE_END.split(EMOJI.sub(" ", text or "")) if web.clean(s)]


def rule_title(text: str) -> str:
    """The clause that names the position, e.g. 'Funded Ph.D. research assistantship at Michigan State University'."""
    for line in (text or "").splitlines():
        for part in sentences(line):
            part = web.clean(re.sub(r"[^\w\s.,:&/()'’\-]", " ", part)).strip(" .,:-")
            if 12 <= len(part) <= 140 and rules.STRONG_GRAD.search(part):
                return part[0].upper() + part[1:]
    return ""


def rule_summary(post: str) -> str:
    """Two sentences from the post that describe the project (the owner pasted them; the AI rewrites later)."""
    sents = [s for s in sentences(post) if len(s) > 30 and not s.endswith("?")]
    first = [s for s in sents if re.search(r"seeking|looking for|recruit|hiring|join", s, re.I)]
    then = [s for s in sents if s not in first and re.search(r"research|project|study|investigat", s, re.I)]
    picked = (first + then or sents)[:2]
    return " ".join(s.rstrip(".") + "." for s in picked)[:400]


def university_from_lines(text: str) -> str:
    """Find 'Michigan State University' even when a flyer splits it over two lines in CAPITALS."""
    lines = [web.clean(x) for x in (text or "").splitlines() if web.clean(x)]
    found = []
    for i, line in enumerate(lines):
        for chunk in (line, f"{line} {lines[i + 1]}" if i + 1 < len(lines) else ""):
            for variant in (chunk, chunk.title()):
                m = rules.institution_of(variant)
                if m and not re.match(r"(?i)(and|of|the|for|in)\b", m):
                    found.append(m)
    return min(found, key=len) if found else ""


def rule_positions(post: str, picture_text: str, pages: list[dict], url: str, today: date) -> tuple[list[dict], str]:
    """No-AI fallback. The owner vouches that this is a graduate position, so the rules only fill in details."""
    body = combined_text(post, picture_text, pages)
    title = rule_title(post) or rule_title(picture_text) or (pages[0]["title"] if pages else "")
    v = rules.rule_verdict(title or "Graduate assistantship", body, url, today)
    if not v["university"] and picture_text:  # flyers split names over lines and use CAPITALS
        flat = web.clean(picture_text)
        v["university"] = university_from_lines(picture_text)
        if not v["state"]:
            m = rules.STATE_RE.search(flat.title())
            v["state"] = m.group(1) if m else ""
    if not v["deadline"] and picture_text:
        d = rules.find_deadline(web.clean(picture_text))
        v["deadline"] = d.isoformat() if d else ""
    if v["is_closed"]:
        return [], "the posting looks closed or its deadline passed long ago"
    if not v["university"]:
        return [], "could not find the university without the AI"
    if not title:
        title = f"{v['degree'] if v['degree'] != 'Graduate (unspecified)' else 'Graduate'} assistantship"
    summary = rule_summary(post)  # pictures alone: no summary until Gemini rewrites it
    funded = re.search(r"\b(fully[- ]funded|funded|stipend|tuition (?:waiver|coverage|remission))\b", body, re.I)
    tuition = re.search(r"tuition (?:waiver|coverage|remission|is covered|paid)|covers? tuition|tuition and fees? (?:covered|paid)",
                        body, re.I)
    v.update(title=title, confidence=0.65, summary=summary, tuition="Covered" if tuition else "Not stated",
             funding_status="Funded" if funded else "Not stated",
             country="Canada" if rules.CANADA_SIGNAL.search(body[:4000]) and not rules.US_SIGNAL.search(body[:4000])
             else "United States",
             relevance="Clearly agriculture, forestry or natural resources")
    return [v], v["reason"]


def check(paste: dict, gemini: ai.Gemini, today: date, old_by_id: dict, use_ai: bool) -> dict:
    """Read one paste and return {'status', 'items', 'reason', 'drops', 'url', 'checked_by'} (nothing is saved)."""
    post = tidy_post_text(paste.get("text", ""))
    raw_images = [d for d in (download_image(u) for u in paste.get("image_urls", [])) if d]
    raw_images += paste.get("image_bytes", [])  # local test runs
    images = [j for j in (prepare_image(d) for d in raw_images[:MAX_IMAGES]) if j]
    pages, links_seen = linked_pages(post, paste.get("link", ""))
    picture_text = ocr(images)
    if not post and not images and not pages:
        return dict(status="rejected", items=[], reason="there was nothing to read: paste the text, attach a "
                    "screenshot, or give a link to a page that is not on LinkedIn", drops=[], url="", checked_by="")
    emails = []
    for e in EMAIL.findall(f"{post}\n{picture_text}"):
        e = e.strip(".")
        if e.lower() not in [x.lower() for x in emails] and not e.lower().endswith((".png", ".jpg")):
            emails.append(e)
    url = pick_url(pages, paste.get("link", ""), links_seen, emails, paste.get("issue_url", ""))
    source = SOURCE_LINKEDIN if any(is_linkedin(u) for u in links_seen + [paste.get("link", "")]) or \
        re.search(r"linkedin", post, re.I) else SOURCE_OTHER

    positions, reason, checked_by = [], "", ""
    if use_ai and gemini.available:
        try:
            # The AI reads the pictures itself, so the OCR text is left out to keep its mistakes out.
            text = combined_text(post, "", pages)
            result = gemini.check_page(url if url.startswith("http") else "(pasted by the site owner)",
                                       pages[0]["title"] if pages else "", text, today,
                                       images=[("image/jpeg", j) for j in images])
            positions, reason, checked_by = result["positions"], result["reason"], "AI"
        except ai.QuotaExhausted:
            print("[PASTE] Gemini daily limit reached - using the free rules instead")
        except Exception as exc:  # noqa: BLE001
            print(f"[PASTE] Gemini problem, using the free rules instead: {str(exc)[:120]}")
    if not checked_by:
        positions, reason = rule_positions(post, picture_text, pages, url, today)
        checked_by = "rules"

    items, drops = store.make_listings(positions, url, source, today, checked_by, old_by_id,
                                       min_confidence=config.PASTE_MIN_CONFIDENCE)
    for x in items:
        if emails and not any(e in x.get("how_to_apply", "") for e in emails):
            contact = "Contact: " + ", ".join(emails[:2])
            x["how_to_apply"] = (f"{x['how_to_apply'].rstrip('.')}. {contact}" if x.get("how_to_apply") else contact)[:300]
    return dict(status="added" if items else "rejected", items=items, reason=reason, drops=drops, url=url,
                checked_by=checked_by, emails=emails)


# --------------------------------------------------------------------------
# Saving
# --------------------------------------------------------------------------
def load_ledger() -> dict:
    data = store.read_json(PASTES, {})
    data.setdefault("ai_used", {})
    data.setdefault("retry", [])
    return data


def ai_left_today(ledger: dict, day: str) -> int:
    return max(0, config.PASTE_AI_PER_DAY - int(ledger["ai_used"].get(day, 0)))


def publish(new_items: list[dict], remove_ids: set[str], today: date, dry_run: bool) -> list[dict]:
    """Add listings to the site (data files + position pages). Returns the final list."""
    data = store.read_json(store.LISTINGS, {"listings": []})
    old = [x for x in data.get("listings", []) if isinstance(x, dict) and x.get("id")]
    old_by_id = {x["id"]: x for x in old}
    new_ids = {x["id"] for x in new_items}
    keep = [x for x in old if x["id"] not in remove_ids and x["id"] not in new_ids]
    listings = store.finalize(new_items + keep, today)
    if dry_run:
        return listings
    state = store.read_json(store.STATE, {"pages": {}, "pending": []})
    for x in new_items:
        norm = web.normalize_url(x["url"])
        state.setdefault("pages", {})[norm] = {"url": x["url"], "title": x["title"][:200], "source": x["sources"][0],
                                               "status": "pasted", "checked": today.isoformat(),
                                               "checked_by": x.get("checked_by", "")}
    report = store.read_json(store.REPORT, {})
    store.save_outputs(listings, state, report)
    try:
        position_pages.build(listings, today, previous=old_by_id)
    except Exception as exc:  # noqa: BLE001
        print(f"[PAGES] skipped: {exc}")
    return listings


def already_listed(item: dict, listings: list[dict]) -> dict | None:
    for x in listings:
        if x["id"] != item["id"] and store.same_position(x, item):
            return x
    return None


# --------------------------------------------------------------------------
# GitHub issues
# --------------------------------------------------------------------------
class GitHub:
    def __init__(self):
        self.repo = os.environ.get("GITHUB_REPOSITORY", "")
        self.token = os.environ.get("GITHUB_TOKEN", "")
        self.api = f"https://api.github.com/repos/{self.repo}"
        self.h = {"Authorization": f"Bearer {self.token}", "Accept": "application/vnd.github+json"}

    @property
    def ready(self) -> bool:
        return bool(self.repo and self.token)

    def paste_issues(self) -> list[dict]:
        r = requests.get(f"{self.api}/issues", params={"state": "open", "per_page": 50, "sort": "created",
                                                         "direction": "asc"}, headers=self.h, timeout=30)
        r.raise_for_status()
        out = []
        for issue in r.json():
            if issue.get("pull_request"):
                continue
            labels = {lb.get("name", "").lower() for lb in issue.get("labels", [])}
            if LABEL in labels or issue.get("title", "").lower().startswith("paste"):
                out.append(issue)
        return out

    def comment(self, number: int, text: str) -> None:
        requests.post(f"{self.api}/issues/{number}/comments", json={"body": text}, headers=self.h, timeout=30)

    def close(self, number: int, reason: str = "completed", labels: list[str] | None = None) -> None:
        body = {"state": "closed", "state_reason": reason}
        if labels:
            body["labels"] = labels
        requests.patch(f"{self.api}/issues/{number}", json=body, headers=self.h, timeout=30)

    def add_labels(self, number: int, labels: list[str]) -> None:
        requests.post(f"{self.api}/issues/{number}/labels", json={"labels": labels}, headers=self.h, timeout=30)


def allowed(issue: dict) -> bool:
    extra = {u.strip().lower() for u in os.environ.get("PASTE_USERS", "").split(",") if u.strip()}
    login = (issue.get("user") or {}).get("login", "").lower()
    return issue.get("author_association") == "OWNER" or login in extra


def describe(x: dict) -> str:
    where = ", ".join(v for v in (x.get("university"), x.get("state")) if v)
    deadline = f"apply by {x['deadline']}" if x.get("deadline") else (x.get("deadline_note") or "no deadline given")
    return (f"**{x['title']}**  \n{where} · {x['degree']} · {x['field']} · {x['funding_status']} · {deadline}  \n"
            f"Page: {config.SITE_URL}p/{x['id']}/")


def reply_text(result: dict, used: int, dup: dict | None) -> str:
    cost = ("Used 1 Gemini request and no Tavily searches "
            f"({used} of {config.PASTE_AI_PER_DAY} pasted postings today).") if result["checked_by"] == "AI" else \
        "Used no API at all (free text recognition and keyword rules)."
    if dup:
        return f"ℹ️ Already on the site, so nothing new was added:\n\n{describe(dup)}"
    if result["status"] == "added":
        head = "✅ Added to the site:" if result["checked_by"] == "AI" else \
            ("✅ Added as a simpler listing, because Gemini's daily limit was reached. "
             "Gemini will rewrite it properly on a later run.")
        body = "\n\n".join(describe(x) for x in result["items"])
        return f"{head}\n\n{body}\n\n_{cost}_"
    why = result["reason"] or "the checker did not find an open US/Canada graduate position"
    drops = "".join(f"\n- {d}" for d in result.get("drops", [])[:5])
    return (f"❌ Not added: {why}.{drops}\n\nIf this is wrong, add more of the post's text (or a clearer screenshot) "
            f"with **Edit**, then **Reopen** this issue and the robot will try again.\n\n_{cost}_")


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------
def process_issues(dry_run: bool = False, replies_file: str = "") -> int:
    """Handle every open paste issue. With replies_file, the replies are saved there and sent later
    (send_replies) - the workflow does that only after the new listings are safely saved to the repository."""
    gh = GitHub()
    outbox: list[dict] = []

    def reply(number: int, text: str, close: str = "", labels: list[str] | None = None) -> None:
        if dry_run:
            return
        if replies_file:
            outbox.append({"issue": number, "text": text, "close": close, "labels": labels or []})
            Path(replies_file).write_text(json.dumps(outbox, ensure_ascii=False), encoding="utf-8")
        else:
            _send(gh, {"issue": number, "text": text, "close": close, "labels": labels or []})

    if not gh.ready:
        print("[PASTE] GITHUB_REPOSITORY / GITHUB_TOKEN not set - nothing to do")
        return 0
    try:
        issues = gh.paste_issues()
    except requests.RequestException as exc:
        print(f"[PASTE] could not read issues: {str(exc)[:100]}")
        return 1
    today = now_et().date()
    day = today.isoformat()
    ledger = load_ledger()
    gemini = ai.Gemini()
    added_total = 0
    print(f"[PASTE] {len(issues)} open paste issue(s); Gemini left today for pastes: {ai_left_today(ledger, day)}")

    for issue in issues:
        n = issue["number"]
        if not allowed(issue):
            print(f"[PASTE] #{n} ignored: not opened by the site owner")
            reply(n, "Thanks! Only the site owner can add postings with this form. "
                     "Please use **Submit a position** with a link to the posting instead.", close="not_planned")
            continue
        if ai_left_today(ledger, day) <= 0 and gemini.available:
            print(f"[PASTE] #{n} waits: today's {config.PASTE_AI_PER_DAY} pasted postings are used up")
            labels = {lb.get("name") for lb in issue.get("labels", [])}
            if "waiting" not in labels:
                reply(n, f"⏳ Today's limit of {config.PASTE_AI_PER_DAY} pasted postings is reached "
                         "(this protects the Gemini quota for the daily search). It will be added tomorrow morning.",
                      labels=["waiting"])
            continue
        paste = parse_issue_body(issue.get("body") or "")
        paste["issue_url"] = issue.get("html_url", "")
        listings = store.read_json(store.LISTINGS, {"listings": []}).get("listings", [])
        old_by_id = {x["id"]: x for x in listings if isinstance(x, dict) and x.get("id")}
        result = check(paste, gemini, today, old_by_id, use_ai=True)
        if result["checked_by"] == "AI":
            ledger["ai_used"][day] = int(ledger["ai_used"].get(day, 0)) + 1
        dup = None
        if result["status"] == "added":
            dup = next((d for d in (already_listed(x, listings) for x in result["items"]) if d), None)
            if dup and len(result["items"]) == 1:
                result["status"] = "already"
            else:
                publish(result["items"], set(), today, dry_run)
                added_total += len(result["items"])
                dup = None
                if result["checked_by"] == "rules":
                    ledger["retry"].append({"issue": n, "added": day, "paste": {k: v for k, v in paste.items()},
                                            "ids": [x["id"] for x in result["items"]]})
        msg = reply_text(result, int(ledger["ai_used"].get(day, 0)), dup)
        print(f"[PASTE] #{n}: {result['status']} ({result['checked_by']}) - {msg.splitlines()[0][:120]}")
        reply(n, msg, close="completed" if result["status"] in ("added", "already") else "not_planned")
        _save_ledger(ledger, today, dry_run)

    added_total += retry_simple_listings(ledger, gemini, today, dry_run)
    _save_ledger(ledger, today, dry_run)
    print(f"[PASTE] done: {added_total} listing(s) added or improved")
    return 0


def _send(gh: GitHub, r: dict) -> None:
    gh.comment(r["issue"], r["text"])
    if r.get("labels"):
        gh.add_labels(r["issue"], r["labels"])
    if r.get("close"):
        gh.close(r["issue"], r["close"])


def send_replies(path: str) -> int:
    try:
        outbox = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    gh = GitHub()
    for r in outbox:
        try:
            _send(gh, r)
        except requests.RequestException as exc:
            print(f"[PASTE] could not reply on #{r['issue']}: {str(exc)[:80]}")
    print(f"[PASTE] sent {len(outbox)} reply(ies)")
    return 0


def retry_simple_listings(ledger: dict, gemini: ai.Gemini, today: date, dry_run: bool) -> int:
    """Listings added without AI (Gemini limit reached) are rewritten by Gemini once it is available again."""
    if not gemini.available or not ledger["retry"]:
        return 0
    day, done, keep = today.isoformat(), 0, []
    for rec in ledger["retry"]:
        too_old = rec.get("added", day) < (today - timedelta(days=RETRY_FOR_DAYS)).isoformat()
        if too_old or done >= RETRY_PER_RUN or ai_left_today(ledger, day) <= 0:
            if not too_old:
                keep.append(rec)
            continue
        listings = store.read_json(store.LISTINGS, {"listings": []}).get("listings", [])
        old_by_id = {x["id"]: x for x in listings if isinstance(x, dict) and x.get("id")}
        if not any(i in old_by_id for i in rec["ids"]):
            continue  # removed meanwhile (expired or merged)
        result = check(rec["paste"], gemini, today, old_by_id, use_ai=True)
        if result["checked_by"] != "AI":
            keep.append(rec)
            break  # Gemini still unavailable
        ledger["ai_used"][day] = int(ledger["ai_used"].get(day, 0)) + 1
        done += 1
        if result["items"]:
            for x in result["items"]:  # keep the original 'first seen' date
                x["first_seen"] = min([old_by_id[i]["first_seen"] for i in rec["ids"] if i in old_by_id] + [x["first_seen"]])
            publish(result["items"], set(rec["ids"]), today, dry_run)
            print(f"[PASTE] rewrote the simpler listing from issue #{rec['issue']} with Gemini")
    ledger["retry"] = keep
    return done


def _save_ledger(ledger: dict, today: date, dry_run: bool) -> None:
    cutoff = (today - timedelta(days=30)).isoformat()
    ledger["ai_used"] = {d: n for d, n in ledger["ai_used"].items() if d >= cutoff}
    if not dry_run:
        store.write_json(PASTES, ledger)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Add postings pasted by the site owner")
    ap.add_argument("--text-file", help="local test: a file with the post text")
    ap.add_argument("--image", action="append", default=[], help="local test: a screenshot/flyer (repeatable)")
    ap.add_argument("--link", default="", help="local test: the post link")
    ap.add_argument("--no-ai", action="store_true", help="local test: use the free rules only")
    ap.add_argument("--dry-run", action="store_true", help="show the result without saving or replying")
    ap.add_argument("--replies-file", default="", help="save the issue replies here instead of sending them now")
    ap.add_argument("--send-replies", default="", help="send the replies saved by an earlier --replies-file run")
    a = ap.parse_args(argv)
    if a.send_replies:
        return send_replies(a.send_replies)
    if not (a.text_file or a.image or a.link):
        return process_issues(dry_run=a.dry_run, replies_file=a.replies_file)

    paste = {"text": open(a.text_file, encoding="utf-8").read() if a.text_file else "", "link": a.link,
             "image_urls": [], "image_bytes": [open(p, "rb").read() for p in a.image]}
    today = now_et().date()
    listings = store.read_json(store.LISTINGS, {"listings": []}).get("listings", [])
    old_by_id = {x["id"]: x for x in listings if isinstance(x, dict) and x.get("id")}
    result = check(paste, ai.Gemini(api_key="" if a.no_ai else None), today, old_by_id, use_ai=not a.no_ai)
    dup = next((d for d in (already_listed(x, listings) for x in result["items"]) if d), None)
    print(json.dumps({k: v for k, v in result.items() if k != "items"}, indent=1, ensure_ascii=False))
    print(json.dumps(result["items"], indent=1, ensure_ascii=False))
    print("\n--- reply that would be posted on the issue ---\n" + reply_text(result, 1, dup))
    if result["items"] and not dup and not a.dry_run:
        publish(result["items"], set(), today, dry_run=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
