# LinkedInApply

Playwright + Gemini automation that searches LinkedIn jobs and completes Easy Apply forms.

## Setup

```powershell
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe -m playwright install chromium
```

Put a real key in `.env` (copy from `.env.example`):

```
GEMINI_API_KEY=...
```

## Run order

```powershell
# 1. One-time: log in and cache the session to linkedin_state.json
.\venv\Scripts\python.exe linkedin_login.py

# 2. One-time (optional): parse the resume into resume_profile.json
.\venv\Scripts\python.exe resume_profile.py --force

# 3. Search + Easy Apply
.\venv\Scripts\python.exe linkedin_search.py
.\venv\Scripts\python.exe linkedin_search.py "Data Scientist" 50 --max 3
```

Step 2 runs automatically as part of step 3 if `resume_profile.json` is missing.

## Files

| File | Purpose |
| --- | --- |
| `main.py` | Desktop entry: runs Flask + pywebview window |
| `app.py` | Flask backend for the dashboard (config editors, task runner, update/restart endpoints) |
| `templates/`, `static/` | Dashboard UI (index.html, app.js, style.css) |
| `install.ps1` | Windows installer (venv check+recreate, deps, Chromium, shortcut); launches the setup wizard at the end |
| `setup.bat` | Double-click wrapper for install.ps1 |
| `setup_wizard.py` / `setup_app.py` | First-run wizard (pywebview + Flask): verify Gemini key -> upload resume -> build `resume_profile.json` -> edit config -> install |
| `templates/setup.html` | Wizard UI |
| `updater.py` | Self-update: git pull + reinstall deps if requirements.txt changed |
| `config.json` | Role, applicant cap, resume path, max applications, model |
| `linkedin_login.py` | Headed login, saves `linkedin_state.json` |
| `resume_profile.py` | Resume -> `resume_profile.json` via Gemini (cached) |
| `qa_store.py` | Question/answer cache in `qa_cache.json` |
| `easy_apply.py` | Reads modal fields, answers via Gemini, submits |
| `linkedin_search.py` | Orchestrator: search -> iterate cards -> apply |
| `gemini_client.py` | Gemini API wrapper |
| `dump_page.py` | Debug tool: dumps HTML + probes selectors when scraping breaks |

## IMPORTANT: LinkedIn now serves SDUI `/jobs/search-results/` only

`/jobs/search/` redirects to `/jobs/search-results/` (server-driven UI) for all
accounts, so the scripts navigate there directly. The DOM is different from the
old classic page:

- Cards are `div[role="button"]` divs (no job id, hashed classes). They are
  found via `button[aria-label^="Dismiss "][aria-label$=" job"]` inside —
  25 per page.
- The details panel title is `a[href*="/jobs/view/"]`, company is
  `a[href*="/company/"]`, and the applicant count is a bare "N applicants"
  text node.
- The Easy Apply button is a real `<button aria-label="Easy Apply to this job">`;
  match `^Easy Apply` to avoid the "Filter by Easy Apply" chip.
- The apply modal is a native `<dialog>` element (no `role="dialog"`).
- SDUI radio groups: `fieldset[role=radiogroup]` with an EMPTY `label[for]`;
  the question is the radio's `aria-label`, the option text is a sibling `<p>`.
- Checkboxes are visually-hidden native inputs — collect them without a
  visibility check.
- Success shows "Your application was sent to <Company>" text, not an artdeco
  success banner.

The scroll container's classes are hashed, so `SCROLL_LIST_JS` finds the
scrollable ancestor of the first card at runtime. Classic `<li>` selectors are
kept as fallbacks for accounts still on the old page.

Cards are still lazily rendered; `hydrate_cards()` scrolls the list container
to force rendering, and each card is scrolled into view again before clicking.

When selectors break, run `dump_page.py` — it writes `debug_page.html` and prints
counts for every candidate selector plus the repeated list shapes on the page.

## Update & install notes

- The dashboard's **Update app** button calls `/api/update` → `updater.py`
  (git pull, dep reinstall, Chromium refresh) via the shared `Runner`, so its
  output streams to the Logs tab. `/api/restart` relaunches `run.bat` and exits.
- Updates only work when installed via `git clone`; user data files are already
  in `.gitignore` so pulls never conflict.
- `install.ps1` now verifies the venv actually runs (`venv\Scripts\python.exe
  --version`) instead of just checking the folder exists — a venv copied from
  another machine is deleted and recreated.

## Behaviour notes

- `linkedin_search.py` **auto-submits** applications. Set `max_applications` low while testing.
- `keywords_mode` defaults to `"role"`: only the role is sent as keywords, because
  LinkedIn treats the full template ("hiring under 100 applicants posted in the
  past 24 hours") as literal search terms and buries good results. Recency and
  Easy Apply are enforced by the `f_TPR=r86400` / `f_AL=true` URL filters, and the
  applicant cap is enforced by reading the count off the details panel and
  skipping jobs above `applicants`. Set to `"template"` to send the full string.
- Answers are cached in `qa_cache.json` by normalised question text, so repeat
  questions never hit the API twice. A cached answer is discarded if it is no
  longer one of the offered options.
- LinkedIn's job detail panel uses hashed class names. The Easy Apply button is
  located by ARIA role/name, not by class. Form fields are discovered by tagging
  every control in the modal with `data-aa-idx` via `COLLECT_FIELDS_JS`.
- The "Follow <Company>" checkbox is always unchecked.
- Numeric fields (detected by `type=number` or a "how many / years of" label) get
  the answer reduced to a bare number. `tel` fields keep their formatting.
- Screenshots are written on failure: `error_apply_N.png`,
  `easy_apply_stuck_stepN.png`, `easy_apply_step_limit.png`.

## Verification

No test framework is set up. To sanity-check changes:

```powershell
.\venv\Scripts\python.exe -m py_compile linkedin_search.py easy_apply.py qa_store.py resume_profile.py gemini_client.py linkedin_login.py
```

Field detection and filling can be exercised against a mock modal with
`page.set_content(...)` plus `collect_fields` / `fill_field` — no LinkedIn or
Gemini calls needed.
