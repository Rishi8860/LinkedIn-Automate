# LinkedIn Apply

A desktop Windows application that automates LinkedIn job searches and Easy Apply using Playwright and an LLM (Gemini or a self-hosted Ollama model).

## What it does

- Searches LinkedIn jobs by role, location, and Easy Apply filter.
- Auto-fills LinkedIn Easy Apply forms based on your resume and a question/answer cache.
- Uses Gemini or a local Ollama model to answer free-text and numeric form questions.
- Runs in a desktop window (Flask + pywebview).

## Requirements

- Windows 10/11 with Python 3.10 or newer.
- A LinkedIn account.
- Either a Google Gemini API key, or Docker Desktop with Ollama for a local LLM.
- A PDF or TXT resume.

## Install

### Option A — download a release (no Python needed)

Grab `LinkedInApply-portable.zip` from the latest
[GitHub Release](../../releases/latest), extract it, and run
`LinkedInApply-Setup.exe`. The setup wizard walks you through:

1. **Gemini API key** — pasted and verified against the API.
2. **Resume upload** — PDF/TXT is parsed into `resume_profile.json` and shown for review.
3. **Search config** — role, location, caps; editable later in the app.
4. **Install** — writes `.env`, creates a desktop shortcut, and downloads the
   Playwright browser if missing.

Then click **Launch LinkedIn Apply**.

Every push to `main` builds a fresh release automatically.

### Option B — clone (enables in-app updates)

1. Clone this repo (cloning is required for the in-app **Update app** button to work):

```powershell
git clone <repo-url>
cd LinkedinApply
```

2. Double-click `setup.bat`, or open PowerShell in the project folder and run:

```powershell
.\install.ps1
```

3. The installer launches the **setup wizard** automatically (API key → resume →
   config → install). Afterwards, run `run.bat` or the **LinkedIn Apply**
   desktop shortcut.

This will:

- Create a Python virtual environment (`venv`).
- Install all dependencies.
- Download the Playwright Chromium browser.
- Copy the example files to real config files:
  - `.env.example` → `.env`
  - `config.example.json` → `config.json`
  - `resume_profile.example.json` → `resume_profile.json`
- Add a **LinkedIn Apply** shortcut to your desktop.

## First-time setup

1. **Env tab**  
   If using Gemini, set your key:  
   `GEMINI_API_KEY=your_key`  
   If you use a local LLM, skip this and set `llm_provider` to `local` in the next step.

2. **Config tab**  
   - `role` – job title to search (e.g. `Django Backend Developer`).
   - `location` – job location (e.g. `India`).
   - `applicants` – maximum number of applicants for a job posting.
   - `max_applications` – how many applications to submit in one run.
   - `resume_path` – full path to your PDF resume.
   - `llm_provider` – `gemini` or `local`.
   - `gemini_model` – Gemini model name (e.g. `gemini-2.5-flash`).
   - `local_model` – Ollama model name (e.g. `llama3.2:1b`).

3. **Resume Profile tab**  
   Paste a JSON profile built from your resume, or let the app build it from your PDF.  
   To build it manually with Gemini, ask:

   > Extract a JSON profile with these fields: full_name, first_name, last_name, email, phone, phone_country_code, city, state, country, linkedin_url, github_url, portfolio_url, headline, summary, total_years_experience, current_title, current_company, highest_degree, field_of_study, university, graduation_year, skills, skill_years, certifications, languages, work_authorization, requires_visa_sponsorship, willing_to_relocate, notice_period_days, current_ctc, expected_ctc.

   Paste the JSON into the Resume Profile tab and click **Save Resume Profile**.  
   You can also run `resume_profile.py --force` from the project folder to generate it from your resume.

4. **Dashboard tab**  
   - Click **Start Login**.
   - Sign in to LinkedIn in the browser with your username and password.
   - Return to the app and click **Login Successful**.
   - Click **Start Search** to begin applying.

## UI tabs

- **Dashboard** – start LinkedIn login and the search/apply pipeline.
- **Config** – edit `config.json` (role, location, resume, LLM provider, etc.).
- **Env** – edit `.env` (Gemini API key).
- **Resume Profile** – edit the structured resume JSON.
- **QA Cache** – view and edit saved question/answer pairs.
- **Logs** – see real-time output and Ollama container logs.
- **Guide** – quick step-by-step instructions inside the app.

## Updating

If the app was installed via `git clone`, click **Update app** in the sidebar.
The app shows how many updates are available, pulls the latest code, reinstalls
dependencies when `requirements.txt` changes, and refreshes the Playwright
browser. When it finishes, click **Restart now** to use the new version.

Your personal files (`.env`, `config.json`, `resume_profile.json`,
`qa_cache.json`, `linkedin_state.json`) are git-ignored, so updates never touch
them. If the folder was installed from a zip or the portable exe instead of a clone,
the button reports that updates are unavailable — just download the latest
release again.

## Using a local LLM

1. Install [Docker Desktop](https://www.docker.com/products/docker-desktop/).  
2. Start Ollama:

   ```powershell
   docker compose up -d
   ```

3. Pull a model:

   ```powershell
   docker exec ollama ollama pull llama3.2:1b
   ```

4. In `config.json` set:

   ```json
   {
     "llm_provider": "local",
     "local_model": "llama3.2:1b"
   }
   ```

## Troubleshooting

- **Tabs don’t click / blank dashboard**: close the app and restart `run.bat`.
- **Search stops with an error**: open the **Logs** tab. Common issues are a missing API key, an invalid `resume_path`, an unreachable LLM, or a model that is not pulled.
- **"Local model is not available"**: pull it first with `docker exec ollama ollama pull <model>`.
- **Playwright browser not found**: run `.\venv\Scripts\python.exe -m playwright install chromium`.

## For developers

- Real user data files are ignored by `.gitignore`. Only `*.example.json`, `.env.example`, templates, and source code are committed.
- If these files were already tracked by git, remove them before pushing:

  ```powershell
  git rm --cached config.json resume_profile.json .env linkedin_state.json qa_cache.json
  ```

## Manual install (without the installer)

```powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe -m playwright install chromium
copy .env.example .env
copy config.example.json config.json
copy resume_profile.example.json resume_profile.json
python main.py
```
