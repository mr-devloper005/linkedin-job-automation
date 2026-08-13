from linkedin_job_automation.config import Preferences
from linkedin_job_automation.matcher import score_job


def preferences():
    return Preferences(
        include_keywords=["python", "fastapi", "backend"],
        exclude_keywords=["unpaid", "internship"],
        preferred_locations=["remote"],
        minimum_match_score=35,
    )


def test_accepts_strong_skill_match():
    result = score_job("Python Backend Engineer", "Acme", "Remote", "Build FastAPI services", preferences())
    assert result.accepted is True
    assert result.score == 100


def test_exclusion_always_wins():
    result = score_job("Python Internship", "Acme", "Remote", "Unpaid role", preferences())
    assert result.accepted is False
    assert result.score == 0


def test_rejects_weak_match():
    result = score_job("Designer", "Acme", "London", "Figma and research", preferences())
    assert result.accepted is False


def test_resume_skills_and_target_role_reach_fifty_percent():
    result = score_job(
        "Full Stack Engineer",
        "Acme",
        "India",
        "Build React and Node.js products for remote teams",
        preferences().__class__(
            include_keywords=["React", "Node.js", "TypeScript"],
            preferred_locations=["India"],
            minimum_match_score=50,
        ),
        target_role="Full Stack Developer",
    )
    assert result.accepted is True
    assert result.score >= 50
