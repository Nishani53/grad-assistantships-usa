"""The title Google shows for a position page: degree, university, professor, topic.

The words students search for come first, because Google cuts long titles at the end. Only the <title> of the page
uses this. The position's own name on the page, on cards and in posts stays as it is.
"""
from __future__ import annotations

import re

_HONOR = re.compile(r"^(?:(?:A/|Assoc(?:iate|\.)?\s+|Assist(?:ant|\.)?\s+)?Prof(?:essor|\.)?|Drs?\.?)\s+", re.I)
_NOT_PERSON = re.compile(r"\b(lab|laboratory|group|team|center|centre|faculty|department|program|various|multiple|"
                         r"several|see|tbd|unknown|institute|university|advisor|committee|professors?)\b|[/@\d:;]", re.I)
_DEGREE = r"(?:Ph\.?\s?D\.?|Doctoral|Doctorate|M\.?\s?A\.?\s?Sc\.?|M\.?\s?E\.?\s?Sc\.?|M\.?\s?Sc\.?|M\.?\s?S\.?|M\.?\s?Eng\.?|Master(?:['’]?s)?(?: of (?:Engineering |Applied )?Science)?)"
_KIND = (r"(?:fully|funded|paid|open|graduate|grad|research|teaching|student|students|assistant|assistants|assistantship|"
         r"assistantships|position|positions|opportunity|opportunities|opening|openings|fellowship|fellowships|"
         r"studentship|studentships|scholarship|scholarships|project|projects|candidate|candidates|appointment|"
         r"researcher|researchers|postdoctoral|postdoc|postdocs|direct-entry|thesis-based|student-researcher|two|three|multiple|several|new|available|level|degree|program|thesis|and|or|the|a|an)")
_LEAD = re.compile(rf"^(?:(?:{_DEGREE}|{_KIND})(?![\w'’])[\s/,&+().-]*)+", re.I)
_LINK = re.compile(r"^(?:in|on|for|with a focus on|focused on|focusing on|to study|studying|[:–—-])\s*", re.I)


def people(advisor: str) -> str:
    """'Dr. Ruby Hammond' -> 'Ruby Hammond'. Empty when the text is not clearly one or two people's names."""
    text = re.sub(r",\s*(?:Jr|Sr|Ph\.?D|II|III)\.?(?=,|\s|$)", "", (advisor or "").strip(), flags=re.I)
    parts = [p.strip() for p in re.split(r",\s*(?:and\s+)?|\s+and\s+|\s*&\s*", text) if p.strip()]
    names = []
    for p in parts:
        name = p
        while _HONOR.match(name):
            name = _HONOR.sub("", name).strip()
        if _NOT_PERSON.search(name) or not 1 <= len(name.split()) <= 5:
            return ""
        if len(name.split()) == 1:                 # only a surname: fine as "Dr. Yao", too vague as "Yao"
            if name == p or len(parts) > 1:
                return ""
            name = "Dr. " + name if re.match(r"dr", p, re.I) else "Prof. " + name
        names.append(name)
    return " and ".join(names) if len(names) <= 2 else names[0]


def degree(x: dict) -> str:
    d = x.get("degree") or ""
    title = x.get("title") or ""
    master = "MASc" if re.search(r"\bM\.?\s?A\.?\s?Sc\b", title) else "MSc" if re.search(r"\bM\.?\s?Sc\b", title) else "MS"
    return {"PhD": "PhD", "MS": master, "MS or PhD": f"{master} or PhD"}.get(d, "Graduate position")


def topic(x: dict) -> str:
    """The title without 'Fully funded PhD position in'. The field when nothing useful is left."""
    title = re.sub(r"\s+", " ", x.get("title") or "").strip()
    rest = _LEAD.sub("", title, count=1)
    if rest != title:
        rest = _LINK.sub("", rest.strip()).strip(" -–—:,.")
    uni = x.get("university") or ""
    if uni:
        rest = re.sub(rf"\s*(?:\bat\b|[-–—,|@])\s*(?:the\s+)?{re.escape(uni)}\s*$", "", rest, flags=re.I).strip(" -–—:,.")
        rest = re.sub(rf"^at\s+(?:the\s+)?{re.escape(uni)}\s+(?:of|on|in)\s+", "", rest, flags=re.I)
    rest = re.sub(r"^the\s+|^\d\s+(?=\()", "", rest, flags=re.I)
    if re.fullmatch(r"\([^()]+\)", rest):
        rest = rest[1:-1]
    field = x.get("field") or ""
    surnames = {w.lower() for w in re.findall(r"[\w'’-]+", x.get("advisor") or "")}
    words = [w.lower() for w in re.findall(r"[\w'’-]+", rest)]
    empty = not words or all(w in surnames or w.isdigit() or w in ("fall", "spring", "summer") for w in words)
    only_people = re.search(r"\b(?:grad|graduate|phd|ms) students?$", rest, re.I)
    if len(rest) < 3 or empty or only_people or rest.startswith("@"):
        rest = "" if field.startswith("Other") else field
    return rest[:1].upper() + rest[1:] if rest[:1].islower() and " " in rest else rest


def search_title(x: dict, site: str) -> str:
    uni = (x.get("university") or "").strip()
    if uni.lower() in ("", "see posting", "university", "unknown", "not stated"):
        uni = ""
    head = degree(x) + (f" at {uni}" if uni else "")
    who = people(x.get("advisor") or "")
    if who:
        head += f" with {who}"
    about = topic(x)
    text = f"{head}: {about}" if about else head
    return f"{text} | {site}" if len(text) + len(site) + 3 <= 65 else text
