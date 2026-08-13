from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List

import yaml


@dataclass(frozen=True)
class Search:
    keywords: str
    location: str = ""
    date_posted: str = "past_week"
    workplace_type: str = "any"
    experience_level: str = "any"


@dataclass(frozen=True)
class Preferences:
    include_keywords: List[str] = field(default_factory=list)
    exclude_keywords: List[str] = field(default_factory=list)
    preferred_locations: List[str] = field(default_factory=list)
    minimum_match_score: int = 50
    max_applications_per_run: int = 5
    easy_apply_only: bool = True


@dataclass(frozen=True)
class Applicant:
    resume_path: Path
    name: str = ""
    email: str = ""
    headline: str = ""
    phone: str = ""
    city: str = ""
    years_of_experience: str = ""
    current_company: str = ""
    notice_period: str = ""
    salary_expectation: str = ""
    current_ctc: str = ""
    expected_ctc: str = ""
    accepts_contract_roles: str = ""
    accepts_b2b_contract: str = ""
    accepts_us_timezone_overlap: str = ""
    accepts_background_check: str = ""
    accepts_remote_work: str = ""


@dataclass(frozen=True)
class Browser:
    headless: bool = False
    slow_mo_ms: int = 250
    profile_dir: Path = Path("browser-profile")


@dataclass(frozen=True)
class AI:
    enabled: bool = True
    model: str = "gpt-5.4-nano"
    minimum_confidence: float = 0.85
    max_calls_per_run: int = 25
    timeout_seconds: float = 20.0


@dataclass(frozen=True)
class Config:
    root: Path
    searches: List[Search]
    preferences: Preferences
    applicant: Applicant
    answers: Dict[str, str]
    browser: Browser
    ai: AI = field(default_factory=AI)


def _path_from(root: Path, value: str) -> Path:
    path = Path(value).expanduser()
    return path if path.is_absolute() else (root / path).resolve()


def load_config(path: Path) -> Config:
    path = path.resolve()
    with path.open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}

    root = path.parent
    searches = [Search(**item) for item in raw.get("searches", [])]
    if not searches:
        raise ValueError("At least one search is required in config.yml")

    pref = raw.get("preferences", {})
    applicant = raw.get("applicant", {})
    browser = raw.get("browser", {})
    ai = raw.get("ai", {})
    resume_value = applicant.pop("resume_path", "resume/resume.pdf")
    profile_value = browser.pop("profile_dir", "browser-profile")

    config = Config(
        root=root,
        searches=searches,
        preferences=Preferences(**pref),
        applicant=Applicant(resume_path=_path_from(root, resume_value), **applicant),
        answers={str(k).lower(): str(v) for k, v in raw.get("answers", {}).items()},
        browser=Browser(profile_dir=_path_from(root, profile_value), **browser),
        ai=AI(**ai),
    )
    if not 0 <= config.preferences.minimum_match_score <= 100:
        raise ValueError("minimum_match_score must be between 0 and 100")
    if config.preferences.max_applications_per_run < 1:
        raise ValueError("max_applications_per_run must be at least 1")
    if not 0 <= config.ai.minimum_confidence <= 1:
        raise ValueError("ai.minimum_confidence must be between 0 and 1")
    if config.ai.max_calls_per_run < 0:
        raise ValueError("ai.max_calls_per_run cannot be negative")
    return config


def config_to_dict(config: Config) -> dict:
    return {
        "searches": [
            {
                "keywords": item.keywords,
                "location": item.location,
                "date_posted": item.date_posted,
                "workplace_type": item.workplace_type,
                "experience_level": item.experience_level,
            }
            for item in config.searches
        ],
        "preferences": {
            "include_keywords": config.preferences.include_keywords,
            "exclude_keywords": config.preferences.exclude_keywords,
            "preferred_locations": config.preferences.preferred_locations,
            "minimum_match_score": config.preferences.minimum_match_score,
            "max_applications_per_run": config.preferences.max_applications_per_run,
            "easy_apply_only": config.preferences.easy_apply_only,
        },
        "applicant": {
            "resume_path": str(config.applicant.resume_path.relative_to(config.root))
            if config.applicant.resume_path.is_relative_to(config.root)
            else str(config.applicant.resume_path),
            "name": config.applicant.name,
            "email": config.applicant.email,
            "headline": config.applicant.headline,
            "phone": config.applicant.phone,
            "city": config.applicant.city,
            "years_of_experience": config.applicant.years_of_experience,
            "current_company": config.applicant.current_company,
            "notice_period": config.applicant.notice_period,
            "salary_expectation": config.applicant.salary_expectation,
            "current_ctc": config.applicant.current_ctc,
            "expected_ctc": config.applicant.expected_ctc,
            "accepts_contract_roles": config.applicant.accepts_contract_roles,
            "accepts_b2b_contract": config.applicant.accepts_b2b_contract,
            "accepts_us_timezone_overlap": config.applicant.accepts_us_timezone_overlap,
            "accepts_background_check": config.applicant.accepts_background_check,
            "accepts_remote_work": config.applicant.accepts_remote_work,
        },
        "answers": config.answers,
        "browser": {
            "headless": config.browser.headless,
            "slow_mo_ms": config.browser.slow_mo_ms,
            "profile_dir": str(config.browser.profile_dir.relative_to(config.root))
            if config.browser.profile_dir.is_relative_to(config.root)
            else str(config.browser.profile_dir),
        },
        "ai": {
            "enabled": config.ai.enabled,
            "model": config.ai.model,
            "minimum_confidence": config.ai.minimum_confidence,
            "max_calls_per_run": config.ai.max_calls_per_run,
            "timeout_seconds": config.ai.timeout_seconds,
        },
    }


def save_config(path: Path, payload: dict) -> Config:
    path = path.resolve()
    safe = dict(payload)
    safe.setdefault("browser", {"headless": False, "slow_mo_ms": 250, "profile_dir": "browser-profile"})
    with path.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(safe, handle, sort_keys=False, allow_unicode=True)
    return load_config(path)
