from __future__ import annotations

import re
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Optional
from urllib.parse import urlencode

from .ai_answerer import AIFieldAnswerer
from .config import Config, Search
from .matcher import score_job
from .tracker import ApplicationTracker


@dataclass(frozen=True)
class Job:
    job_id: str
    title: str
    company: str
    location: str
    description: str
    url: str


def build_search_url(search: Search, easy_apply_only: bool = True) -> str:
    params = {"keywords": search.keywords, "location": search.location, "sortBy": "DD"}
    if easy_apply_only:
        params["f_AL"] = "true"
    date_filters = {"past_24_hours": "r86400", "past_week": "r604800", "past_month": "r2592000"}
    workplace_filters = {"onsite": "1", "remote": "2", "hybrid": "3"}
    experience_filters = {"internship": "1", "entry": "2", "associate": "3", "mid_senior": "4", "director": "5", "executive": "6"}
    if search.date_posted in date_filters:
        params["f_TPR"] = date_filters[search.date_posted]
    if search.workplace_type in workplace_filters:
        params["f_WT"] = workplace_filters[search.workplace_type]
    if search.experience_level in experience_filters:
        params["f_E"] = experience_filters[search.experience_level]
    return "https://www.linkedin.com/jobs/search/?" + urlencode(params)


def extract_job_id(url: str) -> str:
    match = re.search(r"/(?:view/)?(\d+)", url)
    if not match:
        match = re.search(r"currentJobId=(\d+)", url)
    return match.group(1) if match else url


def focused_job_url(search_url: str, job_url: str, job_id: str) -> str:
    return "{}&currentJobId={}".format(search_url, job_id) if search_url else job_url


class LinkedInBot:
    def __init__(
        self,
        config: Config,
        tracker: ApplicationTracker,
        submit: bool = False,
        run_id: Optional[int] = None,
        interactive: bool = True,
        confirm_each: bool = True,
        progress: Optional[Callable[[str, str], None]] = None,
    ):
        self.config = config
        self.tracker = tracker
        self.submit = submit
        self.run_id = run_id
        self.interactive = interactive
        self.confirm_each = confirm_each
        self.progress = progress
        self.applied = 0
        self.attempted = 0
        self.stop_requested = False
        self.ai_answerer = AIFieldAnswerer(config)

    def _log(self, message: str, status: str = "running") -> None:
        print(message, flush=True)
        if self.progress:
            self.progress(status, message)

    def run(self) -> None:
        local_browsers = self.config.root / ".playwright-browsers"
        if local_browsers.is_dir():
            os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(local_browsers))
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise RuntimeError("Playwright is missing. Run: pip install -r requirements.txt") from exc

        self._validate_resume()
        self._warn_about_placeholders()
        self.config.browser.profile_dir.mkdir(parents=True, exist_ok=True)
        self._log("Starting LinkedIn bot...")
        with sync_playwright() as playwright:
            context = playwright.chromium.launch_persistent_context(
                str(self.config.browser.profile_dir),
                headless=self.config.browser.headless,
                slow_mo=self.config.browser.slow_mo_ms,
                viewport={"width": 1440, "height": 960},
            )
            page = context.pages[0] if context.pages else context.new_page()
            self._log("Browser opened. Checking LinkedIn login...")
            page.goto("https://www.linkedin.com/feed/", wait_until="domcontentloaded")
            if self._needs_login(page):
                self._log("Sign in to LinkedIn in the opened browser.", "login_required")
                if self.interactive:
                    input("Press Enter here after the LinkedIn feed is visible: ")
                else:
                    deadline = time.time() + 300
                    while time.time() < deadline and self._needs_login(page):
                        page.wait_for_timeout(1500)
                page.goto("https://www.linkedin.com/feed/", wait_until="domcontentloaded")
                if self._needs_login(page):
                    raise RuntimeError("LinkedIn is still signed out. Complete login in the opened browser and run the bot again.")

            self._log("LinkedIn login confirmed.")

            for search in self.config.searches:
                if self._limit_reached() or self.stop_requested:
                    break
                try:
                    self._process_search(page, search)
                except Exception as exc:
                    message = str(exc)
                    if self._browser_was_closed(message):
                        raise RuntimeError(
                            "LinkedIn browser was closed during the run. Keep the automation browser open until the run finishes."
                        ) from exc
                    self._log(
                        "Search {!r} skipped after a LinkedIn navigation error: {}".format(
                            search.keywords, message[:220]
                        )
                    )
            self._log("Run finished. Applications submitted: {}".format(self.applied))
            context.close()

    @staticmethod
    def _browser_was_closed(message: str) -> bool:
        normalized = message.casefold()
        return "target page, context or browser has been closed" in normalized or "browser has been closed" in normalized

    @staticmethod
    def _needs_login(page) -> bool:
        return "/login" in page.url or page.get_by_role("button", name=re.compile("sign in", re.I)).count() > 0

    def _validate_resume(self) -> None:
        if not self.config.applicant.resume_path.is_file():
            raise FileNotFoundError(
                "Resume not found at {}. Put your PDF there or update applicant.resume_path.".format(
                    self.config.applicant.resume_path
                )
            )

    def _warn_about_placeholders(self) -> None:
        values = (
            self.config.applicant.phone,
            self.config.applicant.city,
            self.config.applicant.current_company,
        )
        if any("your " in value.casefold() or "xxx" in value.casefold() for value in values):
            self._log("WARNING: config.yml still contains placeholder applicant details. Update them before submitting.")

    def _limit_reached(self) -> bool:
        return self.attempted >= self.config.preferences.max_applications_per_run

    def _process_search(self, page, search: Search) -> None:
        self._log("Searching: {!r} in {!r}...".format(search.keywords, search.location))
        search_url = build_search_url(search, self.config.preferences.easy_apply_only)
        self._goto_with_retry(page, search_url)
        page.wait_for_timeout(2000)
        cards = page.locator("a[href*='/jobs/view/']")
        jobs = []
        seen_urls = set()
        for index in range(min(cards.count(), 40)):
            card_link = cards.nth(index)
            href = card_link.get_attribute("href")
            if href:
                full_url = href if href.startswith("http") else "https://www.linkedin.com" + href
                canonical_url = full_url.split("?")[0]
                if canonical_url not in seen_urls:
                    seen_urls.add(canonical_url)
                    title_hint = card_link.inner_text().strip()
                    try:
                        card_text = card_link.locator("xpath=ancestor::li[1]").inner_text().strip()
                    except Exception:
                        card_text = title_hint
                    jobs.append((canonical_url, title_hint, card_text))

        self._log("Found {} unique job links.".format(len(jobs)))

        for url, title_hint, card_text in jobs:
            if self._limit_reached() or self.stop_requested:
                return
            self._process_job(page, url, title_hint, card_text, search.keywords, search_url)

    def _process_job(self, page, url: str, title_hint: str = "", card_text: str = "", search_keywords: str = "", search_url: str = "") -> None:
        job_id = extract_job_id(url)
        if self.tracker.recorded_in_run(self.run_id, job_id):
            self._log("Skipping duplicate job {} in this run.".format(job_id))
            return
        previous_status = self.tracker.status(job_id)
        if previous_status in ("submitted", "ready_for_review"):
            self._log("Skipping job {} with status {}.".format(job_id, previous_status))
            return
        self._log("Checking job {}...".format(job_id))
        try:
            self._open_job(page, search_url, url, job_id)
        except Exception as exc:
            self.tracker.record(job_id, title_hint, "", url, 0, "navigation_failed", str(exc)[:500], "", card_text, "", search_keywords, self.run_id)
            self._log("Job page could not be opened after retries.")
            return
        detail_signal = page.locator(
            "h1, [data-view-name='job-details-title'], #job-details, .jobs-description__content, .jobs-apply-button"
        )
        try:
            detail_signal.first.wait_for(state="visible", timeout=8000)
        except Exception:
            page.wait_for_timeout(1200)
        job = self._read_job(page, job_id, url, title_hint, card_text)
        match = score_job(
            job.title,
            job.company,
            job.location,
            job.description,
            self.config.preferences,
            target_role=search_keywords,
        )
        self._log("{} at {} — match score {}".format(job.title or "Unknown title", job.company or "Unknown company", match.score))
        matched = ", ".join(reason.replace("skills: ", "") for reason in match.reasons if reason.startswith("skills:"))
        if not match.accepted:
            self.tracker.record(job_id, job.title, job.company, url, match.score, "skipped", "; ".join(match.reasons), job.location, job.description, matched, search_keywords, self.run_id)
            self._log("Skipped: {}".format("; ".join(match.reasons)))
            return

        easy_apply = self._find_easy_apply(page)
        if easy_apply is None and "easy apply" in card_text.casefold():
            self._log("Easy Apply was advertised in search results; waiting for the job detail controls...")
            page.wait_for_timeout(3000)
            easy_apply = self._find_easy_apply(page)
        if easy_apply is None:
            note = "Easy Apply button was not present on the loaded job page"
            if "easy apply" in card_text.casefold():
                note = "Search card advertised Easy Apply, but the job-page button did not load"
            self.tracker.record(job_id, job.title, job.company, url, match.score, "no_easy_apply", note, job.location, job.description, matched, search_keywords, self.run_id)
            self._log("Easy Apply is not available.")
            return
        try:
            easy_apply.click()
        except Exception as exc:
            self.tracker.record(job_id, job.title, job.company, url, match.score, "apply_open_failed", str(exc)[:300], job.location, job.description, matched, search_keywords, self.run_id)
            self._log("Easy Apply button could not be opened.")
            return
        self.attempted += 1
        self._log(
            "Easy Apply attempt {}/{}.".format(
                self.attempted, self.config.preferences.max_applications_per_run
            )
        )
        outcome, note = self._complete_application(page)
        if outcome == "submission_unconfirmed":
            self._log("Submit was clicked; reloading once to verify LinkedIn's Applied state...")
            if self._verify_applied_after_reload(page):
                outcome = "submitted"
                note = "LinkedIn showed Applied after a verification reload"
        self.tracker.record(job_id, job.title, job.company, url, match.score, outcome, note, job.location, job.description, matched, search_keywords, self.run_id)
        self._log("Result: {} — {}".format(outcome, note))
        if outcome == "submitted":
            self.applied += 1
        elif outcome != "ready_for_review":
            self._dismiss_application_modal(page)

    def _open_job(self, page, search_url: str, job_url: str, job_id: str) -> None:
        if search_url:
            if "currentJobId={}".format(job_id) in page.url:
                try:
                    page.locator(
                        "[data-view-name='job-details-title'], #job-details, .jobs-description__content, .jobs-apply-button"
                    ).first.wait_for(state="visible", timeout=5000)
                    return
                except Exception:
                    pass
            link = self._visible_locator(page.locator("a[href*='/jobs/view/{}/']".format(job_id)))
            if link is not None:
                try:
                    link.click(force=True, timeout=5000)
                    page.wait_for_url(re.compile(r"[?&]currentJobId={}(?:&|$)".format(re.escape(job_id))), timeout=5000)
                    page.locator(
                        "[data-view-name='job-details-title'], #job-details, .jobs-description__content, .jobs-apply-button"
                    ).first.wait_for(state="visible", timeout=8000)
                    return
                except Exception:
                    pass
        self._goto_with_retry(page, focused_job_url(search_url, job_url, job_id))
        if search_url and "currentJobId={}".format(job_id) not in page.url:
            raise RuntimeError("LinkedIn did not focus the requested job {}".format(job_id))

    @staticmethod
    def _goto_with_retry(page, url: str, attempts: int = 3) -> None:
        last_error = None
        for attempt in range(attempts):
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=30000)
                return
            except Exception as exc:
                last_error = exc
                if attempt + 1 < attempts:
                    try:
                        page.wait_for_timeout(2500 * (attempt + 1))
                    except Exception:
                        raise last_error
        raise last_error

    def _dismiss_application_modal(self, page) -> None:
        modal = self._visible_locator(page.locator("[role='dialog'], .jobs-easy-apply-modal"))
        if modal is None:
            return
        close = self._visible_locator(
            modal.locator("button[aria-label*='Dismiss' i], button[aria-label*='Close' i]")
        )
        try:
            if close is not None:
                close.click()
            else:
                page.keyboard.press("Escape")
            page.wait_for_timeout(300)
            discard = self._visible_locator(page.locator("button").filter(has_text=re.compile(r"^(Discard|Exit)$", re.I)))
            if discard is not None:
                discard.click()
        except Exception:
            pass

    @staticmethod
    def _visible_locator(locator):
        for index in range(locator.count()):
            candidate = locator.nth(index)
            try:
                if candidate.is_visible():
                    return candidate
            except Exception:
                continue
        return None

    def _find_easy_apply(self, page):
        candidate = self._visible_locator(
            page.locator(
                "button.jobs-apply-button, .jobs-apply-button button, button[aria-label^='Easy Apply to' i]"
            )
        )
        if candidate is None:
            buttons = page.locator("button").filter(has_text=re.compile(r"Easy\s*Apply", re.I))
            for index in range(buttons.count()):
                item = buttons.nth(index)
                role = (item.get_attribute("role") or "").casefold()
                element_id = (item.get_attribute("id") or "").casefold()
                aria = (item.get_attribute("aria-label") or "").casefold()
                if role == "radio" or element_id.startswith("searchfilter_") or "filter" in aria:
                    continue
                if item.is_visible():
                    candidate = item
                    break
        return candidate

    def _read_job(self, page, job_id: str, url: str, title_hint: str = "", card_text: str = "") -> Job:
        def first_text(selectors: Iterable[str]) -> str:
            for selector in selectors:
                item = page.locator(selector)
                if item.count():
                    return item.first.inner_text().strip()
            return ""

        def meta_content(property_name: str) -> str:
            item = page.locator("meta[property='{}']".format(property_name))
            return (item.first.get_attribute("content") or "").strip() if item.count() else ""

        title = first_text(
            (
                "h1",
                "[data-view-name='job-details-title']",
                ".job-details-jobs-unified-top-card__job-title",
                ".jobs-unified-top-card__job-title",
                ".top-card-layout__title",
            )
        ) or title_hint or meta_content("og:title")
        company = first_text(
            (
                ".job-details-jobs-unified-top-card__company-name",
                ".jobs-unified-top-card__company-name",
                ".topcard__org-name-link",
                ".top-card-layout__card a[data-tracking-control-name*='company']",
            )
        )
        location = first_text(
            (
                ".job-details-jobs-unified-top-card__primary-description-container",
                ".job-details-jobs-unified-top-card__tertiary-description-container",
                ".jobs-unified-top-card__bullet",
                ".topcard__flavor--bullet",
            )
        )
        description = first_text(
            (
                "#job-details",
                ".jobs-description__content",
                ".jobs-description-content__text",
                ".show-more-less-html__markup",
            )
        )

        card_lines = [line.strip() for line in card_text.splitlines() if line.strip()]
        detail_lines = [line for line in card_lines if line.casefold() != title.casefold()]
        if not company and detail_lines:
            company = detail_lines[0]
        if not location and len(detail_lines) > 1:
            location = detail_lines[1]

        return Job(
            job_id=job_id,
            title=title,
            company=company,
            location=location,
            description=" ".join(part for part in (description, card_text) if part),
            url=url,
        )

    def _complete_application(self, page):
        modal = page.locator("[role='dialog'], .jobs-easy-apply-modal")
        try:
            modal.first.wait_for(state="visible", timeout=7000)
        except Exception:
            return "apply_open_failed", "Easy Apply modal did not open"
        modal = modal.first
        for step in range(15):
            self._log("Easy Apply step {}: filling visible fields...".format(step + 1))
            self._fill_visible_fields(modal)
            submit_button = self._find_submit_button(modal)
            if submit_button is not None:
                if not self.submit:
                    self._log("Application form is ready for review in the browser.")
                    if self.interactive:
                        choice = input("Type NEXT to leave it unsubmitted and continue, or STOP to end this run: ").strip().upper()
                        if choice == "STOP":
                            self.stop_requested = True
                    else:
                        self.stop_requested = True
                    return "ready_for_review", "Form reviewed; final submission intentionally not clicked"
                if self.confirm_each:
                    print("Application is ready. Review the browser, then type SUBMIT to send it:")
                    if input().strip() != "SUBMIT":
                        return "ready_for_review", "Submission cancelled by user"
                self._log("Easy Apply: clicking final Submit application button...")
                submit_button.click()
                success = page.locator(
                    "text=/Application sent|Application submitted|application was sent|application has been submitted|your application was sent/i"
                )
                try:
                    success.first.wait_for(state="visible", timeout=10000)
                    return "submitted", "LinkedIn confirmed that the application was sent"
                except Exception:
                    try:
                        modal.wait_for(state="hidden", timeout=3000)
                        return "submitted", "Application submitted and Easy Apply dialog closed"
                    except Exception:
                        if self._job_shows_applied(page):
                            return "submitted", "LinkedIn job page changed to Applied after submission"
                        validation = self._validation_messages(modal)
                        if validation:
                            return "needs_manual_answer", "Submit blocked by validation: " + "; ".join(validation[:6])
                        return "submission_unconfirmed", "Submit was clicked but LinkedIn confirmation was not detected"

            next_button = self._find_next_button(modal)
            if next_button is None or not next_button.is_enabled():
                missing = self._required_unanswered(modal)
                note = "Required fields need answers"
                if missing:
                    note += ": " + ", ".join(missing[:8])
                return "needs_manual_answer", note
            self._log("Easy Apply: clicking Next/Review...")
            next_button.click()
            page.wait_for_timeout(700)
            validation = self._validation_messages(modal)
            if validation:
                missing = self._required_unanswered(modal)
                note = "Validation required: " + "; ".join(validation[:6])
                if missing:
                    note += " | Unanswered: " + ", ".join(missing[:8])
                return "needs_manual_answer", note
        return "needs_manual_answer", "Application exceeded the supported number of steps"

    def _find_submit_button(self, modal):
        button = self._visible_locator(modal.locator("button[aria-label*='Submit' i]"))
        if button is None:
            button = self._visible_locator(
                modal.locator("button").filter(has_text=re.compile(r"^\s*Submit(?: application)?\s*$", re.I))
            )
        return button

    def _job_shows_applied(self, page) -> bool:
        applied = self._visible_locator(page.locator("button[aria-label*='Applied' i]"))
        if applied is None:
            applied = self._visible_locator(
                page.locator("button, span").filter(has_text=re.compile(r"^\s*Applied\s*$", re.I))
            )
        return applied is not None

    def _verify_applied_after_reload(self, page) -> bool:
        try:
            page.reload(wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(1500)
            return self._job_shows_applied(page)
        except Exception as exc:
            self._log("Applied-state verification could not complete: {}".format(str(exc)[:180]))
            return False

    def _find_next_button(self, modal):
        button = self._visible_locator(
            modal.locator(
                "button[aria-label*='Continue to next step' i], button[aria-label*='Review your application' i], "
                "button[data-easy-apply-next-button]"
            )
        )
        if button is None:
            button = self._visible_locator(
                modal.locator("button").filter(has_text=re.compile(r"\b(Next|Continue|Review)\b", re.I))
            )
        return button

    def _fill_visible_fields(self, modal) -> None:
        self._upload_resume(modal)
        self._fill_choice_fields(modal)
        fields = modal.locator(
            "input:not([type=hidden]):not([type=file]):not([type=radio]):not([type=checkbox]), textarea, select"
        )
        for index in range(fields.count()):
            field = fields.nth(index)
            if not field.is_visible():
                continue
            tag = field.evaluate("element => element.tagName.toLowerCase()")
            try:
                current_value = field.input_value().strip()
            except Exception:
                current_value = ""
            placeholder_selection = tag == "select" and (
                not current_value or current_value.casefold().startswith(("select", "choose"))
            )
            if current_value and not placeholder_selection:
                continue
            label = self._field_label(field)
            options = self._select_options(field) if tag == "select" else []
            field_type = "select" if tag == "select" else (field.get_attribute("type") or tag)
            answer = self._answer_for(label, field_type, options)
            if tag == "select":
                # LinkedIn sometimes asks for total career experience using labels such as
                # "total years of professional experience" and "additional months". Those
                # labels do not contain the older exact phrase "years of experience", so do
                # not depend on AI (or a saved screening answer) for these candidate facts.
                answer = self._experience_select_answer(label, options) or answer
            if not answer:
                continue
            if tag == "select":
                answer = self._match_select_option(label, answer, options)
                if not answer:
                    answer = self.ai_answerer.answer(label, "select", options)
                if not answer:
                    continue
                try:
                    field.select_option(label=answer)
                except Exception:
                    try:
                        field.select_option(value=answer)
                    except Exception:
                        continue
            else:
                answer = self._normalize_text_answer(label, field_type, answer)
                field.fill(answer)
                self._accept_autocomplete_value(field, label)

    def _accept_autocomplete_value(self, field, label: str) -> None:
        """Commit LinkedIn typeahead values (notably Location/City) after filling them."""
        autocomplete = (field.get_attribute("aria-autocomplete") or "").casefold()
        if autocomplete not in ("list", "both") and not any(term in label for term in ("city", "location")):
            return
        try:
            field.page.wait_for_timeout(450)
            options = field.page.locator(
                "[role='listbox'] [role='option'], [role='option'], "
                ".basic-typeahead__selectable, .search-basic-typeahead__selectable"
            )
            option = self._visible_locator(options)
            if option is not None:
                option.click()
                return
            # Some LinkedIn typeaheads expose suggestions without role=option.
            field.press("ArrowDown")
            field.press("Enter")
        except Exception:
            return

    def _experience_parts(self) -> tuple[int, int]:
        match = re.search(r"\d+(?:\.\d+)?", self.config.applicant.years_of_experience or "")
        if not match:
            return 0, 0
        total = float(match.group(0))
        whole_years = int(total)
        months = min(11, round((total - whole_years) * 12))
        return whole_years, months

    def _experience_select_answer(self, label: str, options: Iterable[str]) -> Optional[str]:
        """Return the exact option for LinkedIn's total career years/months fields."""
        normalized = re.sub(r"\s+", " ", label).strip().casefold()
        is_total_experience = "experience" in normalized and any(
            marker in normalized
            for marker in ("total years", "total additional months", "worked in your career", "professional experience")
        )
        if not is_total_experience:
            return None

        years, months = self._experience_parts()
        unit = "months" if "month" in normalized else "years"
        value = months if unit == "months" else years
        choices = [str(item).strip() for item in options if str(item).strip()]
        patterns = (
            re.compile(r"^{}\s*{}?$".format(value, re.escape(unit[:-1])), re.I),
            re.compile(r"^{}\s*{}$".format(value, re.escape(unit)), re.I),
        )
        for item in choices:
            if item == str(value) or any(pattern.fullmatch(item) for pattern in patterns):
                return item
        # LinkedIn may cap the list with values such as "10+" or "10+ years".
        capped = []
        for item in choices:
            match = re.fullmatch(r"(\d+)\+\s*(?:years?|months?)?", item, re.I)
            if match and value >= int(match.group(1)):
                capped.append((int(match.group(1)), item))
        return max(capped, default=(0, None))[1]

    def _match_select_option(self, label: str, answer: str, options: Iterable[str]) -> Optional[str]:
        choices = [str(item).strip() for item in options if str(item).strip()]
        exact = {item.casefold(): item for item in choices}
        if answer.casefold() in exact:
            return exact[answer.casefold()]

        years, months = self._experience_parts()
        has_year_choices = any(re.fullmatch(r"\d+\+?\s*years?", item, re.I) for item in choices)
        has_month_choices = any(re.fullmatch(r"\d+\s*months?", item, re.I) for item in choices)
        if "month" in label or has_month_choices:
            target = re.compile(r"^{}\s*months?$".format(months), re.I)
            for item in choices:
                if target.fullmatch(item):
                    return item
        if "year" in label or "experience" in label or has_year_choices:
            target = re.compile(r"^{}\s*years?$".format(years), re.I)
            for item in choices:
                if target.fullmatch(item):
                    return item

        numeric = re.fullmatch(r"\d+(?:\.\d+)?", answer)
        if numeric:
            whole = str(int(float(answer)))
            if whole in exact:
                return exact[whole]
        return None

    def _normalize_text_answer(self, label: str, field_type: str, answer: str) -> str:
        if field_type.casefold() == "number" and ("year" in label or "experience" in label):
            numeric = re.fullmatch(r"\d+(?:\.\d+)?", answer.strip())
            if numeric:
                years, months = self._experience_parts()
                return str(months if "month" in label else years)
        return answer

    @staticmethod
    def _select_options(field) -> list[str]:
        options = []
        locator = field.locator("option")
        for index in range(locator.count()):
            text = re.sub(r"\s+", " ", locator.nth(index).inner_text()).strip()
            if text and not text.casefold().startswith(("select", "choose")):
                options.append(text)
        return options

    def _fill_choice_fields(self, modal) -> None:
        groups = modal.locator("fieldset, .fb-dash-form-element:has(input[type=radio])")
        for index in range(groups.count()):
            group = groups.nth(index)
            if not group.is_visible():
                continue
            question = ""
            legend = group.locator("legend")
            if legend.count():
                question = legend.first.inner_text().strip().casefold()
            if not question:
                try:
                    question = group.evaluate(
                        """element => {
                            const options = [...element.querySelectorAll('input[type=radio]')].map(input => {
                                const label = input.id ? element.querySelector(`label[for="${input.id}"]`) : input.closest('label');
                                return (label?.innerText || input.value || '').trim().toLowerCase();
                            });
                            const lines = (element.innerText || '').split('\n').map(x => x.trim()).filter(Boolean);
                            return (lines.find(line => !options.includes(line.toLowerCase())) || '').toLowerCase();
                        }"""
                    )
                except Exception:
                    question = ""
            radios = group.locator("input[type=radio]")
            if any(radios.nth(i).is_checked() for i in range(radios.count())):
                continue
            options = []
            labels = group.locator("label")
            for option_index in range(labels.count()):
                text = re.sub(r"\s+", " ", labels.nth(option_index).inner_text()).strip()
                if text:
                    options.append(text)
            answer = self._answer_for(question, "radio", options)
            if not answer:
                continue
            option = group.get_by_label(re.compile(r"^{}$".format(re.escape(answer)), re.I))
            if option.count() and not option.first.is_checked():
                option.first.check()

    def _field_label(self, field) -> str:
        field_id = field.get_attribute("id")
        if field_id:
            label = field.page.locator("label[for='{}']".format(field_id))
            if label.count():
                return label.first.inner_text().strip().casefold()
        aria = field.get_attribute("aria-label") or field.get_attribute("name") or field.get_attribute("placeholder") or ""
        if aria:
            return aria.casefold()
        try:
            return field.evaluate(
                """element => {
                    const container = element.closest('.jobs-easy-apply-form-section__grouping, .fb-dash-form-element, label');
                    return (container?.innerText || '').trim().slice(0, 300).toLowerCase();
                }"""
            )
        except Exception:
            return ""

    def _answer_for(self, label: str, field_type: str = "text", options: Iterable[str] = ()) -> Optional[str]:
        years = re.search(r"\d+(?:\.\d+)?", self.config.applicant.years_of_experience or "")
        numeric_years = years.group(0) if years else ""
        if "year" in label and any(
            re.search(r"\b{}\b".format(re.escape(term)), label)
            for term in ("airflow", "kafka", "rust", "golang", "spring boot", "salesforce", "shopify")
        ):
            supported = " ".join(self.config.preferences.include_keywords).casefold()
            mentioned = [term for term in ("airflow", "kafka", "rust", "golang", "spring boot", "salesforce", "shopify") if term in label]
            if any(term not in supported for term in mentioned):
                return None
        known = {
            "full name": self.config.applicant.name,
            "first name": self.config.applicant.name.split()[0] if self.config.applicant.name else "",
            "last name": self.config.applicant.name.split()[-1] if self.config.applicant.name else "",
            "email": self.config.applicant.email,
            "headline": self.config.applicant.headline,
            "phone": self.config.applicant.phone,
            "mobile": self.config.applicant.phone,
            "city": self.config.applicant.city,
            "years of experience": numeric_years,
            "how many years": numeric_years,
            "current company": self.config.applicant.current_company,
            "notice period": self.config.applicant.notice_period,
            "salary": self.config.applicant.salary_expectation,
            "current ctc": self.config.applicant.current_ctc,
            "expected ctc": self.config.applicant.expected_ctc or self.config.applicant.salary_expectation,
            "contractual role": self.config.applicant.accepts_contract_roles,
            "contract role": self.config.applicant.accepts_contract_roles,
            "contractor (b2b)": self.config.applicant.accepts_b2b_contract,
            "b2b": self.config.applicant.accepts_b2b_contract,
            "u.s. time zone": self.config.applicant.accepts_us_timezone_overlap,
            "us time zone": self.config.applicant.accepts_us_timezone_overlap,
            "time zone overlap": self.config.applicant.accepts_us_timezone_overlap,
            "background check": self.config.applicant.accepts_background_check,
            "remote settings": self.config.applicant.accepts_remote_work,
            "remote work": self.config.applicant.accepts_remote_work,
        }
        for key, value in self.config.answers.items():
            if key in label:
                return value
        for key, value in known.items():
            if key in label and value:
                return value
        return self.ai_answerer.answer(label, field_type, options)

    @staticmethod
    def _validation_messages(modal) -> list:
        messages = []
        locator = modal.locator(
            "[role='alert'], .artdeco-inline-feedback__message, .fb-dash-form-element__error-field"
        )
        for index in range(locator.count()):
            item = locator.nth(index)
            try:
                if item.is_visible():
                    text = re.sub(r"\s+", " ", item.inner_text()).strip()
                    if text and text not in messages:
                        messages.append(text)
            except Exception:
                continue
        return messages

    def _required_unanswered(self, modal) -> list:
        missing = []
        required = modal.locator("input[required], textarea[required], select[required], [aria-required='true']")
        for index in range(required.count()):
            field = required.nth(index)
            if not field.is_visible():
                continue
            field_type = (field.get_attribute("type") or "").casefold()
            try:
                empty = not field.is_checked() if field_type in ("radio", "checkbox") else not field.input_value().strip()
            except Exception:
                empty = True
            if empty:
                missing.append(self._field_label(field) or "unlabelled required field")
        selects = modal.locator("select")
        for index in range(selects.count()):
            field = selects.nth(index)
            try:
                if field.is_visible():
                    value = field.input_value().strip().casefold()
                    selected_text = field.evaluate(
                        "element => (element.selectedOptions[0]?.textContent || '').trim().toLowerCase()"
                    )
                    if not value or value.startswith(("select", "choose")) or selected_text.startswith(("select", "choose")):
                        missing.append(self._field_label(field) or "unanswered selection")
            except Exception:
                continue
        return list(dict.fromkeys(missing))

    def _upload_resume(self, modal) -> None:
        resume_radios = modal.locator("input[type=radio]")
        for index in range(resume_radios.count()):
            radio = resume_radios.nth(index)
            try:
                # LinkedIn can replace the resume step while we are iterating its
                # controls. A detached radio is not an application-level failure;
                # the selected/uploaded resume remains available on the next step.
                if not radio.is_visible():
                    continue
                label = self._field_label(radio)
                if "resume" in label and not radio.is_checked():
                    radio.check()
                    return
            except Exception:
                continue
        uploads = modal.locator("input[type=file]")
        for index in range(uploads.count()):
            upload = uploads.nth(index)
            try:
                if not upload.input_value():
                    upload.set_input_files(str(self.config.applicant.resume_path))
            except Exception:
                continue
