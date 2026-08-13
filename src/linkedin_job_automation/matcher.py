from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable
import re

from .config import Preferences


@dataclass(frozen=True)
class MatchResult:
    score: int
    accepted: bool
    reasons: tuple


def _hits(text: str, terms: Iterable[str]) -> list:
    lowered = text.casefold()
    return [term for term in terms if term.casefold() in lowered]


ROLE_STOP_WORDS = {"developer", "engineer", "engineering", "senior", "junior", "lead", "software", "specialist", "remote"}


def _role_tokens(value: str) -> set:
    return {
        token
        for token in re.findall(r"[a-z0-9+#.]+", value.casefold().replace("full-stack", "full stack"))
        if len(token) > 1 and token not in ROLE_STOP_WORDS
    }


def score_job(
    title: str,
    company: str,
    location: str,
    description: str,
    preferences: Preferences,
    target_role: str = "",
) -> MatchResult:
    searchable = " ".join((title, company, location, description))
    excluded = _hits(searchable, preferences.exclude_keywords)
    if excluded:
        return MatchResult(0, False, ("excluded: " + ", ".join(excluded),))

    include_hits = _hits(searchable, preferences.include_keywords)
    location_hits = _hits("{} {}".format(location, description[:600]), preferences.preferred_locations)
    role_score = 0
    role_hits = []
    if target_role:
        target_tokens = _role_tokens(target_role)
        title_tokens = _role_tokens(title)
        role_hits = sorted(target_tokens & title_tokens)
        if target_tokens:
            role_score = round(35 * len(role_hits) / len(target_tokens))
        skill_score = min(50, len(include_hits) * 10)
        location_score = 15 if location_hits else 0
        score = min(100, role_score + skill_score + location_score)
    else:
        score = min(75, len(include_hits) * 25) + min(25, len(location_hits) * 25)
    reasons = []
    if include_hits:
        reasons.append("skills: " + ", ".join(include_hits))
    if location_hits:
        reasons.append("location: " + ", ".join(location_hits))
    if role_hits:
        reasons.append("role: " + ", ".join(role_hits))
    if not reasons:
        reasons.append("no preferred keywords matched")
    return MatchResult(score, score >= preferences.minimum_match_score, tuple(reasons))
