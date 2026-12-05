# HCSO Grant Intake & Readiness Assistant

An AI-assisted web application that helps staff at the Hillsborough County Sheriff's Office (HCSO) turn a
funding need into a complete grant request. A requester describes the need in plain language in a chat; the
program captures the facts into a structured request, asks short follow-up questions about what is missing,
shows a live readiness score, and on submission writes a Grant Writer Readiness Package (.docx) that grant
writers download from an admin dashboard.

Both AI models run locally through Ollama, so no request data leaves the host computer.

Senior project for CIS 4910 (Fall 2026), Bellini College of AI, Cybersecurity and Computing, University of
South Florida. Team 6: Fateh Ahmad, Joshua Lam and Clayton Scharf. Sponsor: Andrea Hartman, Hillsborough County
Sheriff's Office.

This README is the single guide to the project: what it does, how it works, how to set it up and run it, and
how to look after it on a server.

## Contents

- [What the program does](#what-the-program-does)
- [How it works](#how-it-works)
- [Repository layout](#repository-layout)
- [Setup (one time)](#setup-one-time)
- [Running the program](#running-the-program)
- [Checking an installation](#checking-an-installation)
- [Running on a permanent server](#running-on-a-permanent-server)
- [The event log](#the-event-log)
- [Backup and restore](#backup-and-restore)
- [Tests](#tests)
- [Updating dependencies](#updating-dependencies)
- [Limitations](#limitations)
- [AI usage](#ai-usage)

## What the program does

- **Plain-language intake.** The requester types what they need in a chat. Each message is turned into values
  in the request's fields: 17 intake fields (requester, project, need, timeline and so on) plus lists of goals,
  budget items and partners.
- **Follow-up questions.** After each message the program decides what is still missing or too thin and asks
  at most 3 short, plain questions about it, most important first.
- **Readiness score.** A weighted score from 0 to 100% with a range label, shown live beside the chat. A
  missing required field caps the label.
- **Readiness package.** On submission the program writes a Word document with 13 sections for the grant
  writer and an appendix holding everything the requester gave, and saves it with the request.
- **Admin dashboard.** Grant writers sign in with an admin role to see submitted requests and download their
  packages.
- **Safety checks.** Every model output is checked in program code before it is used; instructions written
  into messages are not followed or stored; failed AI steps are retried and explained with fixed messages.
- **Accessibility.** Keyboard and screen-reader use and light and dark modes, checked against WCAG 2.2 AA.

## How it works

### The parts and how they connect

```
Browser ──► NGINX (port 80) ──┬─► built React website (frontend/dist)
                              └─► /api ──► FastAPI backend (uvicorn, 127.0.0.1:8000)
                                              ├─► PostgreSQL: submitted requests and packages
                                              └─► Ollama (127.0.0.1:11434): NuExtract 3 and Phi-4
```

Only NGINX is reachable from outside. The backend, PostgreSQL and Ollama listen on the host computer only, and
nothing is sent to an outside AI service. Requests being filled in are held in the backend's memory and written
to PostgreSQL only when they are submitted. For demonstrations, a Cloudflare tunnel forwards a public HTTPS
address to NGINX (see [Running the program](#running-the-program)).

| Part | Technology | How it is used |
|---|---|---|
| Front end | React 19, built with Vite | One page with the chat, the readiness score and the stored information, plus the sign-in and dashboard. Vite compiles it into plain files in `frontend/dist`; React is its only runtime library. |
| Web server | NGINX | Serves the built website and forwards every `/api/` request to the backend, with long time limits because the models can be slow. |
| Back end | Python 3.12, FastAPI, uvicorn | FastAPI defines the API endpoints and checks request bodies (with pydantic); uvicorn is the server process that runs it. |
| AI models | NuExtract 3 and Microsoft Phi-4, run by Ollama | Called from Python with the `ollama` library (see below). |
| Database | PostgreSQL 18, through `psycopg2` | Stores submitted requests, their goals, budget items and partners, and the package files. |
| Package | `python-docx` | Builds the Word document from the generated section text and the submitted data. |
| Settings | `python-dotenv` and JSON files in `config/` | `.env` holds the database login; `config/` holds everything else. |

### What happens to one chat message

1. **The page sends the message** to `POST /api/chat-and-extract`. The backend accepts it at once and works on
   it in the background; the page asks `GET /api/chat/status` for the result every 2 seconds. This keeps a slow
   model from hitting a proxy time limit (Cloudflare's is about 100 to 120 seconds).
2. **Extraction (NuExtract).** The message is sent to NuExtract together with a JSON template of every field
   the request can hold. NuExtract fills in the template with what the message says and leaves the rest empty.
3. **Checking the extraction (program code).** The output is checked against the template: wrong types,
   values copied from the instructions' examples, text addressed to the program (prompt injection) and list
   items made from ordinary sentences are removed. What passes is merged into the request, without letting a
   later message wipe out an earlier answer it was not asked about.
4. **Judging (Phi-4).** Long answers that changed are judged against a short yes/no checklist for that field
   (from `config/readiness_config.json`). Phi-4 must quote words from the answer as evidence for each check
   it says is met; a check whose evidence is not in the answer counts as not met.
5. **Scoring (program code).** Each field is empty, incomplete or complete. The score is the sum of the
   weights of the complete fields, and the range label comes from the score and the required fields.
6. **Choosing what to ask (program code).** Up to 3 targets are picked: required fields first, then required
   lists, then the rest, then optional checks.
7. **Reply and questions (Phi-4).** Phi-4 writes a short reply confirming what was captured and one plain
   question per target. Program code checks them: each question must be about one of the chosen targets, must
   name the goal, budget item or partner it asks about, and must not ask for contact details. If Phi-4's
   answer fails the checks a set number of times, the program uses its own plain questions from `config/readiness_config.json` instead.
8. **The result** (reply, questions, score and stored information) is returned to the page.

### What happens on submission

1. The page calls `POST /api/submit`, which also runs in the background and is followed with
   `GET /api/submit/status`.
2. Phi-4 writes each package section from only the fields that section is built from
   (`config/package_config.json`). The "missing information" section is written by the program, followed by
   Phi-4's suggestions of what the grant writer should gather. Program code removes any number or claim in
   the generated text that is not in the submitted data.
3. `python-docx` puts the sections and an appendix of all submitted information into one .docx file.
4. The request, its list items and the package are saved to PostgreSQL in one transaction, so either all of
   it is saved or none of it is.
5. Grant writers sign in (`/api/auth/login`), see the list at `/api/dashboard`, and download a package from
   `/api/dashboard/{request_id}/package`. Sign-in tokens and the admin role are checked on every dashboard call.

### How the local AI models are used

- **Ollama** runs both models on the host computer and listens on `127.0.0.1:11434`. The backend never talks
  to an online AI service.
- **The `ollama` Python library** is how the backend calls the models: `chat(model=..., messages=...,
  options=...)`. Each kind of call gets its own time limit by creating an `ollama.Client(timeout=...)`.
- **NuExtract 3** (`numind/nuextract3:q4_k_m`) does only extraction. It is given its own message roles: a
  `template` message (the JSON template built from `config/intake_template.schema.json`), an `instructions`
  message, and the user's text. Temperature is 0.1 so it copies rather than invents, and its context size is
  set in `config/app_config.json` because Ollama silently drops the start of a prompt that does not fit.
- **Phi-4** (`phi4`) does everything that needs writing or judgment: judging answers (asked for JSON output,
  temperature 0), replies and questions, package sections and suggestions (temperature 0.1 to 0.2). The
  requester's text is always passed as quoted data, never as instructions.
- **Nothing a model returns is trusted.** Every output goes through `backend/output_checks.py` before use.
- **Failures and retries.** Ollama errors are sorted into kinds (`backend/ollama_status.py`). Errors that
  can pass, such as a timeout, are retried within a 300-second window with 5 seconds between attempts
  (`backend/retry.py`); hopeless ones, such as a missing model, are not. The user sees a fixed, plain message
  (`backend/messages.py`) and anything already captured is kept.

### Backend modules

| Module | What it does |
|---|---|
| `app.py` | The FastAPI application: the API endpoints, the chat pipeline and the submit sequence |
| `app_config.py` | Loads and checks `config/app_config.json` at startup |
| `auth.py` | The demo sign-in: accounts, tokens and roles. The only module that knows how users are identified |
| `event_log.py` | The daily event log |
| `extraction.py` | `GrantExtractor`: calls NuExtract, cleans and merges its output into the session's request |
| `grant_assistant.py` | `GrantAssistant`: the Phi-4 calls for judging answers, replies, questions and package text |
| `injection_checks.py` | Finds and removes text addressed to the program (prompt injection) |
| `messages.py` | The fixed messages shown when an AI step fails |
| `ollama_status.py` | Sorts Ollama errors into kinds, so the user gets the right message and hopeless calls are not retried |
| `output_checks.py` | Checks every model output in program code before it is used |
| `package_config.py` | Loads the package wording and turns field keys into labels |
| `packager.py` | Writes the Grant Writer Readiness Package (.docx) |
| `retry.py` | The retry rule for AI steps |
| `scoring.py` | Decides field statuses, calculates the score and range, and picks what to ask about |
| `sections.py` | What each package section is written from |
| `sessions.py` | The sessions held in server memory, and their expiry |
| `storage.py` | All PostgreSQL access: saving a submitted request in one transaction and reading the dashboard |
| `template.py` | Builds the NuExtract template, the empty request and the field lists from the intake schema |

### Configuration

Settings are in `config/`. A change takes effect after the backend is restarted, and a wrong value stops the
backend at startup with a message that lists every problem.

| File | What it holds |
|---|---|
| `intake_template.schema.json` | The request's fields. It is the one definition used by the extraction template, the page, the checks and the database. Its four parts map to four tables: `intake` → `intake_requests`, and `goals`, `budget` and `partners` → tables of the same name, each row linked to `intake_requests.id`. |
| `app_config.json` | Model names, NuExtract's context size, the longest prompt (750 characters), how long idle sessions and sign-in tokens last (default 7200 s), the AI retry rule, the event log folder and how long it is kept, the role names, and the demo accounts |
| `readiness_config.json` | Field weights (which must add up to the maximum score), required fields, score ranges and labels, the submit warning, and for each field the plain question to ask and the checklist it is judged against. |
| `package_config.json` | The package's section titles, what each section covers and which fields it is written from, and the headings and labels in the appendix |

The demo accounts and their passwords are in plain text in `app_config.json`, because the sign-in is a stand-in
and not real security. Change them before anyone else can reach the site.

## Repository layout

| Folder | Contents |
|---|---|
| `backend/` | The FastAPI application and its modules, `requirements.txt` and `.env.example` |
| `frontend/` | The React website |
| `config/` | The intake template, scoring and checklists, package wording and application settings |
| `database/` | `schema.sql` and the script that creates the program's limited database account |
| `deploy/` | The NGINX site file and the backup and restore tool |
| `tests/` | The Python unit tests |
| `docs/` | Test prompts, the extraction labeled set, the test data inventory and the event log reference |

## Setup (one time)

These steps set the program up from scratch on a Windows computer. Everything runs on Windows and every
command is typed in PowerShell, from the project folder unless a step says otherwise. WSL is not needed.

1. **Install the software:** Git, Python 3.12, Node.js 24, PostgreSQL 18 and Ollama, each from its own
   website, then the Cloudflare tunnel program:
   ```
   winget install --id Cloudflare.cloudflared
   ```
   Close and reopen PowerShell afterwards so it can find the new programs. PostgreSQL's installer does not add
   `psql` to the path; if `psql --version` is not found, run
   `$env:Path += ";C:\Program Files\PostgreSQL\18\bin"` in each PowerShell window that needs it (or add that
   folder to the Windows `Path` setting once).
2. **Install NGINX for Windows.** Download the zip of the current stable "nginx/Windows" version from
   https://nginx.org/en/download.html and extract it so that `nginx.exe` is at `C:\nginx\nginx.exe`.
3. **Get the code:**
   ```
   git clone https://github.com/NasiDuifu/AI-Grant-Intake-Assistant.git
   cd AI-Grant-Intake-Assistant
   ```
4. **Download the two models** (the names must match `models` in `config/app_config.json`):
   ```
   ollama pull phi4
   ollama pull numind/nuextract3:q4_k_m
   ```
5. **Install the backend packages:**
   ```
   python -m venv backend\.venv
   backend\.venv\Scripts\python -m pip install -r backend\requirements.txt
   ```
6. **Create the database, its tables and the program's limited account** (choose a long random password):
   ```
   psql -U postgres -c "CREATE DATABASE grant_db"
   psql -U postgres -d grant_db -f database\schema.sql
   psql -U postgres -d grant_db -v app_password="<the password>" -f database\create_app_account.sql
   Copy-Item backend\.env.example backend\.env
   ```
   Open `backend\.env` and set `DB_PASSWORD` to that password.
7. **Change the demo accounts** in `config\app_config.json` before anyone else can reach the site.
8. **Build the website:**
   ```
   cd frontend
   npm ci
   npm run build
   cd ..
   ```
   Leave `VITE_API_URL` unset (no `frontend\.env`), so the built site calls `/api` on its own address.
9. **Set up the NGINX site.** Copy the project's site file into NGINX's settings folder:
   ```
   Copy-Item deploy\nginx\grant_portal.conf C:\nginx\conf\
   ```
   Then make two edits by hand:
   - In `C:\nginx\conf\grant_portal.conf`, change the `root` line to the project's `frontend\dist` folder,
     written with forward slashes and in quotes, for example
     `root "C:/Users/<you>/Documents/AI-Grant-Intake-Assistant/frontend/dist";`. NGINX then serves the build
     directly, so a rebuild needs no copy step.
   - In `C:\nginx\conf\nginx.conf`, inside the `http { ... }` block, delete the whole example
     `server { listen 80; ... }` block and put `include grant_portal.conf;` in its place.

   Check the settings:
   ```
   cd C:\nginx
   .\nginx.exe -t
   ```
   It should say the syntax is ok and the test is successful.

## Running the program

Ollama and PostgreSQL run as Windows services, so they are already running after setup. Each time, start the
other three parts, each in its own PowerShell window:

1. **The backend** (from the project folder; keep this window open):
   ```
   cd backend
   .venv\Scripts\uvicorn app:app --host 127.0.0.1 --port 8000
   ```
   Run only one backend (no `--workers`): sessions and sign-ins are held in its memory. Adding `--reload`
   restarts it automatically while you edit backend code.
2. **NGINX** (it runs in the background, so this window can be closed afterwards):
   ```
   cd C:\nginx
   Start-Process .\nginx.exe
   ```
   The site now works on this computer at http://localhost. If Windows Firewall asks about NGINX, you can
   cancel: the tunnel below connects to it from this computer, so no other computer needs to reach it.
3. **The Cloudflare tunnel**, to let people on other computers open the site (keep this window open):
   ```
   cloudflared tunnel --url http://localhost:80
   ```
   It prints an address such as `https://<random words>.trycloudflare.com`; share that address. The tunnel
   needs no Cloudflare account, gives the site HTTPS, and forwards only to NGINX, so the backend, database and
   models stay private. The address changes every time the tunnel starts, and it stops when you press
   Ctrl+C. It is for demonstrations only, not for a real deployment (SRS A-14, C-10).

To stop the program, press Ctrl+C in the backend and tunnel windows, then stop NGINX:
```
cd C:\nginx
.\nginx.exe -s quit
```
After a change to the website code, run `npm run build` in `frontend` again; NGINX serves the new files at
once.

For a permanent server (HTTPS, running the backend as a service, daily backups), see
[Running on a permanent server](#running-on-a-permanent-server).

## Checking an installation

1. `curl.exe http://127.0.0.1:8000/api/config` gives the prompt limit and idle times.
2. Open the site through NGINX. Send a message: a reply and a score should appear (the first one is slow while
   the models load).
3. Submit a request, then sign in with a demo account and check that the dashboard lists it and its package
   downloads.
4. `logs/grant_portal.log` has lines for what you just did.
5. Run `python deploy/db_backup.py backup` and check that a file appears in `backups/`.

## Running on a permanent server

The steps above are how the team ran the program. A real server, its hardware and how users reach it are
HCSO's decision; this section only says what the program needs. The team did not set up or test the pieces
below.

- **HTTPS.** The NGINX site listens on port 80 (plain HTTP). For real use, add HCSO's certificate (or one from
  a certificate authority such as Let's Encrypt) to the `server` block in `deploy/nginx/grant_portal.conf` with
  `listen 443 ssl`, `ssl_certificate` and `ssl_certificate_key`, and redirect port 80 to it. The Cloudflare
  tunnel is not a replacement for this.
- **Run the backend as a service** so it starts after a reboot, still with one worker and without `--reload`.
  On Linux, a systemd unit whose `ExecStart` is
  `/opt/grant_portal/backend/.venv/bin/uvicorn app:app --host 127.0.0.1 --port 8000`, with
  `WorkingDirectory` set to the `backend` folder and `After=postgresql.service ollama.service`. On Windows,
  NSSM:
  ```
  nssm install GrantPortal "C:\path\backend\.venv\Scripts\uvicorn.exe" "app:app --host 127.0.0.1 --port 8000"
  nssm set GrantPortal AppDirectory "C:\path\backend"
  nssm start GrantPortal
  ```
  Ollama and PostgreSQL install their own services. NGINX for Windows does not, so run `C:
ginx
ginx.exe`
  with NSSM the same way.
- **NGINX on Linux.** The same site file works there as it is (its comments give the install commands); the
  website is served from `/var/www/grant_portal` unless the `root` line is changed.
- **Hardware.** The two models take about 13 GB on disk (phi4 about 9 GB, NuExtract about 3.4 GB) and need
  enough memory to load together. Without a GPU, replies are slow.
- **Schedule the daily backup** (see below).

## The event log

The backend writes one line per important event to the terminal and to `logs/grant_portal.log` (the folder is
`log_directory` in `config/app_config.json`):

```
2026-11-15 14:41:07,170 INFO session=<id> user=demo_admin event=sign_in outcome=success role=admin
```

- At midnight the file is renamed with its date and a new one starts. The newest 90 days are kept
  (`log_retention_days`).
- The log never holds what a user typed, a password, a token or the text of an error, only the kind of error.
- Search for `WARNING` or `ERROR` to see only problems. Events logged: server start and stop, sessions, sign-in
  and sign-out, submissions, failed steps, dashboard access and package downloads.
- Every event is listed in `docs/logging.md`.

## Backup and restore

`deploy/db_backup.py` makes and restores backups with PostgreSQL's own tools (`pg_dump`, `pg_restore`). A
backup is one file that holds every table, every row and every stored package.

**Making a backup.** It uses the settings in `backend/.env`, checks that the file can be read back before
keeping it, and deletes backups older than `--keep-days` (default 14; 0 keeps all):

```
python deploy/db_backup.py backup                      (backups go to the folder backups/)
python deploy/db_backup.py backup --directory D:\grant_backups --keep-days 30
```

Run it at least daily, so no more than 24 hours of requests can be lost, and copy the backups to another disk:

- Windows Task Scheduler:
  `schtasks /Create /SC DAILY /ST 02:00 /TN "Grant Portal Backup" /TR "\"C:\path\backend\.venv\Scripts\python.exe\" \"C:\path\deploy\db_backup.py\" backup"`
- Linux cron: `0 2 * * * /path/backend/.venv/bin/python /path/deploy/db_backup.py backup`

**Restoring a backup.** This needs a database administrator login, given with PostgreSQL's usual variables:

1. Stop the backend.
2. Restore (the database must not exist yet; `--replace` deletes an existing one first):
   ```
   $env:PGUSER = "postgres"
   $env:PGPASSWORD = "<admin password>"
   python deploy/db_backup.py restore backups/grant_db_20261116_020000.dump --database grant_db
   ```
3. Give the program's account its rights again (a backup holds data, not accounts):
   ```
   psql -U postgres -d grant_db -v app_password="<the password>" -f database/create_app_account.sql
   ```
4. Start the backend and check the dashboard.

To test a restore, restore into another name (for example `--database grant_restore_test`), look at it with
`psql`, then drop it.

## Tests

```
backend/.venv/Scripts/python -m unittest discover -s tests
```

577 unit tests, with the models replaced by test doubles. The tests that use PostgreSQL create and drop their
own throwaway database, so they need an administrator login: put `DB_ADMIN_USER` and `DB_ADMIN_PASSWORD` in
`backend/.env` (the program itself never reads them). The database privilege and backup tests also need the
environment variable `GRANT_RUN_DB_TESTS=1`. Without these, 16 tests are skipped. Style is checked with
`flake8 backend tests` (PEP 8). The system test plan and its results are in the team's Software Requirements
Specification (SRS v4.1); the test data is listed in `docs/test_data_inventory.md`.

## Updating dependencies

- Backend: `backend/requirements.txt` holds exact, tested versions. To update, install the new versions, run
  the tests, run `pip-audit -r backend/requirements.txt --no-deps`, then copy `pip freeze` into the file.
- Frontend: `npm ci` installs the versions in `package-lock.json`; `npm audit` checks them.
- When this was written, `pip-audit` and `npm audit` both reported no known vulnerabilities.

## Limitations

- **The sign-in is a stand-in** with demo accounts in a configuration file, not real security. Replace
  `backend/auth.py` before real use.
- **One backend process.** Requests being filled in live in memory, so a backend restart ends every session in
  progress.
- **Speed.** With local models, a reply takes about a minute on the development laptop (RTX 4060 Laptop GPU,
  8 GB).
- **Duplicate list items.** A goal, budget item or partner updates an earlier one only when its description or
  name is the same apart from capitals and spacing; an overlapping or reworded one is stored as a second item,
  and the page cannot delete or merge items.
- **Reworded phrases in a reply.** A reply that repeats the user's words is accepted only when the phrase is
  identical; a reworded one is rejected and retried.
- **The model checks look at the form of an answer**, not whether it is right. Generated package text should be
  read by a person before it is used. All data in this repository is mock data.
- **Session expiry** lines appear in the log when the server is next used, not at the moment a session ends.

## AI usage

The program uses two locally hosted models at run time: NuExtract 3 (NuMind) and Phi-4 (Microsoft), through
Ollama. During development the team used Claude (Anthropic), Claude Sonnet 5.5 and Claude Opus 5.5, to help
write and review code, tests and documentation, including this README. The team is responsible for reviewing
and testing that work; the SRS and the Detailed Design Document record where AI was used and what has been
reviewed.
