# ApplyPilot — local job automation workspace

ApplyPilot combines a React dashboard, a Python/FastAPI API, a Playwright LinkedIn worker, local SQLite history, and complete Excel reporting in one folder.

## Start everything with one command

```bash
npm run dev
```

Open `http://127.0.0.1:5173`.

The command starts both services:

- React dashboard: `http://127.0.0.1:5173`
- Local API: `http://127.0.0.1:8765`

## First-time setup

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
PLAYWRIGHT_BROWSERS_PATH=.playwright-browsers python -m playwright install chromium
npm install
```

Then upload your resume and complete your candidate profile in the UI.

## OpenAI field intelligence

Copy the environment template, add your API key, and restart the app:

```bash
cp .env.example .env
```

Edit `.env` and set `OPENAI_API_KEY`. The configured model is `gpt-5.4-nano`.
The mapper uses structured responses only for unknown fields grounded in the saved
candidate profile. Explicit screening answers always take priority. It will not
guess work authorization, sponsorship, compensation, demographic/EEO, consent,
relocation, clearance, or other sensitive answers.

## Dashboard capabilities

- Any job field: add arbitrary role names, skills, exclusions, locations, screening answers, and experience details.
- Multiple searches per run.
- Posted-time filters: 24 hours, week, month, or any time.
- Workplace filters: remote, hybrid, on-site, or any.
- Experience-level filters.
- Adjustable match threshold and per-run application limit.
- Review mode by default; automatic final submission is an explicit run-level choice.
- Persistent run counts and complete application history in SQLite.
- Search, status and score filters in the UI.
- Resume upload extracts candidate details, skills and suitable search roles locally.
- Resume-aware scoring combines role title, detected skills and preferred location.
- Excel export with `Summary`, `Resume Profile`, `Applications`, `Run Activity`, and `Runs` worksheets.

## Safety and privacy

Resume, browser profile, settings and history stay in this local folder. The worker does not bypass CAPTCHA or LinkedIn security. LinkedIn may restrict automated activity, so start with conservative run limits.

When AI mapping is enabled, the field question and minimum candidate facts needed
to answer it are sent to the OpenAI API; the API key remains in `.env`.

The default `npm run dev` starts the API without auto-reload so a source-file change
cannot kill an in-progress browser run. Use `npm run dev:api:reload` for backend
development only when no automation is running.

## Tests

```bash
npm test
npm run build
```
