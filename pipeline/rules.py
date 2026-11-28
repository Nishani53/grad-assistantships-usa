"""Fast, free keyword rules.

They do two jobs:
1. PRE-FILTER: decide whether a link is worth an AI check at all (saves quota).
2. FALLBACK: if no AI key is set (or the daily AI quota is used up), give a
   cautious rule-based verdict so the site still updates.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from . import config

GRAD = re.compile(
    r"\b(?:graduate|grad\.?\s+(?:student|position|assistant)|assistantships?|ph\.?\s?d\.?|doctoral|doctorate|"
    r"m\.\s?s\.?|ms\s+(?:student|position|assistantship|or|and|/)|master'?s|masters|msc|m\.sc\.?|"
    r"fellowships?|research assistant(?:ship)?|gra\b|recruiting\s+(?:a\s+)?students?)",
    re.I,
)
STRONG_GRAD = re.compile(
    r"assistantship|ph\.?\s?d\.?\s+(?:student|position|opportunit|candidate|project)|"
    r"m\.\s?s\.?\s+(?:student|position|opportunit)|master'?s\s+(?:student|position|opportunit)|"
    r"graduate\s+(?:student|research|position|opportunit|fellowship)|(?:ph\.?\s?d|m\.?s|graduate)\s+students?\b",
    re.I,
)
NOT_GRAD_TITLE = re.compile(
    r"\b(?:post-?doc(?:toral)?|faculty|professor|lecturer|instructor|dean|director|chair|department head|"
    r"technician|technologist|intern(?:ship)?|seasonal|crew|field assistant|undergraduate|reu\b|"
    r"high school|volunteer|webinar|workshop|conference|symposium|course|training|coordinator|manager|"
    r"specialist|analyst|forester\b|biologist\b|scientist\b|engineer\b|extension agent|award|scholarship deadline)",
    re.I,
)
GENERIC_TITLE = re.compile(
    r"^(?:graduate (?:programs?|admissions?|funding|school|studies|assistantships?|opportunities|students?)|"
    r"assistantships?(?: and fellowships)?|funding|current openings?|opportunities|open positions|positions available|"
    r"join (?:us|the lab|our lab)|careers?|jobs?|apply(?: now)?|home|research|people|news|contact(?: us)?)$",
    re.I,
)
FIELD_SIGNAL = re.compile(
    r"forest|silvic|timber|wood|tree|arbor|agri|agro|crop|farm|soil|plant|seed|weed|pest|entomolog|insect|pollinat|"
    r"horticult|greenhouse|fruit|vegetab|turf|animal|livestock|cattle|dairy|poultry|swine|beef|food|nutrition|"
    r"wildlife|fish|aquat|aquacult|marine|wetland|ecolog|conserv|biodivers|habitat|range|grassland|prairie|"
    r"water|hydrolog|watershed|irrigat|stream|river|lake|climat|carbon|biogeochem|nitrogen|environment|"
    r"remote sens|gis\b|geospatial|lidar|natural resource|sustainab|bioenergy|biofuel|pathogen|patholog|"
    r"microb|fung|genetic|genomic|breed|phenotyp|econom|policy|ecosystem|restoration|invasive|fire|drought|"
    r"bird|mammal|deer|bee|herpet|reptile|amphib|fox|wolf|mussel|turtle|salmon|trout|elk|moose",
    re.I,
)
CA_PROVINCES = ("Alberta|British Columbia|Manitoba|New Brunswick|Newfoundland and Labrador|Nova Scotia|"
                "Ontario|Prince Edward Island|Quebec|Québec|Saskatchewan|Northwest Territories|Nunavut|Yukon")
CANADA_SIGNAL = re.compile(rf"\b(?:Canada|Canadian|NSERC|{CA_PROVINCES})\b")
# Countries outside the US and Canada (positions there are not listed).
FOREIGN = re.compile(
    r"\b(?:United Kingdom|England|Scotland|Wales|Ireland|Germany|France|Netherlands|Belgium|Sweden|Norway|"
    r"Denmark|Finland|Switzerland|Austria|Spain|Portugal|Italy|Czech|Poland|Australia|New Zealand|"
    r"China|Japan|Korea|India|Pakistan|Bangladesh|Nepal|Brazil|Chile|Argentina|Mexico|South Africa|Kenya|Israel)\b"
)
US_STATES = (
    "Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Georgia|Hawaii|Idaho|"
    "Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|"
    "Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|New York|"
    "North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|South Carolina|"
    "South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|Washington|West Virginia|Wisconsin|Wyoming|"
    "Puerto Rico|District of Columbia"
)
US_SIGNAL = re.compile(rf"\b(?:{US_STATES}|United States|U\.S\.A?\.?|USA|USDA|NSF|land[- ]grant)\b")
STATE_RE = re.compile(rf"\b({US_STATES})\b")

DEGREE_MS = re.compile(r"(?<![a-z])(?:m\.\s?s\.?|ms|msc|m\.sc\.?|master'?s|masters)(?![a-z])", re.I)
DEGREE_PHD = re.compile(r"(?<![a-z])(?:ph\.?\s?d\.?|doctoral|doctorate)(?![a-z])", re.I)

MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec"
DEADLINE = re.compile(
    rf"(?:application deadline|deadline|apply by|applications? (?:are )?due|review of applications (?:will )?begins?|"
    rf"priority (?:deadline|consideration)(?: date)?|closing date|close[sd]? on)\s*(?:is|:|–|-|on)?\s*"
    rf"((?:{MONTHS})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+20\d\d|\d{{1,2}}/\d{{1,2}}/(?:20)?\d\d|20\d\d-\d\d-\d\d)",
    re.I,
)
STIPEND = re.compile(r"\$\s?\d{1,3}(?:,\d{3})+(?:\s*(?:-|–|to)\s*\$?\s?\d{1,3}(?:,\d{3})+)?(?:\s*(?:per|/|a)\s*(?:year|yr|annum|month|mo))?", re.I)
INTL_NO = re.compile(r"(?:must be|only)\s+(?:a\s+)?(?:u\.?s\.?\s+citizens?|citizens? of the united states)|u\.?s\.?\s+citizenship (?:is )?required|citizens? or permanent residents? only", re.I)
INTL_YES = re.compile(r"international (?:students|applicants|candidates) (?:are )?(?:welcome|encouraged|eligible)|open to (?:all|international) (?:applicants|students)", re.I)
EXPIRED = re.compile(r"\b(?:position (?:has been |is )?filled|no longer (?:available|accepting)|this position is closed|applications? (?:are )?closed|expired)\b", re.I)


def looks_graduate(title: str, snippet: str = "", mixed: bool = True) -> bool:
    """Cheap pre-filter used before spending an AI check."""
    title = (title or "").strip()
    if len(title) < 6 or GENERIC_TITLE.fullmatch(title):
        return False
    text = f"{title} {snippet}"
    if NOT_GRAD_TITLE.search(title) and not STRONG_GRAD.search(title):
        return False
    if not mixed:
        return True
    return bool(GRAD.search(title) or STRONG_GRAD.search(snippet[:600]))


def parse_any_date(value: str) -> date | None:
    v = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", str(value or "").strip().replace(".", ""), flags=re.I)
    v = re.sub(r"\s+", " ", v.replace(",", ", ")).replace(" ,", ",")
    for fmt in ("%Y-%m-%d", "%B %d, %Y", "%b %d, %Y", "%B %d %Y", "%b %d %Y", "%m/%d/%Y", "%m/%d/%y"):
        try:
            return datetime.strptime(v.replace(", ,", ","), fmt).date()
        except ValueError:
            continue
    if v.lower().startswith("sept"):
        return parse_any_date("Sep" + v[4:])
    return None


def find_deadline(text: str) -> date | None:
    m = DEADLINE.search(text or "")
    return parse_any_date(m.group(1)) if m else None


def degree_of(title: str, text: str = "") -> str:
    scope = title if (DEGREE_MS.search(title) or DEGREE_PHD.search(title)) else text[:1500]
    ms, phd = bool(DEGREE_MS.search(scope)), bool(DEGREE_PHD.search(scope))
    return "MS or PhD" if ms and phd else "PhD" if phd else "MS" if ms else "Graduate (unspecified)"


_FIELD_RULES = [
    ("Forestry & Forest Ecology", r"forest|silvic|timber|wood|tree"),
    ("Plant Pathology, Entomology & Weed Science", r"patholog|pathogen|entomolog|insect|weed|nematod|pest"),
    ("Plant Science, Breeding & Genetics", r"breed|genetic|genomic|phenotyp|plant (?:science|biology|physiology)"),
    ("Soil Science", r"\bsoil"),
    ("Agronomy & Crop Science", r"agronom|crop|cropping|corn|soybean|wheat|cotton|rice"),
    ("Horticulture", r"horticult|greenhouse|fruit|vegetab|orchard|turf|controlled environment"),
    ("Animal, Dairy & Poultry Science", r"animal science|livestock|cattle|dairy|poultry|swine|beef|ruminant"),
    ("Food Science & Nutrition", r"food|nutrition|postharvest"),
    ("Wildlife & Fisheries", r"wildlife|fish|aquacult|bird|mammal|deer|herpet|avian|waterfowl|fox|wolf|bear|elk|moose|turtle|salmon|trout|amphib|\bbats?\b|rabbit|cottontail|mussel|carnivore|ungulate"),
    ("Water, Hydrology & Watersheds", r"hydrolog|watershed|irrigat|water quality|stream|groundwater"),
    ("Remote Sensing, GIS & Data Science", r"remote sens|\bgis\b|geospatial|lidar|machine learning|data science|uav|drone"),
    ("Climate, Carbon & Environmental Science", r"climat|carbon|biogeochem|greenhouse gas|environmental science"),
    ("Agricultural & Resource Economics, Policy", r"econom|policy|human dimensions|social science"),
    ("Rangeland & Grassland Science", r"rangeland|grassland|prairie|grazing"),
    ("Agricultural & Biological Engineering", r"engineering"),
    ("Ecology & Conservation", r"ecolog|conserv|biodivers|restoration|invasive|wetland|habitat"),
]


def field_of(title: str, text: str = "") -> str:
    for scope in (title, text[:1500]):
        for name, pattern in _FIELD_RULES:
            if re.search(pattern, scope, re.I):
                return name
    return "Other related field"


def international_of(text: str) -> str:
    if INTL_NO.search(text or ""):
        return "US citizens / permanent residents only"
    if INTL_YES.search(text or ""):
        return "Open to international applicants"
    return "Not stated"


def institution_of(text: str) -> str:
    for pattern in (
        r"(?:University of [A-Z][A-Za-z&.\-]+(?: [A-Z][A-Za-z&.\-]+){0,3})",
        r"(?:[A-Z][A-Za-z&.\-]+(?: [A-Z][A-Za-z&.\-]+){0,3} (?:State )?University)",
        r"(?:[A-Z][A-Za-z&.\-]+(?: [A-Z][A-Za-z&.\-]+){0,3} (?:College|Institute of Technology))",
    ):
        m = re.search(pattern, text or "")
        if m:
            return m.group(0).strip()
    return ""


def rule_verdict(title: str, text: str, url: str, today: date) -> dict:
    """Cautious verdict without AI. Returns the same shape as the AI checker."""
    host = re.sub(r"^https?://(www\.)?", "", url).split("/")[0].lower()
    body = text[:6000]
    deadline = find_deadline(body)
    is_edu = host.endswith(".edu")
    graduate = bool(STRONG_GRAD.search(title) or (GRAD.search(title) and STRONG_GRAD.search(body[:2500])))
    if NOT_GRAD_TITLE.search(title) and not STRONG_GRAD.search(title):
        graduate = False
    specific = not GENERIC_TITLE.fullmatch(title.strip())
    related = bool(FIELD_SIGNAL.search(title) or len(FIELD_SIGNAL.findall(body[:3000])) >= 3)
    foreign = bool(FOREIGN.search(title) or (FOREIGN.search(body[:1500]) and not US_SIGNAL.search(body[:3000])))
    in_usa = (is_edu or host.endswith(".ca") or bool(US_SIGNAL.search(body[:4000]))
              or bool(CANADA_SIGNAL.search(body[:4000]))) and not foreign
    expired = bool(EXPIRED.search(body[:3000])) or bool(
        deadline and deadline < today - timedelta(days=config.KEEP_AFTER_DEADLINE_DAYS))
    stipend = STIPEND.search(body)
    state = STATE_RE.search(body[:4000])
    ok = graduate and specific and related and in_usa and not expired
    return dict(
        is_graduate_position=graduate, is_specific_opening=specific, related_field=related,
        in_usa=in_usa, is_closed=expired, confidence=0.65 if ok else 0.3,
        title=title[:200], university=institution_of(title + " " + body[:2000]),
        department="", advisor="", state=state.group(1) if state else "",
        degree=degree_of(title, body), field=field_of(title, body), topics=[],
        funding=stipend.group(0) if stipend else "", funding_status="Stated" if stipend else "Not stated",
        deadline=deadline.isoformat() if deadline else "", start_term="",
        international=international_of(body), summary="", checked_by="rules",
        reason="rule-based check (no AI available)",
    )


def is_valid_field(name: str) -> str:
    return name if name in config.FIELDS else "Other related field"
