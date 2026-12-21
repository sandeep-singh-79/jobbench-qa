# Usage Guide — Hermes Agentic Job Ops

This guide walks through first-time setup, daily operations in the Web Dashboard (`http://127.0.0.1:8420`), standalone CLI commands, and driving the pipeline from Hermes Desktop or any cross-CLI harness.

---

## 1. First-Time Setup

### Option A: Interactive Setup via the Web Dashboard (Recommended)
1. **Start the local server:**
   ```bash
   cd hermes-job-ops
   .venv/bin/python -m src.cli ui
   ```
   Open `http://127.0.0.1:8420` in your browser.
2. **Check the `System Setup` banner on Tab 0 (`Dashboard & Today`):**
   - **Providers:** Should show `READY` when `9Router` (`http://localhost:20128/v1`) or a provider API key (saved in the encrypted vault, `.env`, or `shell_env`) is active.
   - **Master CV:** Should show `READY` (`data/master_cv.docx`).
   - **ego-lite:** Should show `READY` once `ego lite.app` onboarding is completed.
   - **Portal Creds:** Click **Configure Credentials & Portals →** to jump straight to **Tab 5**.
3. **Set Master Passphrase & Encrypt Local Secrets (Tab 5 → `Encrypted Portal Credentials Vault` or `AI Model Provider API Keys Vault`):**
   - Set a **Master Passphrase** (min 8 chars) and click **Encrypt & Initialize** (leave **Cache wrapped unlock key in OS Keychain** checked for zero-prompt daily runs on this Mac). Any existing plaintext passwords in `config/credentials.local.yaml` and provider API keys in local `.env` are automatically migrated into the shared AES-256-GCM encrypted `config/credentials.local.enc` (`chmod 600`) and scrubbed from plaintext files (leaving unrelated `.env` entries intact).
   - **Portal Credentials:** Select a portal (`linkedin`, `naukri`, `indeed`, or any custom portal you added), enter your **Email / Username** and **Password**, and click **Save Local Credentials**. Credentials are never synced online or returned in API responses (only `SET` / `NOT SET` / `LOCKED` is shown).
   - Click **Test Sign-In** next to any `SET` portal to verify login inside an isolated `ego-browser` Space (if 2FA/CAPTCHA verification is triggered, complete it in the open `ego-browser` window so the session cookies persist in that Space).
   - **AI Model Provider Keys:** Select a provider (`9router`, `anthropic`, `gemini`, `openai`, `openrouter`), paste its API key, and click **Save API Key**, then click **Verify**. Keys are decrypted lazily only at request/verify time (`shell_env` overrides the vault if exported).
4. **Precondition (Outside Sandbox) — Connect Google Drive & Sheets (Tab 5 → `Google Drive & Sheets Connection`):**
   - Required before running **Pull Google Drive Data** (Tab 0) or live Drive/Sheets sync (Phases B/C) outside the Antigravity sandbox (once the shared vault is initialized & unlocked):
     1. In [Google Cloud Console](https://console.cloud.google.com/), create a project (e.g. `agentic-job-ops`).
     2. **APIs & Services → Library** → enable **Google Drive API** and **Google Sheets API**.
     3. **Google Auth Platform / OAuth consent screen** → choose **External** (Testing mode) and add your Gmail address under **Test users**.
     4. **Clients → Create OAuth client ID** → Application type: **Desktop app** → download `client_secret_*.json`.
     5. Keep **Backend Mode** on `auto` (or `api`), paste/load the JSON in Tab 5, and click **Connect Google Account** (or run `.venv/bin/python -m src.cli google-auth --client-secret-file ~/Downloads/client_secret.json --backend api`).
   - Optionally pin exact `GDRIVE_MASTER_PROMPT_ID`, `GDRIVE_MASTER_CV_ID`, `GDRIVE_APPLICATIONS_FOLDER_ID`, `GSHEET_TRACKER_ID`, and `GSHEET_REPORTS_ID` in gitignored `.env` (or leave blank to resolve by exact file title).
5. **Add Extra Portals to Scrape (Tab 5 → `Add / Configure Scrape Portals`):**
   - Enter a **Portal Name / Slug** (e.g., `instahyre`, `wellfound`, `cutshort`).
   - Choose **Primary Driver**:
     - `bs4` (`httpx` + `BeautifulSoup4`) for static/public job pages.
     - `ego-lite` (`ego-browser`) for JS-heavy or authenticated portals.
   - Choose **Auth Mode** (`public`, `browser_session`, or `browser_session_or_local_env`).
   - Paste one or more `https://...` **Search URLs** and set the **Rate Limit (RPM)**.
   - Click **Add / Update Portal**. It immediately appears in **Tab 1 (`Phase A: Discovery`)** and in the credentials vault dropdown.

### Option B: Interactive Setup via CLI
```bash
.venv/bin/python -m src.cli setup
.venv/bin/python -m src.cli google-auth --client-secret-file ~/Downloads/client_secret.json --backend api
.venv/bin/python -m src.cli vault status
.venv/bin/python -m src.cli doctor
```
`setup` auto-wires `config/config.yaml`, initializes the dual-slot AES-256-GCM encrypted vault (`passphrase` + optional OS Keychain cache, migrating any legacy plaintext entries), lets you enter masked portal passwords (`hide_input=True`), and lets you register new portals from the terminal. Use `.venv/bin/python -m src.cli vault unlock|lock|setup` anytime.

---

## 2. Daily Job Operations Workflow (Web UI & CLI)

### Tab 0 — `Dashboard & Today` & Live Pipeline Strip
- **Live Pipeline Stage Bar (All Tabs):** Whenever any phase or **Run Full Pipeline** runs, a live progress strip under the top navigation shows the active stage (`Phase A: Discover` → `Approval` → `Phase B1: CV Studio` → `Phase B2: Red-Team` → `Phase C1: Drive & Sheets` → `Phase C2: Prefill`) with a real-time spinner and status badge across whichever tab you are viewing.
- **Today's Snapshot & Activity Trail:** Shows **Total Jobs Identified** (all jobs in local SQLite) separately from **Jobs Identified Today** (matching today's date), pending human approvals, drafts currently in recruiter review, jobs synced today, and a live **Recent Stage Activity Trail** backed by `GET /api/activity`.
- **Pipeline Funnel & Analytics:** Shows `Applied`, `Ready to Apply`, `Decision Pending`, `Discarded`, work-mode split (`Remote`, `Gurugram`, `Delhi`, `Noida`), and categorized **Channel Yield** (`Naukri`, `Indeed`, `LinkedIn`, `Instahyre`, `Company Career Pages`, `ATS Platforms`, `Job Boards & Aggregators`) — click any channel to expand its sub-level status breakdown and individual sub-channels/agencies.
- **Provider Health & Budget / Token Burn:** Displays live provider readiness, **Daily & Monthly USD Spend** progress bars (`WITHIN BUDGET` / `SOFT DOWNGRADE ACTIVE` at ≥80% / `HARD CAP REACHED` at 100%, returning HTTP `429` across all LLM endpoints including `/api/pipeline/run-full`), and token/cost burn broken down by step and tier (`worker` vs. `advisor`).
- **High-Value Sub-Task Logs & Telemetry Export:** Filterable JSONL sub-task event viewer (`llm_call` including failed/fallback attempts, `budget_event`, `scrape_sanitize`, `docx_lint`, `redteam_gate`, `drive_sync`, `portal_prefill`, `credential_test`) stored in `data/logs/events.jsonl` (`chmod 600`, rotating, auto-redacting secret keys while preserving `*_tokens` counters). Filterable via `GET /api/telemetry` (`job_id`, `step`, `provider`, `event`, `date_from`, `date_to`) and `GET /api/budget`, with one-click formula-safe **Telemetry CSV** and **Events JSONL** downloads (or via `.venv/bin/python -m src.cli telemetry --export out.csv|out.jsonl`).
- **Quick-Run Controls:** Click **Pull Google Drive Data** (`POST /api/sync/pull` or `.venv/bin/python -m src.cli pull`) to import/update historical rows from `Job Application Tracker - 2026` and `QA Leadership Job Reports - 2026`, or trigger **Run Phase A Discovery** / **Run Full Pipeline (Sample)** with live per-stage progression.

---

### Tab 1 — `Phase A: Discovery` (Triage & Approval Gate)
1. **Import Gemini Findings, Run Daily Scan, or Paste a JD:**
   - **Batch Gemini Paste (Default):** Copy the table, bulleted list, or URLs straight from your 9:30 AM Gemini output and click **Import & Score Batch Findings** (`POST /api/jobs/discover-batch`). Check **Also log newly surfaced roles to QA Leadership Reports** to replace manually asking Gemini to log findings.
   - **Unified Daily Scan (`Run Daily Scan`):** Automatically applies a **72h lookback on Mondays** (back to Friday 9:30 AM) and **48h Tue–Fri** (`POST /api/pipeline/daily-scan` or CLI `.venv/bin/python -m src.cli daily-scan --log-reports`). When ready to retire your Gemini task, copy `config/com.hermes.jobops.dailyscan.plist.example` to `~/Library/LaunchAgents/` to schedule it automatically at 9:30 AM Mon–Fri.
   - **Pull Latest Sheets / Log Surfaced:** Click **Pull Latest Sheets** to sync external sheet updates (preserving daily report `_tab` dates for Monday weekend lookbacks) or **Log Surfaced to QA Reports** to push pending `discovered` roles to today's report tab.
   - **Single Portal / JD:** Click **Scan `<portal>`** on any portal card or switch to **Single JD / URL** (CLI: `.venv/bin/python -m src.cli discover --url "https://..." --portal direct_ats`).
2. **Review the Scorecard & Guardrails:**
   - Default listing order places **Expiring Soon** jobs (earliest upcoming `Closing Date` / `Apply by`) at the top, followed by remaining roles ordered by **latest discovery date**.
   - Filter discovered jobs by **Search Keyword**, **Portal / Channel**, **Company**, **Location / Work Mode**, **Expiry / Apply-By Window**, **Status**, **Min Fit Score**, **Discovery Date**, or quick toggles (**Open / Actionable Only**, **Direct URL Only**, **ATS Collision Flagged**).
   - Click any **Job Title** (or **View Details / JD**) to expand its full stored job description, `Location`, `Salary`, `Posted Date`, `Fit Breakdown`, **Open Portal Posting** link, or click **Fetch Live JD** (`POST /api/jobs/{id}/fetch-jd`) to pull the latest live description from the portal URL.
   - Checks O(1) SQLite deduplication and `Job Application Tracker - 2026`.
   - Scores `/10` with Location Hierarchy weighting (`Remote > Gurugram > Delhi > Noida`).
   - Flags **ATS Multi-Requisition Collisions** (Workday, Oracle Recruiting Cloud, Greenhouse) and escalates borderline (`6.0–7.5 / 10`) or multi-req roles to `frontier-advisor`.
3. **Human Approval Gate:**
   - Click **Approve for Prep** (moves you to Tab 2), **Hold**, or **Discard**.
   - Unapproved or discarded jobs are blocked from Phase B CV generation unless `--force` is passed via CLI.

---

### Tab 2 — `Phase B1: CV & Cover Letter Studio`
1. Use the searchable job autocomplete selector (by `#ID`, company, title, or status) and verify or override its **Role Archetype** (`Test Architect / QA Modernization`, `QA Delivery Lead / Manager`, `AI & Quality Intelligence Architect`, `Senior / Principal SDET`, `Mobile/API QA Lead`).

   **Role Archetype Ready-Reckoner** (also applies to the per-job dropdown in **Batch B1 + B2**):

   | Pick this Archetype | When the JD emphasizes… |
   |---|---|
   | `Test Architect / QA Modernization` | Enterprise test strategy, framework/CI transformation, QE governance, shift-left/modernization |
   | `AI & Quality Intelligence Architect` | Agentic/AI-assisted testing, LLM evals, self-healing automation, quality intelligence/metrics |
   | `QA Delivery Lead / Manager` | People/team leadership, release sign-off, stakeholder/client delivery, sprint & QA ops |
   | `Senior / Principal SDET` | Hands-on coding, Playwright/Selenium/framework engineering, CI/CD pipelines, deep IC automation |
   | `Mobile/API QA Lead` | iOS/Android (Appium/XCUITest/Espresso), REST/GraphQL contract & backend API testing |

   *Quick rule:* Match the top 2–3 requirements in the JD title + summary (management/delivery → `QA Delivery Lead / Manager`; hands-on code → `Senior / Principal SDET`; AI/LLM/agentic → `AI & Quality Intelligence Architect`; org-wide strategy → `Test Architect / QA Modernization`; mobile/API-heavy → `Mobile/API QA Lead`).
2. When `google_drive.drive_native: true` is set, the system checks `modifiedTime` on Google Drive and fetches your latest `Master CV` automatically into `data/.drive_cache/` without manual downloads.
3. Click **Generate / Regenerate (Staging + Drive)** (or run CLI):
   ```bash
   .venv/bin/python -m src.cli generate --job-id 1
   ```
   When `google_drive.drive_native: true` is active, this writes the tailored CV and Cover Letter `.docx` files into `staging/<YYYY-MM-DD>/<Company_Name>/` **and** uploads them directly to `job_applications/<YYYY-MM-DD>/<Company_Name>/` on Google Drive (saving their Drive links right away while leaving Google Sheets updates for Phase B2/C).
4. Inspect:
   - **Zero-Fabrication & Anti-Contamination Linter:** Confirms zero banned AI clichés (`results-driven`, `dynamic`, `passionate about`, `tapestry`, `testament to`, `synergy`, `delve`) and zero leftover company/req artifacts.
   - **Staged Preview & Drive Links:** View the generated CV and Cover Letter text stored inside `staging/<YYYY-MM-DD>/<Company_Name>/` along with direct Google Drive folder/file links.

---

### Tab 3 — `Phase B2: Recruiter Red-Team Gate`
1. **Syncing Externally Created / Regenerated Docs from Google Drive:**
   - **Tab 0 → Pull Google Drive Data** only pulls Google Sheets metadata (`Tracker` & `QA Leadership Reports`), Master Prompt, and Master CV — it does **not** pull per-job `.docx` files from `job_applications/`.
   - Whenever you create or **regenerate** a CV or Cover Letter directly on Google Drive (`job_applications/<YYYY-MM-DD>/<Company>/`), first ensure older superseded `.docx` versions are removed from that Drive folder, then select the job in **Tab 3** and click **Fetch Docs from Drive** (`POST /api/jobs/{id}/fetch-drive-docs`) to overwrite local `staging/` with the newest Drive copies.
   - Always click **Fetch Docs from Drive** *before* reviewing or clicking **Confirm Submitted (Mark Applied)** — otherwise Phase C sync (`run_sync`) would upload stale local `staging/` copies back to Drive.
2. Keep **Audit-Only (Preserve Drive/CV)** checked to review existing Drive/Gemini documents without overwriting them or triggering Loop 2 regeneration/sync, or uncheck it to run the full auto-revise & sync loop (CLI: `.venv/bin/python -m src.cli review --job-id 1 [--audit-only]`):
   ```bash
   .venv/bin/python -m src.cli review --job-id 1 --audit-only
   ```
3. **How the Loop & Auto-Sync Work:**
   - The strictly read-only `recruiter-redteam-review` audits the staged `.docx` files against the JD and Master CV.
   - **Score `>= 7.0`:** Passes immediately (`status: ready_to_sync`). When `auto_sync_on_pass: true` is set, it **automatically** triggers Phase C1 to upload CV `.docx`, Cover Letter `.docx`, and `Recruiter_Audit_Notes.md` to Google Drive and update both Google Sheets (`status: synced`).
   - **Loop 1 `< 7.0`:** Escalates a compact packet to `frontier-advisor`, writes `Recruiter_Audit_Notes.md`, and automatically hands back to `cv-coverletter-builder` for **Loop 2** revision (capped at `max_review_loops: 2`).
   - If Loop 2 still scores `< 7.0`, automatic looping stops (`review_failed`) for manual intervention.

---

### Tab 4 — `Phase C: Drive Sync & Portal Prefill`
1. **Dual-Workbook Google Drive & Sheets Sync:**
   - Auto-runs after a `>= 7.0` Red-Team pass (or trigger manually with **Sync Drive & Sheets** / `.venv/bin/python -m src.cli sync --job-id 1`).
   - Uploads CV `.docx`, Cover Letter `.docx`, and `Recruiter_Audit_Notes.md` to `job_applications/<YYYY-MM-DD>/<Company_Name>/` in Google Drive.
   - Upserts the row in **`Job Application Tracker - 2026`** (`Job Applications!B22:I250`) by `(Job Title, Company)`.
   - When `sync_reports_workbook: true` is enabled, also updates **`QA Leadership Job Reports - 2026`**:
     - Mirrors the matching row into **`Tracker Sync!A1:H250`**.
     - Ensures today's daily tab (`Dec 14, 2026`, copying headers from `Report Template` if new) exists and upserts columns `A:H` while preserving the live `INDEX/FILTER` lookup formula in Column `I` and keeping all `Dashboard` charts intact.
2. **Launch `ego-lite` Prefill Helper (or Manual Apply Fallback):**
   - Click **Launch ego-lite Prefill (Pause Before Submit)** (or run `.venv/bin/python -m src.cli prefill --job-id 1`).
   - Opens an isolated `ego-browser` TaskSpace, navigates to the application URL, attaches your staged `.docx` CV if a file input exists, and hands control off to you **before** clicking `Submit` (`allow_submit: false` is hard-blocked).
   - **Manual Apply Fallback (Cloudflare / Anti-Bot / Multi-Step Search URLs):** If a portal sits behind Cloudflare/bot verification or needs manual login/LinkedIn sign-in, apply directly in your browser using the local `.docx` files already fetched into `staging/<YYYY-MM-DD>/<Company>/` (no separate Drive download needed once fetched).
3. **Confirm Submission:**
   - After manually clicking Submit on the portal, click **Confirm Submitted (Mark Applied)** to update SQLite funnel metrics and automatically update the status to `Applied` in both `Job Application Tracker - 2026` and `QA Leadership Job Reports - 2026` (ensure **Fetch Docs from Drive** was run first if your `.docx` files were regenerated externally on Drive).

---

### Tab 5 — `Config & Permissions`
- **Encrypted Portal Credentials Vault:** Set/rotate Master Passphrase, unlock after migrating users, lock session or clear OS Keychain cache, and add / **Test Sign-In** / clear encrypted local portal logins (`config/credentials.local.enc`, `chmod 600`).
- **Google Drive & Sheets Connection (Standalone OAuth Desktop + `auto` backend):** Runs via Antigravity shims when on `PATH`, or seamlessly falls back (`backend: auto` or `api`) to direct Google Drive v3 + Sheets v4 REST APIs outside the sandbox using a PKCE loopback OAuth Desktop token stored AES-256-GCM encrypted inside `config/credentials.local.enc`:
  1. In [Google Cloud Console](https://console.cloud.google.com/), create a project (e.g. `agentic-job-ops`).
  2. Enable **Google Drive API** and **Google Sheets API**.
  3. Under **OAuth consent screen**, pick **External** (Testing mode) and add your Gmail address under **Test users**.
  4. Under **Credentials / Clients**, click **Create OAuth client ID** -> **Desktop app** -> download `client_secret_*.json`.
  5. Load/paste the JSON in Tab 5 (**Connect Google Account**) or run:
     ```bash
     .venv/bin/python -m src.cli google-auth --client-secret-file ~/Downloads/client_secret.json --backend api
     ```
- **AI Model Provider API Keys Vault:** Shares the same dual-slot AES-256-GCM vault (`config/credentials.local.enc`, `chmod 600`) with inline lock/unlock controls. Set, **Verify** (live `/models` or 9Router `/chat/completions` auth check), or clear API keys (`NINE_ROUTER_API_KEY`, `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`). Keys are decrypted lazily only during provider requests or verification (`shell_env` overrides the vault if exported; locked vaults return HTTP `423` with no plaintext fallback; uninitialized vaults fall back to `.env` until encrypted and auto-migrated on setup/unlock). Values are never returned in HTTP responses.
- **Add / Configure Scrape Portals:** Add, tune, or delete job portals (`config/config.yaml`).
- **Review Gate, Budget & Token Management:** Adjust `review_threshold`, `max_review_loops`, `dry_run`, and budget guardrails (`daily_usd_cap`, `monthly_usd_cap`, `max_tokens_per_job`, `soft_downgrade_pct`, `hard_stop_at_cap`), plus inspect **Tier & Per-Stage Model Routing** (`discover` on Flash, `generate`/`review` on Sonnet, `escalate` on Opus).
- **Least-Privilege Tool Matrix:** Read-only audit view of allowed/denied actions and Hermes `toolsets` per agent role.

---

## 3. Using with Hermes Desktop & Other AI CLIs

Open your AI CLI inside the `hermes-job-ops` repository root (which loads `AGENTS.md`, `CLAUDE.md`, and `.agents/skills/*/SKILL.md` automatically):

- **Phase A Prompt:** *"Use `job-discovery-triage` to evaluate this JD URL `<url>` and stop for my approval before generating documents."*
- **Phase B Prompt:** *"Job #4 is approved. Run `cv-coverletter-builder` and `recruiter-redteam-review` and show me the Loop score and lint status."*
- **Phase C Prompt:** *"Job #4 passed Red-Team. Run `gdrive-tracker-sync` and launch `portal-autofill` without submitting."*

---

## 4. Dry-Run Demo & Troubleshooting

- **Safe Offline Demo:** Run the entire pipeline against mock providers and sample fixtures in `examples/`:
  ```bash
  .venv/bin/python -m examples.run_dry_run_demo
  .venv/bin/python -m src.cli ui --dry-run
  ```
- **9Router Offline:** Ensure 9Router is listening on `http://localhost:20128/v1`, or save a backup API key (`ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `OPENAI_API_KEY`, `OPENROUTER_API_KEY`) in Tab 5's **AI Model Provider API Keys Vault** (`config/credentials.local.enc`, or `.env` before vault init) so `llm_router.py` fails over automatically.
- **`ego-browser` Missing:** Open `ego lite.app` once to finish onboarding (`~/.local/bin/ego-browser`), then re-run `.venv/bin/python -m src.cli doctor`.
- **Moving to Another macOS User:** Follow [MOVE_TO_ANOTHER_USER.md](MOVE_TO_ANOTHER_USER.md).
