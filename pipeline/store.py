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
              "funding_status", "funding", "stipend", "tuition", "deadline", "deadline_note", "start_term", "international",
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
PROVINCE_ABBR = {
    "AB": "Alberta", "BC": "British Columbia", "MB": "Manitoba", "NB": "New Brunswick",
    "NL": "Newfoundland and Labrador", "NS": "Nova Scotia", "ON": "Ontario", "PE": "Prince Edward Island",
    "QC": "Quebec", "SK": "Saskatchewan", "NT": "Northwest Territories", "NU": "Nunavut", "YT": "Yukon",
}
PROVINCE_NAMES = set(PROVINCE_ABBR.values())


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
    """Normalise a US state or Canadian province to its full name ('' if unknown)."""
    v = web.clean(value).replace("Québec", "Quebec")
    if v.upper() in STATE_ABBR:
        return STATE_ABBR[v.upper()]
    if v.upper() in PROVINCE_ABBR:
        return PROVINCE_ABBR[v.upper()]
    for name in US_STATE_NAMES | PROVINCE_NAMES:
        if v.lower() == name.lower():
            return name
    return ""


def country_of(state: str, given: str) -> str:
    if state in PROVINCE_NAMES:
        return "Canada"
    if state:
        return "United States"
    return given if given in ("United States", "Canada") else ""


def make_listings(positions: list[dict], url: str, source: str, today: date, checked_by: str,
                  old: dict[str, dict], min_confidence: float | None = None) -> tuple[list[dict], list[str]]:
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
        if conf < (config.AI_MIN_CONFIDENCE if min_confidence is None else min_confidence):
            drops.append(f"low confidence ({conf:.2f}): {title[:60]}")
            continue
        deadline = rules.parse_any_date(p.get("deadline", "")) if p.get("deadline") else None
        if deadline and (today - deadline).days > config.KEEP_AFTER_DEADLINE_DAYS:
            drops.append(f"deadline long past: {title[:60]}")
            continue
        state = fix_state(p.get("state", ""))
        country = country_of(state, p.get("country", ""))
        if not state and rules.FOREIGN.search(f'{p.get("university", "")} {p.get("city", "")}'):
            drops.append(f"outside the US and Canada: {title[:60]}")
            continue
        if p.get("country") and p.get("country") not in ("United States", "Canada"):
            drops.append(f"outside the US and Canada: {title[:60]}")
            continue
        if p.get("relevance") == "Not related":
            drops.append(f"off-topic: {title[:60]}")
            continue
        lid = listing_id(norm, title)
        prev = old.get(lid, {})
        out.append(dict(
            id=lid, title=title,
            university=web.clean(p.get("university"))[:150] or "See posting",
            department=web.clean(p.get("department"))[:150],
            advisor=web.clean(p.get("advisor"))[:150],
            city=web.clean(p.get("city"))[:80], state=state, country=country or "United States",
            category="possible" if p.get("relevance") == "Possibly related" else "main",
            degree=p.get("degree") if p.get("degree") in ("MS", "PhD", "MS or PhD") else "Graduate (unspecified)",
            field=rules.is_valid_field(p.get("field", "")),
            topics=[web.clean(t)[:40] for t in (p.get("topics") or []) if web.clean(t)][:5],
            funding_status=p.get("funding_status") or "Not stated",
            funding=web.clean(p.get("funding"))[:200],
            stipend=web.clean(p.get("stipend"))[:120],
            tuition=p.get("tuition") if p.get("tuition") in ("Covered", "Partly covered") else "Not stated",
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


_STOP = set("""a an and the of in on for to at with from by graduate grad research assistantship assistantships
assistant position positions student students opportunity opportunities ms m s phd ph d master masters
science doctoral doctorate program project lab funded fully new open available seeking""".split())


def _tokens(title: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", title.lower()) if w not in _STOP and len(w) > 1}


def _uni(item: dict) -> str:
    return re.sub(r"[^a-z0-9]", "", item["university"].lower())[:40]


def _degrees_compatible(a: str, b: str) -> bool:
    loose = {"MS or PhD", "Graduate (unspecified)"}
    return a == b or a in loose or b in loose


def same_position(a: dict, b: dict) -> bool:
    """True if a and b look like the same opening (copies on different sites, small title changes)."""
    if _uni(a) != _uni(b) or not _degrees_compatible(a.get("degree", ""), b.get("degree", "")):
        return False
    ta, tb = _tokens(a["title"]), _tokens(b["title"])
    if ta == tb:
        return True
    if min(len(ta), len(tb)) < 2:
        return False
    return len(ta & tb) / len(ta | tb) >= 0.6


def _richness(item: dict) -> int:
    return sum(bool(item.get(k)) for k in ("deadline", "funding", "stipend", "advisor", "state", "summary", "start_term")) + \
        (2 if item.get("checked_by") == "AI" else 0) + (1 if ".edu" in item.get("url", "") else 0)


_NOTE_DATE = re.compile(r"^(?:(?:application )?deadline:?|apply by|applications? due(?: by)?|due|closes)?\s*"
                        r"([A-Z][a-z]+\.? \d{1,2},? 20\d\d)\s*(?:\((?:passed|closed|expired)\))?\.?$", re.I)


def deadline_from_note(item: dict) -> None:
    """The AI sometimes writes a plain date in the deadline note and leaves the deadline empty, so a closed
    position looks open. Move such a date to the deadline. Notes like "Review begins January 15" stay notes."""
    m = _NOTE_DATE.match((item.get("deadline_note") or "").strip()) if not item.get("deadline") else None
    d = rules.parse_any_date(m.group(1)) if m else None
    if d:
        item["deadline"], item["deadline_note"] = d.isoformat(), ""


def finalize(listings: list[dict], today: date) -> list[dict]:
    """Drop expired items and merge copies of the same position found on different sites."""
    keep: list[dict] = []
    for item in listings:
        deadline_from_note(item)
        if item.get("deadline") and item["deadline"] < (today - timedelta(days=config.KEEP_AFTER_DEADLINE_DAYS)).isoformat():
            continue
        if not item.get("deadline"):
            try:
                if (today - date.fromisoformat(item["first_seen"])).days > config.MAX_AGE_WITHOUT_DEADLINE_DAYS:
                    continue
            except (KeyError, ValueError):
                pass
        match = next((i for i, k in enumerate(keep) if same_position(k, item)), None)
        if match is not None:
            a, b = keep[match], item
            best, other = (a, b) if _richness(a) >= _richness(b) else (b, a)
            best = dict(best)
            best["sources"] = sorted(set(a.get("sources", [])) | set(b.get("sources", [])))
            best["also_at"] = sorted({u for u in (a.get("also_at", []) + b.get("also_at", []) + [other["url"]])
                                      if u != best["url"]})[:5]
            best["first_seen"] = min(a["first_seen"], b["first_seen"])
            if a.get("degree") != b.get("degree"):
                best["degree"] = "MS or PhD"
            keep[match] = best
        else:
            keep.append(item)

    def sort_key(x):
        return (x["first_seen"], x.get("deadline") or "9999")
    return sorted(keep, key=sort_key, reverse=True)


def save_outputs(listings: list[dict], state: dict, report: dict) -> None:
    now = datetime.now(ZoneInfo("America/New_York"))
    week_ago = (now.date() - timedelta(days=7)).isoformat()
    today = now.date().isoformat()
    open_now = [x for x in listings if (not x.get("deadline") or x["deadline"] >= today)
                and x.get("category", "main") == "main"]
    write_json(LISTINGS, {
        "site": config.SITE_NAME,
        "last_updated": now.strftime("%Y-%m-%d %H:%M %Z"),
        "count": len(open_now),
        "possibly_related": sum(1 for x in listings if x.get("category") == "possible"),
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
