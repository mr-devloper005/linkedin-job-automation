from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

from linkedin_job_automation.config import load_config
from linkedin_job_automation.linkedin import LinkedInBot
from linkedin_job_automation.tracker import ApplicationTracker


def visible_texts(locator, limit: int = 30) -> list:
    results = []
    for index in range(min(locator.count(), limit)):
        item = locator.nth(index)
        if not item.is_visible():
            continue
        text = re.sub(r"\s+", " ", item.inner_text()).strip()
        if text and text not in results:
            results.append(text[:500])
    return results


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    if (root / ".playwright-browsers").is_dir():
        os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(root / ".playwright-browsers"))
    config = load_config(root / "config.yml")
    bot = LinkedInBot(config, ApplicationTracker(root / "data" / "applications.sqlite3"), submit=False, interactive=False)
    with sync_playwright() as playwright:
        context = playwright.chromium.launch_persistent_context(str(config.browser.profile_dir), headless=False, viewport={"width": 1440, "height": 960})
        page = context.pages[0] if context.pages else context.new_page()
        for job_id in sys.argv[1:]:
            page.goto(
                "https://www.linkedin.com/jobs/search/?keywords=Full+Stack+Developer&location=India&f_AL=true&currentJobId={}".format(job_id),
                wait_until="domcontentloaded",
            )
            page.wait_for_timeout(3500)
            easy_apply = bot._find_easy_apply(page)
            if easy_apply is None:
                print("{}|Easy Apply unavailable".format(job_id))
                continue
            if "easy apply" not in ((easy_apply.inner_text() or "") + " " + (easy_apply.get_attribute("aria-label") or "")).casefold():
                print("{}|Easy Apply control not confirmed".format(job_id))
                continue
            control = easy_apply.evaluate("element => element.outerHTML.slice(0, 800)")
            easy_apply.click()
            modal = page.locator("[role='dialog'], .jobs-easy-apply-modal").first
            try:
                modal.wait_for(state="visible", timeout=7000)
            except Exception:
                print("{}|modal_not_opened|{}|{}".format(job_id, page.url, control))
                continue
            for step in range(10):
                bot._fill_visible_fields(modal)
                sections = visible_texts(modal.locator("fieldset, .fb-dash-form-element, .jobs-easy-apply-form-section__grouping, label"))
                print("{}|step {}|{}".format(job_id, step + 1, " || ".join(sections)))
                controls = modal.locator("input, textarea, select")
                for control_index in range(min(controls.count(), 30)):
                    control = controls.nth(control_index)
                    if not control.is_visible():
                        continue
                    details = control.evaluate(
                        """element => ({tag: element.tagName, id: element.id, name: element.name,
                        type: element.type, value: element.value, aria: element.getAttribute('aria-label'),
                        options: element.tagName === 'SELECT' ? [...element.options].map(o => ({text:o.text, value:o.value, selected:o.selected})).slice(0,8) : []})"""
                    )
                    print("{}|control|{}".format(job_id, details))
                submit = bot._visible_locator(modal.locator("button").filter(has_text=re.compile(r"Submit application", re.I)))
                if submit is not None:
                    print("{}|ready_for_submit".format(job_id))
                    break
                next_button = bot._find_next_button(modal)
                if next_button is None or not next_button.is_enabled():
                    errors = visible_texts(modal.locator("[role='alert'], .artdeco-inline-feedback__message, .fb-dash-form-element__error-field"))
                    buttons = modal.locator("button")
                    for button_index in range(min(buttons.count(), 20)):
                        button = buttons.nth(button_index)
                        if button.is_visible():
                            print("{}|button|text={!r}|aria={!r}|enabled={}".format(
                                job_id, button.inner_text().strip(), button.get_attribute("aria-label"), button.is_enabled()
                            ))
                    print("{}|blocked|{}".format(job_id, " || ".join(errors) or "No explicit validation message"))
                    break
                next_button.click()
                page.wait_for_timeout(700)
            page.keyboard.press("Escape")
        context.close()


if __name__ == "__main__":
    main()
