# Roadmap & Planned Next Steps

---

## 1. Completed Milestones (**Implemented & Closed**)

- **Budget & Token Management:** Provider pricing table (`budget.pricing_per_1m_usd`), daily/monthly/per-job caps (`daily_usd_cap`, `monthly_usd_cap`, `max_tokens_per_job`), automatic soft downgrade (`>= 80%`) to Flash (`budget.downgrade_model`), hard stop at 100% (`HTTP 429`), and live spend bars in **Tab 0** + editable controls in **Tab 5**.
- **High-Value JSONL Sub-Task Telemetry & Exports:** Secret-scrubbing rotating JSONL logger (`data/logs/events.jsonl`, `chmod 600`), filterable viewer (`GET /api/telemetry`), `.venv/bin/python -m src.cli telemetry --export`, and formula-safe CSV/JSONL exports.
- **In-App Vaults & Portal Management:** Local-only portal credentials (`config/credentials.local.yaml`, `chmod 600`), live `ego-browser` **Test Sign-In** (`POST /api/credentials/{portal}/test`), AI Model Provider API keys vault in `.env` (`PUT /api/providers/keys`, `POST /api/providers/{provider}/test`), and dynamic portal CRUD in **Tab 5**.
- **Drive-Native & Historical Pull (`run_pull`):** Mtime-cached Master CV & Master Prompt fetching, historical import from `Job Application Tracker - 2026` + `QA Leadership Job Reports - 2026` (preserving `_tab` Monday batch dates), and cumulative vs. today snapshot counters (`Total Jobs Identified` vs. `Jobs Identified Today`).
- **Applicant UX & Priority Ordering:** Clickable hierarchical **Channel Yield** sub-layers on **Tab 0**, **Expiring Soon → Latest Discovery** sorting with rich filters, expandable JD drawer, portal links, live JD fetch (`POST /api/jobs/{id}/fetch-jd`) on **Tab 1**, and searchable job autocomplete across **Tabs 2–4**.
- **Phase 1 & Phase 2 Gemini Bridge + Unified Daily Scan:**
  - **Batch Paste Gemini Findings / URLs** (`POST /api/jobs/discover-batch`) with Flash parsing, O(1) dedup, Phase A scoring, and optional logging of `Surfaced` rows to `QA Leadership Job Reports - 2026` (`POST /api/jobs/log-reports`).
  - **Unified Daily Multi-Portal Scan** (`POST /api/pipeline/daily-scan`, `.venv/bin/python -m src.cli daily-scan`) automatically applying a **72h Monday weekend lookback** (back to Friday 9:30 AM) vs. **48h Tue–Fri lookback**, plus a ready-to-load weekday 9:30 AM macOS LaunchAgent template (`config/com.hermes.jobops.dailyscan.plist.example`).
- **Discovery 3-Tab Split (`ui/src/tabs/DiscoveryTab.tsx`):** Split Discovery into **Open / Rest**, **Applied**, and **Discarded** sub-tabs with live counts and applied-state mutation protection.
- **Dual-Slot Encrypted Credential Vault (`src/vault.py`):** AES-256-GCM + `scrypt` (`N=16384`) passphrase vault + macOS Keychain slot (`config/credentials.local.enc`, `chmod 600`) for portal logins & OAuth tokens, with Tab 5 lock/unlock/rotation and CLI `vault` controls.
- **Standalone Google OAuth Desktop & REST Backend (`src/google_oauth.py`, `src/gdrive_client.py`):** `google_drive.backend: auto | cli | api` with PKCE `S256` localhost loopback OAuth, encrypted refresh tokens in vault, and direct Drive v3 + Sheets v4 REST support outside the Antigravity sandbox.

---

## 2. Future Enhancements (Open)

- **Applied Date Tracking, Filtering & Follow-Up Reminders:**
  - **SQLite Schema & Pull Backfill (`src/state_db.py`, `src/pipeline.py`, `src/gdrive_client.py`):** Add `applied_date` (`YYYY-MM-DD`) column to `jobs`; stamp `today_date_str()` once when transitioning to `applied` (preserving initial submission date across later syncs) and backfill historical `applied_date` during `run_pull()` from `Job Application Tracker - 2026` (`Date` column) / `'Tracker Sync'`.
  - **Discovery `Applied` Sub-Tab Filters & Sorting (`ui/src/tabs/DiscoveryTab.tsx`):** Show `Applied: <YYYY-MM-DD>` badge + age (`N days ago`), filter by **Applied Date** (`Today`, `Last 3 Days`, `Last 7 Days`, `7+ Days / Follow-Up Due`, or custom date), and sort by **Latest Applied** / **Oldest Applied**.
  - **Follow-Up Cadence Cues:** Flag applied roles past a configurable threshold (e.g., 7–10 days with no response/status change) for recruiter follow-up.
- **Web UI Per-Stage Model Dropdowns:** Allow changing `steps.<stage>.primary` directly in **Tab 5** without editing YAML.
- **Live OpenRouter / Provider Balance Polling:** Fetch remaining credit balance from provider billing APIs where supported.
- **Semantic Archive Search (`SQLite FTS5` / `sqlite-vec`):** Index 200+ past applications and interview prep notes inside `data/state.db` if the archive grows large.
- **Domain-Agnostic Multi-Role Refactor (PM / SM / Senior Architect / Marketing / Any Profession):**
  - **Config-Driven (`config/config.yaml`):**
    - `candidate.archetype_keywords`: Map role archetypes to JD trigger keywords so [`choose_archetype`](src/docx_engine.py) works without hardcoded engineering branches.
    - `candidate.default_role_title` / `target_roles[0]`: Drive blank-title fallbacks in `src/pipeline.py`, `src/docx_engine.py`, and scrapers from YAML.
    - `google_drive.reports_sheet_title`: Surface the configured workbook name via `/api/dashboard` and `/api/config` so UI labels render dynamically (or generic `"Job Reports"`) instead of hardcoded `"QA Reports"`.
  - **Auto-Detected (Zero Extra Config):** Dynamically parse `Heading 1`/`Heading 2` and uppercase section headings straight from whatever `Master_CV.docx` is uploaded in [`extract_master_cv_facts`](src/docx_engine.py), keeping `SECTION_HEADINGS` / optional `candidate.cv_section_headings` only as fallback.
  - **Generic Defaults:** Generalize `--dry-run` `MockTransport` outputs in `src/llm_router.py` to derive sample text from `target_roles` or domain-neutral templates.
