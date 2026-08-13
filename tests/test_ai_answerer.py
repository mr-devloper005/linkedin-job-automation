from pathlib import Path

from linkedin_job_automation.ai_answerer import AIFieldAnswerer, FieldDecision, ai_status
from linkedin_job_automation.config import AI, Applicant, Browser, Config, Preferences, Search


def config_for(tmp_path: Path) -> Config:
    return Config(
        root=tmp_path,
        searches=[Search("Full Stack Developer", "India")],
        preferences=Preferences(include_keywords=["React", "Python", "Node.js"]),
        applicant=Applicant(
            tmp_path / "resume.pdf",
            name="Yash Nihalani",
            headline="Full Stack Developer",
            city="India",
            years_of_experience="1.5",
        ),
        answers={},
        browser=Browser(profile_dir=tmp_path / "browser"),
        ai=AI(),
    )


def test_ai_status_never_exposes_key(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "secret-test-key")
    status = ai_status(config_for(tmp_path))
    assert status["available"] is True
    assert "secret-test-key" not in repr(status)


def test_ai_abstains_from_sensitive_questions_without_calling_model(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "secret-test-key")
    answerer = AIFieldAnswerer(config_for(tmp_path))
    monkeypatch.setattr(answerer, "_request", lambda *args: (_ for _ in ()).throw(AssertionError("must not call")))
    assert answerer.answer("Will you now or in future require visa sponsorship?", "radio", ["Yes", "No"]) is None
    assert answerer.calls == 0


def test_ai_can_semantically_map_protected_question_from_saved_fact(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "secret-test-key")
    config = config_for(tmp_path)
    config = Config(
        root=config.root,
        searches=config.searches,
        preferences=config.preferences,
        applicant=Applicant(config.applicant.resume_path, current_ctc="6.5"),
        answers=config.answers,
        browser=config.browser,
        ai=config.ai,
    )
    answerer = AIFieldAnswerer(config)
    monkeypatch.setattr(
        answerer,
        "_request",
        lambda *args: FieldDecision(answer="6.5", grounded=True, confidence=0.99, reason="explicit current CTC"),
    )
    assert answerer.answer("What is your present annual CTC?", "number") == "6.5"


def test_ai_receives_resume_summary_for_unexpected_technology_question(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "secret-test-key")
    config = config_for(tmp_path)
    profile_dir = tmp_path / "data"
    profile_dir.mkdir()
    (profile_dir / "resume-profile.json").write_text(
        '{"summary":"Built AI integrations using OpenAI API and REST APIs."}', encoding="utf-8"
    )
    answerer = AIFieldAnswerer(config)
    facts = answerer._candidate_facts("Do you integrate third-party APIs and AI/LLM services?")
    assert "OpenAI API" in facts["resume_summary"]
    assert facts["resume_skills"] == ["React", "Python", "Node.js"]


def test_ai_abstention_becomes_no_for_unlisted_technology_yes_no_question(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "secret-test-key")
    answerer = AIFieldAnswerer(config_for(tmp_path))
    monkeypatch.setattr(
        answerer,
        "_request",
        lambda *args: FieldDecision(answer=None, grounded=False, confidence=0.98, reason="not present in resume"),
    )
    assert answerer.answer(
        "Do you have experience with Bedrock, SageMaker, Step Functions, or EventBridge?",
        "radio",
        ["Yes", "No"],
    ) == "No"


def test_ai_accepts_only_grounded_exact_choice(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "secret-test-key")
    answerer = AIFieldAnswerer(config_for(tmp_path))
    monkeypatch.setattr(
        answerer,
        "_request",
        lambda *args: FieldDecision(answer="India", grounded=True, confidence=0.96, reason="candidate city"),
    )
    assert answerer.answer("Country", "select", ["India", "United States"]) == "India"
    answerer.cache.clear()
    monkeypatch.setattr(
        answerer,
        "_request",
        lambda *args: FieldDecision(answer="Bharat", grounded=True, confidence=0.99, reason="synonym"),
    )
    assert answerer.answer("Country", "select", ["India", "United States"]) is None


def test_ai_rejects_low_confidence_answer(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "secret-test-key")
    answerer = AIFieldAnswerer(config_for(tmp_path))
    monkeypatch.setattr(
        answerer,
        "_request",
        lambda *args: FieldDecision(answer="1.5", grounded=True, confidence=0.5, reason="uncertain"),
    )
    assert answerer.answer("How many years of React experience?", "number") is None
