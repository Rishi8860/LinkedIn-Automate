"""Search LinkedIn jobs and run Easy Apply on the results using Gemini for the form answers."""

import argparse
import json
import os
import re
import sys
import time
import urllib.parse

from playwright.sync_api import sync_playwright

from easy_apply import apply_to_current_job, dismiss_modal
from gemini_client import Gemini, GeminiError
from qa_store import QAStore
from resume_profile import get_or_build_profile

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/128.0.0.0 Safari/537.36"
)

STEALTH_SCRIPT = """
Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
Object.defineProperty(navigator, 'plugins', { get: () => [1, 2, 3, 4, 5] });
window.chrome = { runtime: {} };
"""

# `/jobs/search/` used to render the classic list; LinkedIn now redirects to
# `/jobs/search-results/` (SDUI), where cards are role="button" divs with no
# stable ids. They're identifiable by the "Dismiss <title> job" button inside.
# The classic <li data-occludable-job-id> selectors stay for accounts still on
# the old page.
JOB_LIST_ITEM_SELECTORS = [
    "li[data-occludable-job-id]",
    "li.scaffold-layout__list-item",
    "div.job-card-container",
    "div[data-job-id]",
    'div[role="button"]:has(button[aria-label^="Dismiss "][aria-label$=" job"])',
]

JOB_LIST_CONTAINER_SELECTORS = [
    "div.scaffold-layout__list > ul",
    "ul.scaffold-layout__list-container",
    ".jobs-search-results-list",
]

APPLICANT_COUNT_SELECTORS = [
    ".job-details-jobs-unified-top-card__primary-description-container",
    ".jobs-unified-top-card__applicant-count",
    ".job-details-jobs-unified-top-card__tertiary-description-container",
]

JOB_TITLE_SELECTORS = [
    ".job-details-jobs-unified-top-card__job-title",
    ".jobs-unified-top-card__job-title",
    "h1.t-24",
    "h1",
    'a[href*="/jobs/view/"]',
]

JOB_COMPANY_SELECTORS = [
    ".job-details-jobs-unified-top-card__company-name",
    ".jobs-unified-top-card__company-name",
    'a[href*="/company/"]',
]


def load_config(path="config.json"):
    if not os.path.exists(path):
        print(f"{path} not found. Create it first.")
        sys.exit(1)
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def first_visible(scope, selectors, limit=10):
    for sel in selectors:
        locs = scope.locator(sel)
        try:
            count = locs.count()
        except Exception:
            continue
        for i in range(min(count, limit)):
            loc = locs.nth(i)
            try:
                if loc.is_visible():
                    return loc
            except Exception:
                continue
    return None


def text_of(page, selectors):
    loc = first_visible(page, selectors, limit=3)
    if not loc:
        return ""
    try:
        return (loc.inner_text() or "").strip()
    except Exception:
        return ""


def find_easy_apply_button(page):
    """The details panel uses hashed class names, so match the button by role/name."""
    candidates = [
        page.get_by_role("button", name=re.compile(r"^Easy Apply", re.I)),
        page.locator("button.jobs-apply-button"),
        page.locator('button[aria-label^="Easy Apply"]'),
        page.locator('button:has-text("Easy Apply")'),
    ]
    for locs in candidates:
        try:
            count = locs.count()
        except Exception:
            continue
        for i in range(min(count, 5)):
            loc = locs.nth(i)
            try:
                if loc.is_visible() and loc.is_enabled():
                    return loc
            except Exception:
                continue
    return None


def click_easy_apply(page, timeout=20000):
    start = time.time()
    while (time.time() - start) * 1000 < timeout:
        loc = find_easy_apply_button(page)
        if loc:
            loc.scroll_into_view_if_needed()
            try:
                loc.click()
            except Exception:
                loc.evaluate("el => el.click()")
            return True
        page.wait_for_timeout(500)
    return False


def search_url(keywords, config):
    """Build a /jobs/search-results/ URL.

    LinkedIn redirects /jobs/search/ here now anyway; the SDUI card layout is
    handled via the role="button" selectors in JOB_LIST_ITEM_SELECTORS.
    """
    params = {"keywords": keywords, "f_AL": "true"}
    if config.get("past_24_hours", True):
        params["f_TPR"] = "r86400"
    if config.get("location"):
        params["location"] = config["location"]
    return "https://www.linkedin.com/jobs/search-results/?" + urllib.parse.urlencode(params)


def open_jobs_search(page, keywords, config):
    url = search_url(keywords, config)
    print(f"Opening: {url}")
    page.goto(url)
    try:
        page.wait_for_load_state("networkidle", timeout=20000)
    except Exception:
        pass
    page.wait_for_timeout(config.get("page_load_wait_ms", 3000))
    print(f"Jobs URL: {page.url}")


# Finds the scrollable ancestor of the first job card, so the results list can
# be paged through even though its container classes are hashed.
SCROLL_LIST_JS = r"""
(dir) => {
  const marker = document.querySelector(
    'div[role="button"] button[aria-label^="Dismiss "], li[data-occludable-job-id]'
  );
  let n = marker;
  while (n && n !== document.documentElement && !(n.scrollHeight > n.clientHeight + 100)) {
    n = n.parentElement;
  }
  if (!n || n === document.documentElement) return false;
  n.scrollTo(0, dir === "top" ? 0 : n.scrollHeight);
  return true;
}
"""


def scroll_list(page, direction):
    """Scroll the results list; returns True if a scrollable container moved."""
    container = first_visible(page, JOB_LIST_CONTAINER_SELECTORS, limit=2)
    if container:
        try:
            container.evaluate(
                "el => el.scrollTo(0, %s)" % ("0" if direction == "top" else "el.scrollHeight")
            )
            return True
        except Exception:
            pass
    try:
        return bool(page.evaluate(SCROLL_LIST_JS, direction))
    except Exception:
        return False


def hydrate_cards(page, passes=4):
    """Scroll the results list so occluded cards render, then report the count."""
    last = 0
    for _ in range(passes):
        cards = job_cards(page)
        count = cards.count() if cards else 0
        if count and count == last:
            break
        last = count
        if not scroll_list(page, "bottom"):
            page.mouse.wheel(0, 1500)
        page.wait_for_timeout(1200)

    scroll_list(page, "top")
    page.wait_for_timeout(800)
    cards = job_cards(page)
    return cards.count() if cards else 0


def job_cards(page):
    for sel in JOB_LIST_ITEM_SELECTORS:
        locs = page.locator(sel)
        try:
            if locs.count() > 0:
                return locs
        except Exception:
            continue
    return None


def applicant_count(page):
    """Parse the '36 applicants' figure from the details panel, if shown."""
    for sel in APPLICANT_COUNT_SELECTORS:
        loc = page.locator(sel)
        try:
            for i in range(min(loc.count(), 3)):
                text = (loc.nth(i).inner_text() or "")
                match = re.search(r"([\d,]+)\s+applicant", text, re.I)
                if match:
                    return int(match.group(1).replace(",", ""))
        except Exception:
            continue
    # SDUI exposes it as a bare "N applicants" text node in the details header.
    loc = page.get_by_text(re.compile(r"^\s*[\d,]+\s+applicants?\s*$"))
    try:
        for i in range(min(loc.count(), 5)):
            text = (loc.nth(i).inner_text() or "")
            match = re.search(r"([\d,]+)\s+applicant", text, re.I)
            if match:
                return int(match.group(1).replace(",", ""))
    except Exception:
        pass
    return None


def job_context(page):
    return {
        "title": text_of(page, JOB_TITLE_SELECTORS),
        "company": text_of(page, JOB_COMPANY_SELECTORS),
        "url": page.url,
    }


def already_applied(page):
    for sel in [
        '.jobs-s-apply span:has-text("Applied")',
        '.artdeco-inline-feedback:has-text("Applied")',
        'span:has-text("Application submitted")',
        'text="Application submitted"',
    ]:
        loc = page.locator(sel).first
        try:
            if loc.count() and loc.is_visible():
                return True
        except Exception:
            continue
    return False


def run(config):
    # LinkedIn's keyword matcher treats the whole template as literal terms, which
    # buries good results. The "recent" and "Easy Apply" parts are already handled
    # by the f_TPR/f_AL URL filters, and the applicant cap is enforced below from
    # the details panel, so search on the role alone by default.
    if config.get("keywords_mode", "role") == "template":
        keywords = config["query_template"].format(
            role=config["role"], applicants=config["applicants"]
        )
    else:
        keywords = config["role"]

    max_applicants = int(config.get("applicants") or 0) or None
    max_applications = int(config.get("max_applications", 5))
    resume_path = config.get("resume_path")
    if not resume_path:
        print("Set 'resume_path' in config.json to your resume PDF.")
        sys.exit(1)

    gemini = Gemini(config)
    profile = get_or_build_profile(resume_path, gemini=gemini)
    store = QAStore()
    print(f"Loaded {len(store)} cached question/answer pair(s).")

    if not os.path.exists("linkedin_state.json"):
        print("linkedin_state.json not found. Run linkedin_login.py first.")
        sys.exit(1)

    with sync_playwright() as p:
        launch_kwargs = {
            "headless": bool(config.get("headless", False)),
            "args": [
                "--disable-blink-features=AutomationControlled",
                "--disable-features=IsolateOrigins,site-per-process",
                "--disable-infobars",
                "--no-first-run",
                "--no-default-browser-check",
            ],
        }
        try:
            browser = p.chromium.launch(channel="chrome", **launch_kwargs)
        except Exception:
            browser = p.chromium.launch(**launch_kwargs)

        context = browser.new_context(
            storage_state="linkedin_state.json",
            user_agent=USER_AGENT,
            viewport={"width": 1440, "height": 900},
        )
        context.add_init_script(STEALTH_SCRIPT)
        page = context.new_page()

        open_jobs_search(page, keywords, config)

        total = hydrate_cards(page)
        print(f"{total} job card(s) on this page.")
        if not total:
            page.screenshot(path="error_no_cards.png", full_page=True)
            print("No cards found. Saved error_no_cards.png; run dump_page.py to inspect the DOM.")

        applied = 0
        skipped = 0

        for i in range(total):
            if applied >= max_applications:
                break

            cards = job_cards(page)
            if not cards or i >= cards.count():
                break

            card = cards.nth(i)
            try:
                card.scroll_into_view_if_needed()
                page.wait_for_timeout(500)
                card.click()
            except Exception as e:
                print(f"[{i + 1}] could not open card: {e}")
                continue

            page.wait_for_timeout(2500)
            ctx = job_context(page)
            count = applicant_count(page)
            label = f"{count} applicants" if count is not None else "applicant count unknown"
            print(f"\n[{i + 1}/{total}] {ctx['title']} @ {ctx['company']} ({label})")

            if max_applicants and count is not None and count > max_applicants:
                print(f"  Over the {max_applicants}-applicant cap; skipping.")
                skipped += 1
                continue

            if already_applied(page):
                print("  Already applied; skipping.")
                skipped += 1
                continue

            if not click_easy_apply(page, timeout=8000):
                print("  No Easy Apply button; skipping.")
                skipped += 1
                continue

            try:
                sent = apply_to_current_job(page, gemini, profile, ctx, store=store)
            except GeminiError:
                raise
            except Exception as e:
                print(f"  [error] {e}")
                page.screenshot(path=f"error_apply_{i + 1}.png")
                sent = False

            if sent:
                applied += 1
                print(f"  Applied ({applied}/{max_applications}).")
            else:
                skipped += 1
                print("  Not submitted; moving on.")
                dismiss_modal(page)

            page.wait_for_timeout(2000)

        print(f"\nDone. Applied to {applied} job(s), skipped {skipped}.")
        context.close()
        browser.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", nargs="?", help="Override config.json role")
    parser.add_argument("applicants", nargs="?", help="Override config.json applicants")
    parser.add_argument("--max", type=int, help="Override max_applications")
    args = parser.parse_args()

    config = load_config()
    if args.role:
        config["role"] = args.role
    if args.applicants:
        config["applicants"] = args.applicants
    if args.max:
        config["max_applications"] = args.max

    run(config)


if __name__ == "__main__":
    main()
