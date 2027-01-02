"""Hashtags and the "follow" line, in one place, so every post uses the same ones.

Hashtags tell Facebook and Instagram what a post is about. A few exact ones work better than many general ones:
Facebook posts get 3, Instagram posts get 5 (Instagram's limit since December 2025).
"""
from __future__ import annotations

from collections import Counter

FOLLOW = "Follow for new positions every day"      # bottom of the cards
FOLLOW_SHORT = "Follow for new positions daily"    # small label on the single-position picture
FOLLOW_TEXT = "➕ Follow this page for new positions every day."            # in Facebook posts
FOLLOW_TEXT_IG = "➕ Follow @fundedgradpositions for new positions every day."  # in Instagram posts
FACEBOOK_MAX = 3
INSTAGRAM_MAX = 5


def _join(tags: list[str], most: int) -> str:
    return " ".join(list(dict.fromkeys(t for t in tags if t))[:most])


def field_tag(x: dict) -> str:
    from .facebook import FIELD_TAG
    from .fbeng import FIELD
    field = x.get("field") or ""
    return FIELD_TAG.get(field) or (FIELD[field][1] if field in FIELD else "")


def funding_tag(x: dict) -> str:
    """#FundedPhD only when the posting really says it is funded."""
    phd = "PhD" in (x.get("degree") or "")
    return "#FundedPhD" if phd and x.get("funding_status") == "Funded" else "#GradAssistantship"


def country_tag(x: dict) -> str:
    from .facebook import flag
    return "#StudyInCanada" if flag(x) == "🇨🇦" else "#StudyInUSA"


def one(x: dict) -> str:
    """Facebook, a post about one position."""
    return _join([field_tag(x) or "#GradSchool", funding_tag(x), country_tag(x)], FACEBOOK_MAX)


def many(picks: list[dict], first: str = "#GradSchool") -> str:
    """Facebook, a list of positions: two general tags and the most common field."""
    count = Counter(t for t in map(field_tag, picks) if t)
    top = count.most_common(1)[0][0] if count else ""
    return _join([first, "#GradAssistantship", top], FACEBOOK_MAX)


def instagram_one(x: dict, eng: bool = False) -> str:
    who = "#InternationalStudents" if x.get("international") == "Open to international applicants" else "#GradStudent"
    return _join([field_tag(x) or ("#Engineering" if eng else "#NaturalResources"), funding_tag(x),
                  country_tag(x), who, "#GradSchool"], INSTAGRAM_MAX).lower()


def instagram_reel(site: str) -> str:
    about = ["#Engineering"] if site == "eng" else ["#Forestry", "#Agriculture"]
    return _join(about + ["#GradAssistantship", "#StudyInUSA", "#GradSchool", "#PhD"], INSTAGRAM_MAX).lower()
