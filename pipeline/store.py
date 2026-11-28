"""Reading/writing the data files and turning checked pages into listings."""
from __future__ import annotations

import csv
import hashlib
import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from . import config, rules, web

DATA = Path("data")
LISTINGS = DATA / "listings.json"
CSV_FILE = DATA / "listings.csv"
STATE = DATA / "state.json"
REPORT = DATA / "report.json"
MANUAL = DATA / "add_urls.txt"

CSV_FIELDS = ["title", "university", "department", "advisor", "city", "state", "degree", "field",
              "funding_status", "funding", "deadline", "deadline_note", "start_term", "international",
              "url", "first_seen", "last_checked"]
US_STATE_NAMES = set(rules.US_STATES.split("|"))
STATE_ABBR = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
    "CT": "Connecticut", "DE": "Delaware", "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho",
    "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana",
    "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
    "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York", "NC": "North Carolina",
    "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania",
    "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas",
    "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming", "PR": "Puerto Rico", "DC": "District of Columbia",
}


def read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False, sort_keys=False), encoding="utf-8")
    tmp.replace(path)


def read_manual_urls() -> list[str]:
    try:
        lines = MANUAL.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    return [ln.strip() for ln in lines if ln.strip() and not ln.strip().startswith("#") and web.safe_url(ln.strip())]


def text_hash(text: str) -> str:
    return hashlib.sha1(re.sub(r"\W+", "", text.lower())[:20000].encode()).hexdigest()[:16]


def listing_id(norm_url: str, title: str) -> str:
    return hashlib.sha1(f"{norm_url}|{title.lower().strip()}".encode()).hexdigest()[:12]


def fix_state(value: str) -> str:
    v = web.clean(value)
    if v.upper() in STATE_ABBR:
        return STATE_ABBR[v.upper()]
    for name in US_STATE_NAMES:
        if v.lower() == name.lower():
            return name
    return ""


def make_listings(positions: list[dict], url: str, source: str, today: date, checked_by: str,
                  old: dict[str, dict]) -> tuple[list[dict], list[str]]:
    """Validate positions returned by the checker. Returns (listings, reasons_for_drops)."""
    norm = web.normalize_url(url)
    out, drops = [], []
    for p in positions:
        title = web.clean(p.get("title"))[:220]
        if len(title) < 6:
            drops.append("no title")
            continue
        try:
            conf = float(p.get("confidence", 0))
        except (TypeError, ValueError):
            conf = 0.0
        if conf < config.AI_MIN_CONFIDENCE:
            drops.append(f"low confidence ({conf:.2f}): {title[:60]}")
            continue
        deadline = rules.parse_any_date(p.get("deadline", "")) if p.get("deadline") else None
        if deadline and (today - deadline).days > config.KEEP_AFTER_DEADLINE_DAYS:
            drops.append(f"deadline long past: {title[:60]}")
            continue
        state = fix_state(p.get("state", ""))
        lid = listing_id(norm, title)
        prev = old.get(lid, {})
        out.append(dict(
            id=lid, title=title,
            university=web.clean(p.get("university"))[:150] or "See posting",
            department=web.clean(p.get("department"))[:150],
            advisor=web.clean(p.get("advisor"))[:150],
            city=web.clean(p.get("city"))[:80], state=state,
            degree=p.get("degree") if p.get("degree") in ("MS", "PhD", "MS or PhD") else "Graduate (unspecified)",
            field=rules.is_valid_field(p.get("field", "")),
            topics=[web.clean(t)[:40] for t in (p.get("topics") or []) if web.clean(t)][:5],
            funding_status=p.get("funding_status") or "Not stated",
            funding=web.clean(p.get("funding"))[:200],
            deadline=deadline.isoformat() if deadline else "",
            deadline_note=web.clean(p.get("deadline_note"))[:120],
            start_term=web.clean(p.get("start_term"))[:60],
            international=p.get("international") or "Not stated",
            how_to_apply=web.clean(p.get("how_to_apply"))[:300],
            summary=web.clean(p.get("summary"))[:500],
            url=url,
            sources=sorted(set(prev.get("sources", [])) | {source}),
            first_seen=prev.get("first_seen", today.isoformat()),
            last_checked=today.isoformat(),
            checked_by=checked_by, confidence=round(conf, 2),
        ))
    return out, drops


def rule_positions(verdict: dict) -> list[dict]:
    ok = (verdict["is_graduate_position"] and verdict["is_specific_opening"] and verdict["related_field"]
          and verdict["in_usa"] and not verdict["is_closed"])
    return [verdict] if ok else []


def _dedupe_key(item: dict) -> str:
    t = re.sub(r"[^a-z0-9]", "", item["title"].lower())[:70]
    u = re.sub(r"[^a-z0-9]", "", item["university"].lower())[:40]
    return f"{t}|{u}"


def _richness(item: dict) -> int:
    return sum(bool(item.get(k)) for k in ("deadline", "funding", "advisor", "state", "summary", "start_term")) + \
        (2 if item.get("checked_by") == "AI" else 0) + (1 if ".edu" in item.get("url", "") else 0)


def finalize(listings: list[dict], today: date) -> list[dict]:
    """Drop expired items and merge copies of the same position found on different sites."""
    keep: dict[str, dict] = {}
    for item in listings:
        if item.get("deadline") and item["deadline"] < (today - timedelta(days=config.KEEP_AFTER_DEADLINE_DAYS)).isoformat():
            continue
        if not item.get("deadline"):
            try:
                if (today - date.fromisoformat(item["first_seen"])).days > config.MAX_AGE_WITHOUT_DEADLINE_DAYS:
                    continue
            except (KeyError, ValueError):
                pass
        key = _dedupe_key(item)
        if key in keep:
            a, b = keep[key], item
            best, other = (a, b) if _richness(a) >= _richness(b) else (b, a)
            best = dict(best)
            best["sources"] = sorted(set(a.get("sources", [])) | set(b.get("sources", [])))
            best["also_at"] = sorted({u for u in (a.get("also_at", []) + b.get("also_at", []) + [other["url"]])
                                      if u != best["url"]})[:5]
            best["first_seen"] = min(a["first_seen"], b["first_seen"])
            keep[key] = best
        else:
            keep[key] = item

    def sort_key(x):
        return (x["first_seen"], x.get("deadline") or "9999")
    return sorted(keep.values(), key=sort_key, reverse=True)


def save_outputs(listings: list[dict], state: dict, report: dict) -> None:
    now = datetime.now(ZoneInfo("America/New_York"))
    week_ago = (now.date() - timedelta(days=7)).isoformat()
    today = now.date().isoformat()
    open_now = [x for x in listings if not x.get("deadline") or x["deadline"] >= today]
    write_json(LISTINGS, {
        "site": config.SITE_NAME,
        "last_updated": now.strftime("%Y-%m-%d %H:%M %Z"),
        "count": len(open_now),
        "past_deadline": len(listings) - len(open_now),
        "new_this_week": sum(1 for x in open_now if x["first_seen"] >= week_ago),
        "fields": config.FIELDS,
        "listings": listings,
    })
    with CSV_FILE.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CSV_FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(listings)
    write_json(STATE, state)
    write_json(REPORT, report)
