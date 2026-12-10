"""Weekly email: new funded positions from both trackers, sent through Buttondown.

Run by .github/workflows/newsletter.yml every Friday morning. One email, two sections:
  * Forestry, wildlife, agriculture & natural resources (this site's data/listings.json)
  * Engineering (read from the engineering site's public data/listings.json)
Uses no Gemini and no Tavily. Needs the BUTTONDOWN_API_KEY secret (a key with Emails read & write + Sending enabled).

    python -m pipeline.newsletter --preview     print the email, send nothing
    python -m pipeline.newsletter --draft       save it as a draft in Buttondown (to look at it there)
    python -m pipeline.newsletter               send it (skips if one went out in the last 6 days)
    python -m pipeline.newsletter --force       send even if one went out recently
"""
from __future__ import annotations

import argparse
import html
import json
import os
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

ROOT = Path(__file__).resolve().parent.parent
LISTINGS = ROOT / "data" / "listings.json"
RECORD = ROOT / "data" / "newsletter.json"
API = "https://api.buttondown.com/v1/emails"

SITES = [
    {"name": "Forestry, wildlife, agriculture & natural resources", "short": "🌲 Forestry, agriculture & natural resources",
     "url": "https://nareshkhanal.com.np/grad-assistantships-usa/", "local": LISTINGS},
    {"name": "Engineering", "short": "⚙️ Engineering",
     "url": "https://nareshkhanal.com.np/engineering-assistantships-usa/", "local": None},
]
DAYS = 7              # "new this week" = first seen in the last 7 days
MAX_PER_SECTION = 5   # the rest are one click away on the website
GAP_DAYS = 6          # never two weekly emails within 6 days
# Postal address shown at the bottom of every email (required by US anti-spam rules for bulk email)
MAILING_ADDRESS = "School of Forest Resources, 5755 Nutting Hall, University of Maine, Orono, ME 04469-5755"


def today_et() -> date:
    return datetime.now(ZoneInfo("America/New_York")).date()


def load_listings(site: dict) -> list[dict]:
    try:
        if site["local"]:
            data = json.loads(Path(site["local"]).read_text(encoding="utf-8"))
        else:
            r = requests.get(site["url"] + "data/listings.json", timeout=30)
            r.raise_for_status()
            data = r.json()
        return [x for x in data.get("listings", []) if isinstance(x, dict) and x.get("id")]
    except (OSError, ValueError, requests.RequestException) as exc:
        print(f"[EMAIL] could not read {site['name']} positions: {str(exc)[:100]}")
        return []


def new_this_week(listings: list[dict], today: date) -> list[dict]:
    since, iso = (today - timedelta(days=DAYS)).isoformat(), today.isoformat()
    out = [x for x in listings
           if x.get("category", "main") == "main" and (x.get("first_seen") or "") >= since
           and (not x.get("deadline") or x["deadline"] >= iso)]
    # soonest deadline first, then positions without a deadline
    return sorted(out, key=lambda x: (x.get("deadline") or "9999", x.get("title", "")))


def nice_date(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d:%b} {d.day}"


def esc(text: str) -> str:
    return html.escape(text or "", quote=True)


def item(x: dict, base: str) -> str:
    where = esc(x.get("university", ""))
    when = f"apply by {nice_date(x['deadline'])}" if x.get("deadline") else "open until filled"
    return (f'<li style="margin:0 0 10px"><a href="{base}p/{esc(x["id"])}/" style="color:#1e6b4e;font-weight:600">'
            f'{esc(x.get("title", "Graduate position"))}</a><br><span style="color:#5b6b63">{where} · {when}</span></li>')


def build(sections: list[tuple[dict, list[dict]]], today: date) -> tuple[str, str]:
    total = sum(len(p) for _, p in sections)
    subject = f"{total} new funded grad position{'s' if total != 1 else ''} this week"
    parts = [f"<p>Hi! <strong>{total} new funded MS &amp; PhD position{'s were' if total != 1 else ' was'} added "
             f"this week.</strong> Here are the ones closing soonest:</p>"]
    for site, picks in sections:
        if not picks:
            continue
        parts.append(f'<h3 style="margin:24px 0 8px">{esc(site["short"])} <span style="color:#5b6b63;font-weight:400">'
                     f'({len(picks)} new)</span></h3>')
        parts.append('<ul style="padding-left:18px;margin:0">' + "".join(item(x, site["url"]) for x in picks[:MAX_PER_SECTION])
                     + "</ul>")
        parts.append(f'<p style="margin:6px 0 0"><a href="{site["url"]}" style="color:#1e6b4e">See all {len(picks)} →</a></p>')
    parts.append('<p style="margin-top:28px">Know someone looking for a funded MS or PhD? Forward this email.</p>')
    parts.append(f'<p style="color:#8a958f;font-size:12px">{esc(MAILING_ADDRESS)}</p>')
    return subject, "\n".join(parts)


def send(subject: str, body: str, key: str, draft: bool) -> str:
    headers = {"Authorization": f"Token {key}", "X-Buttondown-Live-Dangerously": "true"}
    payload = {"subject": subject, "body": body, "status": "draft" if draft else "about_to_send"}
    r = requests.post(API, json=payload, headers=headers, timeout=60)
    if r.status_code >= 400:
        raise RuntimeError(f"Buttondown said {r.status_code}: {r.text[:300]}")
    return r.json().get("id", "")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", action="store_true", help="print the email, send nothing")
    ap.add_argument("--draft", action="store_true", help="save it as a draft in Buttondown")
    ap.add_argument("--force", action="store_true", help="send even if one went out recently")
    a = ap.parse_args(argv)

    today = today_et()
    record = json.loads(RECORD.read_text(encoding="utf-8")) if RECORD.exists() else {"sent": []}
    last = max((s.get("date", "") for s in record["sent"] if s.get("status") == "sent"), default="")
    if not (a.preview or a.draft or a.force) and last and (today - date.fromisoformat(last)).days < GAP_DAYS:
        print(f"[EMAIL] the weekly email already went out on {last}.")
        return 0

    sections = [(s, new_this_week(load_listings(s), today)) for s in SITES]
    total = sum(len(p) for _, p in sections)
    if not total:
        print("[EMAIL] no new positions this week - nothing sent.")
        return 0
    subject, body = build(sections, today)
    if a.preview:
        print(subject + "\n\n" + body)
        return 0
    key = os.environ.get("BUTTONDOWN_API_KEY", "").strip()
    if not key:
        print("[EMAIL] BUTTONDOWN_API_KEY is not set - nothing sent.")
        return 1
    email_id = send(subject, body, key, draft=a.draft)
    status = "draft" if a.draft else "sent"
    record["sent"] = ([{"date": today.isoformat(), "status": status, "id": email_id, "positions": total}]
                      + record["sent"])[:100]
    RECORD.write_text(json.dumps(record, indent=1), encoding="utf-8")
    print(f"[EMAIL] {status}: {subject} (Buttondown id {email_id})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
