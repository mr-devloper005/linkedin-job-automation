from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    browser_path = root / ".playwright-browsers"
    if browser_path.is_dir():
        os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(browser_path))
    job_ids = sys.argv[1:]
    if not job_ids:
        raise SystemExit("Pass one or more LinkedIn job IDs")
    with sync_playwright() as playwright:
        context = playwright.chromium.launch_persistent_context(
            str(root / "browser-profile"), headless=False, viewport={"width": 1440, "height": 960}
        )
        page = context.pages[0] if context.pages else context.new_page()
        for job_id in job_ids:
            page.goto(
                "https://www.linkedin.com/jobs/search/?currentJobId={}".format(job_id),
                wait_until="domcontentloaded",
            )
            page.wait_for_timeout(3500)
            applied = page.get_by_text(re.compile(r"^(Applied|Application submitted)(?:\s.*)?$", re.I))
            signals = []
            for index in range(min(applied.count(), 5)):
                item = applied.nth(index)
                if item.is_visible():
                    signals.append(item.inner_text().strip())
            easy_apply = page.locator("button[aria-label*='Easy Apply' i], .jobs-apply-button")
            visible_easy_apply = any(easy_apply.nth(index).is_visible() for index in range(easy_apply.count()))
            print("{}|{}|{}".format(job_id, "applied" if signals else "not_confirmed", "; ".join(signals) or ("Easy Apply still visible" if visible_easy_apply else "No applied signal")))
        context.close()


if __name__ == "__main__":
    main()
