from pathlib import Path

import pytest

from linkedin_job_automation.config import Applicant, Browser, Config, Preferences, Search
from linkedin_job_automation.linkedin import LinkedInBot, build_search_url, extract_job_id, focused_job_url
from linkedin_job_automation.tracker import ApplicationTracker


def test_search_url_encodes_filters():
    url = build_search_url(Search("Python Developer", "New Delhi"), True)
    assert "keywords=Python+Developer" in url
    assert "location=New+Delhi" in url
    assert "f_AL=true" in url
    assert "f_TPR=r604800" in url


def test_search_url_supports_time_workplace_and_experience_filters():
    url = build_search_url(Search("Designer", "India", "past_24_hours", "remote", "mid_senior"), True)
    assert "f_TPR=r86400" in url
    assert "f_WT=2" in url
    assert "f_E=4" in url


def test_extracts_job_id_from_common_urls():
    assert extract_job_id("https://www.linkedin.com/jobs/view/123456789/") == "123456789"
    assert extract_job_id("https://www.linkedin.com/jobs/search/?currentJobId=987654321") == "987654321"


def test_focuses_job_inside_linkedin_search_context():
    search_url = "https://www.linkedin.com/jobs/search/?keywords=Python"
    assert focused_job_url(search_url, "https://www.linkedin.com/jobs/view/123/", "123") == search_url + "&currentJobId=123"


def test_navigation_retries_transient_failures():
    class Page:
        attempts = 0
        waits = []

        def goto(self, url, **kwargs):
            self.attempts += 1
            if self.attempts < 3:
                raise RuntimeError("temporary LinkedIn response failure")

        def wait_for_timeout(self, milliseconds):
            self.waits.append(milliseconds)

    page = Page()
    LinkedInBot._goto_with_retry(page, "https://www.linkedin.com/jobs/search/")
    assert page.attempts == 3
    assert page.waits == [2500, 5000]


def test_year_answers_are_numeric_and_do_not_invent_unlisted_skills(tmp_path: Path):
    config = Config(
        root=tmp_path,
        searches=[Search("Full Stack Developer", "India")],
        preferences=Preferences(include_keywords=["React", "Node.js", "AWS", "Docker"]),
        applicant=Applicant(tmp_path / "resume.pdf", years_of_experience="1.5+"),
        answers={},
        browser=Browser(profile_dir=tmp_path / "browser"),
    )
    bot = LinkedInBot(config, ApplicationTracker(tmp_path / "history.sqlite3"))
    assert bot._answer_for("how many years of experience do you have with react") == "1.5"
    assert bot._answer_for("how many years using apache airflow or kafka") is None


def test_total_career_experience_selects_use_profile_years_and_months(tmp_path: Path):
    config = Config(
        root=tmp_path,
        searches=[Search("Full Stack Developer", "India")],
        preferences=Preferences(),
        applicant=Applicant(tmp_path / "resume.pdf", years_of_experience="1.5+"),
        answers={},
        browser=Browser(profile_dir=tmp_path / "browser"),
    )
    bot = LinkedInBot(config, ApplicationTracker(tmp_path / "history.sqlite3"))
    numeric_options = ["0", "1", "2", "3", "4", "5", "6"]

    assert bot._experience_select_answer(
        "Please select your total years of professional experience", numeric_options
    ) == "1"
    assert bot._experience_select_answer(
        "Please select your total additional months of experience", numeric_options
    ) == "6"
    assert bot._experience_select_answer(
        "How many years of experience do you have with Kafka?", numeric_options
    ) is None


def test_easy_apply_multistep_form_reaches_confirmed_submission(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", str(Path(__file__).parents[1] / ".playwright-browsers"))
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("Playwright is unavailable")
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"test resume")
    config = Config(
        root=tmp_path,
        searches=[Search("Full Stack Developer", "India")],
        preferences=Preferences(minimum_match_score=50),
        applicant=Applicant(
            resume,
            name="Yash Nihalani",
            email="yash@example.com",
            phone="9876543210",
            city="Alwar, Rajasthan, India",
            years_of_experience="2",
            accepts_contract_roles="Yes",
        ),
        answers={"authorized to work": "Yes", "country": "India"},
        browser=Browser(profile_dir=tmp_path / "browser"),
    )
    bot = LinkedInBot(config, ApplicationTracker(tmp_path / "history.sqlite3"), submit=True, interactive=False, confirm_each=False)
    html = """
    <div role="dialog" aria-label="Easy Apply">
      <section id="one">
        <label for="phone">Phone number</label><input id="phone" required>
        <label for="location">Location (city)</label>
        <input id="location" required aria-autocomplete="list" oninput="locations.hidden=false">
        <div id="locations" role="listbox" hidden>
          <button type="button" role="option" onclick="document.getElementById('location').value='Alwar, Rajasthan, India'; locations.hidden=true">Alwar, Rajasthan, India</button>
        </div>
        <label for="country">Country</label><select id="country" required><option>Select an option</option><option>India</option><option>United States</option></select>
        <input type="file" aria-label="Resume">
        <button aria-label="Continue to next step" onclick="one.hidden=true; two.hidden=false">Next</button>
      </section>
      <section id="two" hidden>
        <label for="career-years">Please select your total years of professional experience:</label>
        <select id="career-years" required>
          <option>Select an option</option><option>0</option><option>1</option><option>2</option>
        </select>
        <label for="career-months">Please select your total additional months of experience:</label>
        <select id="career-months" required>
          <option>Select an option</option><option>0</option><option>6</option><option>11</option>
        </select>
        <fieldset><legend>Are you legally authorized to work?</legend>
          <label><input type="radio" name="auth" value="Yes" required>Yes</label>
          <label><input type="radio" name="auth" value="No" required>No</label>
        </fieldset>
        <button aria-label="Review your application" onclick="two.hidden=true; three.hidden=false">Review</button>
      </section>
      <section id="three" hidden>
        <button aria-label="Submit application" onclick="document.querySelector('[role=dialog]').hidden=true; sent.hidden=false">Submit application</button>
      </section>
    </div>
    <div id="sent" hidden>Application sent</div>
    """
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(headless=True)
        except Exception as exc:
            pytest.skip("Chromium is unavailable: {}".format(exc))
        page = browser.new_page()
        page.set_content('''
          <button role="radio" id="searchFilter_applyWithLinkedin" aria-label="Easy Apply filter.">Easy Apply</button>
          <button class="jobs-apply-button" aria-label="Easy Apply to Full Stack Engineer">Easy Apply</button>
        ''')
        easy_apply = bot._find_easy_apply(page)
        assert easy_apply is not None
        assert easy_apply.get_attribute("aria-label") == "Easy Apply to Full Stack Engineer"
        page.set_content(html)
        outcome, note = bot._complete_application(page)
        assert outcome == "submitted"
        assert "confirmed" in note.casefold()
        assert page.locator("#country").input_value() == "India"
        assert page.locator("#location").input_value() == "Alwar, Rajasthan, India"
        assert page.locator("#career-years").input_value() == "2"
        assert page.locator("#career-months").input_value() == "0"
        browser.close()
