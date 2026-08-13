from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Iterable, Optional

from dotenv import load_dotenv
from pydantic import BaseModel, Field

from .config import Config


class FieldDecision(BaseModel):
    answer: Optional[str] = None
    grounded: bool = False
    confidence: float = Field(ge=0, le=1)
    reason: str = ""


PROTECTED_QUESTIONS = (
    "authorized to work",
    "work authorization",
    "sponsorship",
    "visa",
    "salary",
    "compensation",
    "hourly rate",
    "expected pay",
    "gender",
    "race",
    "ethnicity",
    "disability",
    "veteran",
    "sexual orientation",
    "religion",
    "date of birth",
    "security clearance",
    "background check",
    "relocate",
    "travel",
    "notice period",
    "start date",
    "terms and conditions",
    "privacy policy",
    "consent",
    "cover letter",
    "why do you want",
)


def ai_status(config: Config) -> dict:
    load_dotenv(config.root / ".env", override=False)
    configured = bool(os.getenv("OPENAI_API_KEY", "").strip())
    return {
        "enabled": config.ai.enabled,
        "configured": configured,
        "available": config.ai.enabled and configured,
        "model": config.ai.model,
        "minimum_confidence": config.ai.minimum_confidence,
        "message": (
            "AI field mapping is ready"
            if config.ai.enabled and configured
            else "Add OPENAI_API_KEY to .env"
            if config.ai.enabled
            else "AI field mapping is disabled"
        ),
    }


class AIFieldAnswerer:
    """Maps application fields to candidate facts without inventing answers."""

    def __init__(self, config: Config):
        self.config = config
        self.calls = 0
        self.cache = {}
        self._client = None
        load_dotenv(config.root / ".env", override=False)

    @property
    def available(self) -> bool:
        return (
            self.config.ai.enabled
            and bool(os.getenv("OPENAI_API_KEY", "").strip())
            and self.calls < self.config.ai.max_calls_per_run
        )

    @staticmethod
    def is_protected(question: str) -> bool:
        normalized = re.sub(r"\s+", " ", question.casefold())
        return any(term in normalized for term in PROTECTED_QUESTIONS)

    def answer(self, question: str, field_type: str = "text", options: Iterable[str] = ()) -> Optional[str]:
        question = re.sub(r"\s+", " ", question).strip()
        choices = [re.sub(r"\s+", " ", item).strip() for item in options if str(item).strip()]
        cache_key = (question.casefold(), field_type, tuple(item.casefold() for item in choices))
        if cache_key in self.cache:
            return self.cache[cache_key]
        if not question or not self.available:
            self.cache[cache_key] = None
            return None
        if self.is_protected(question) and not self._has_explicit_protected_fact(question):
            self.cache[cache_key] = None
            return None

        try:
            decision = self._request(question, field_type, choices)
            answer = self._validate(decision, question, field_type, choices)
            if answer is None and self._technology_no_fallback(question, choices, decision):
                answer = next(item for item in choices if item.casefold() == "no")
        except Exception as exc:
            print("OpenAI field mapping skipped: {}".format(str(exc)[:180]), flush=True)
            answer = None
        self.cache[cache_key] = answer
        return answer

    def _technology_no_fallback(self, question: str, choices: list[str], decision: FieldDecision) -> bool:
        """Treat an AI abstention as No only for resume-grounded technology experience."""
        if decision.grounded or self.is_protected(question):
            return False
        normalized_choices = {item.casefold() for item in choices}
        if normalized_choices != {"yes", "no"}:
            return False
        label = question.casefold()
        return any(
            phrase in label
            for phrase in ("experience with", "experience in", "familiar with", "have you used", "worked with")
        )

    def _has_explicit_protected_fact(self, question: str) -> bool:
        """Allow AI wording-mapping for protected fields only when the user saved the fact."""
        label = question.casefold()
        applicant = self.config.applicant
        if any(term in label for term in ("salary", "compensation", "pay", "ctc", "hourly rate")):
            return bool(applicant.salary_expectation or applicant.current_ctc or applicant.expected_ctc)
        if "background check" in label:
            return bool(applicant.accepts_background_check)
        if "notice period" in label or "start date" in label:
            return bool(applicant.notice_period)
        if any(term in label for term in ("authorized to work", "work authorization", "sponsorship", "visa")):
            return any(
                any(term in key for term in ("authorized", "authorization", "sponsorship", "visa"))
                for key in self.config.answers
            )
        return False

    def _request(self, question: str, field_type: str, choices: list[str]) -> FieldDecision:
        if self._client is None:
            from openai import OpenAI

            self._client = OpenAI(timeout=self.config.ai.timeout_seconds, max_retries=1)
        self.calls += 1
        facts = self._candidate_facts(question)
        response = self._client.responses.parse(
            model=self.config.ai.model,
            reasoning={"effort": "none"},
            instructions=(
                "You map one LinkedIn Easy Apply field to supplied candidate facts. "
                "Never infer or invent facts. Return grounded=false and answer=null when the facts do not explicitly support an answer. "
                "For choice/radio/select fields, answer must exactly equal one supplied option. "
                "For yes/no technology-experience questions, use the extracted resume skills and resume summary: answer Yes when the resume supports the requested capability, and No when every specifically named technology is absent from both. "
                "For numeric experience questions, use a number only when the requested skill and duration are explicitly supported; otherwise abstain. "
                "Protected legal, compensation, consent, relocation, travel, clearance, or personal-preference questions may be mapped only from an explicit saved screening answer or explicit application preference. "
                "Never derive compensation or consent from job text, general experience, location, or market rates. Never answer demographic questions."
            ),
            input=json.dumps(
                {"question": question, "field_type": field_type, "options": choices, "candidate_facts": facts},
                ensure_ascii=False,
            ),
            text_format=FieldDecision,
        )
        if response.output_parsed is None:
            raise RuntimeError("model returned no structured decision")
        return response.output_parsed

    def _candidate_facts(self, question: str) -> dict:
        """Send only facts relevant to this field; contact details are opt-in by label."""
        label = question.casefold()
        applicant = self.config.applicant
        facts = {}
        mappings = (
            (("name",), "full_name", applicant.name),
            (("email",), "email", applicant.email),
            (("phone", "mobile"), "phone", applicant.phone),
            (("headline", "job title", "current role"), "headline", applicant.headline),
            (("city", "location", "country"), "location", applicant.city),
            (("company", "employer"), "current_company", applicant.current_company),
        )
        for terms, key, value in mappings:
            if value and any(term in label for term in terms):
                facts[key] = value
        if (
            "experience" in label
            or "year" in label
            or any(term in label for term in ("api", " ai", "llm", "technology", "services", "prompt"))
            or any(skill.casefold() in label for skill in self.config.preferences.include_keywords)
        ):
            facts["years_of_experience"] = applicant.years_of_experience
            facts["resume_skills"] = self.config.preferences.include_keywords
            profile_path = self.config.root / "data" / "resume-profile.json"
            try:
                profile = json.loads(profile_path.read_text(encoding="utf-8")) if profile_path.is_file() else {}
                if profile.get("summary"):
                    facts["resume_summary"] = profile["summary"]
            except (OSError, ValueError, TypeError):
                pass

        application_preferences = {
            "accepts_contract_roles": applicant.accepts_contract_roles,
            "accepts_b2b_contract": applicant.accepts_b2b_contract,
            "accepts_us_timezone_overlap": applicant.accepts_us_timezone_overlap,
            "accepts_background_check": applicant.accepts_background_check,
            "accepts_remote_work": applicant.accepts_remote_work,
        }
        explicit_preferences = {key: value for key, value in application_preferences.items() if value}
        if explicit_preferences:
            facts["application_preferences"] = explicit_preferences
        if applicant.current_ctc and "ctc" in label and "current" in label:
            facts["current_ctc"] = applicant.current_ctc
        if applicant.expected_ctc and "ctc" in label and "expected" in label:
            facts["expected_ctc"] = applicant.expected_ctc
        if applicant.salary_expectation and any(term in label for term in ("salary", "compensation", "pay")):
            facts["salary_expectation"] = applicant.salary_expectation
        if self.config.answers:
            facts["saved_screening_answers"] = self.config.answers
        return facts

    def _validate(
        self,
        decision: FieldDecision,
        question: str,
        field_type: str,
        choices: list[str],
    ) -> Optional[str]:
        if not decision.grounded or decision.confidence < self.config.ai.minimum_confidence or not decision.answer:
            return None
        answer = re.sub(r"\s+", " ", decision.answer).strip()
        if not answer or len(answer) > 250:
            return None
        if choices:
            exact = {item.casefold(): item for item in choices}
            return exact.get(answer.casefold())
        if field_type == "number" or "how many years" in question.casefold():
            match = re.fullmatch(r"\d+(?:\.\d+)?", answer)
            return match.group(0) if match else None
        return answer
