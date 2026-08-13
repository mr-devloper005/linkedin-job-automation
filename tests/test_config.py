from pathlib import Path

import pytest

from linkedin_job_automation.config import load_config


def test_loads_and_resolves_relative_paths(tmp_path: Path):
    config_path = tmp_path / "config.yml"
    config_path.write_text(
        """searches:\n  - keywords: Python\n    location: Remote\napplicant:\n  resume_path: resume/cv.pdf\n""",
        encoding="utf-8",
    )
    config = load_config(config_path)
    assert config.searches[0].keywords == "Python"
    assert config.applicant.resume_path == (tmp_path / "resume/cv.pdf").resolve()


def test_requires_a_search(tmp_path: Path):
    config_path = tmp_path / "config.yml"
    config_path.write_text("searches: []\n", encoding="utf-8")
    with pytest.raises(ValueError, match="At least one search"):
        load_config(config_path)

