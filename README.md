# Hermes Agentic Job Search & Application Operations

A production-grade, config-driven, least-privilege agentic job search and application operations system built primarily for **Hermes Agent (`NousResearch/hermes-agent`)** on macOS, while adhering strictly to cross-CLI open standards (`AGENTS.md` + `.agents/skills/*/SKILL.md` + MCP/CLI + standalone Python 3.12+ CLI + FastAPI/React Web UI).

---

## Architecture Overview

```text
+-----------------------------------------------------------------------------------+
|  Cross-CLI Orchestrator: AGENTS.md  <--  CLAUDE.md (@AGENTS.md)                   |
|  Portable Skills: .agents/skills/*/SKILL.md  <--  .claude/skills, .github/skills  |
+-----------------------------------------+-----------------------------------------+
                                          |
                                          v
+-----------------------------------------------------------------------------------+
|  Standalone Python 3.12+ Engine (src/cli.py & src/pipeline.py)                    |
|  - Multi-Provider LLM Router (9Router, Anthropic, Gemini, OpenAI, OpenRouter)     |
|  - Hybrid Scrapers (citrolabs/ego-lite macOS Spaces + httpx/bs4)                  |
|  - SQLite State & O(1) Dedup (data/state.db) + .docx Studio + Google Drive/Sheets |
+-----------------------------------------+-----------------------------------------+
                                          |
                                          v
+-----------------------------------------------------------------------------------+
|  Local Web Dashboard (FastAPI + React/Tailwind @ http://127.0.0.1:8420)           |
|  [0] Dashboard & Today | [1] Phase A | [2] Phase B1 | [3] Phase B2 | [4] Phase C | [5] Config
+-----------------------------------------------------------------------------------+
```

---

## Least-Privilege Permission Matrix

Enforced at three layers: Hermes `toolsets`, `SKILL.md` `allowed-tools`, and Python runtime checks in `src/permissions.py`:

| Role / Skill | Hermes `toolsets` | Allowed Scope | Hard-Blocked / Denied |
| :--- | :--- | :--- | :--- |
| `portal-scraper` | `["terminal", "web"]` | Read-only `httpx`/`bs4`, read-only `ego-lite`, `src.cli discover` | Google Drive/Sheets, `.docx` writes, clicking Apply/Submit |
| `job-discovery-triage` | `["terminal", "file"]` | Read-only SQLite + read-only Drive/Sheets lookup | Drive/Sheets writes, `.docx` writes, browser form actions |
| `cv-coverletter-builder` | `["file", "terminal"]` | Read-only Master CV/archetypes; write `.docx` strictly inside `staging/` | Scraping/network, Drive uploads, Sheets edits, writes outside `staging/` |
| `recruiter-redteam-review` | `["file"]` | **Strictly read-only** (`staging/`, raw JD, Master CV) | Zero file write/edit tools, zero web, zero Drive/Sheets writes |
| `frontier-advisor` | `[]` | Pure reasoning on compact JSON escalation packet | Zero external tools (no FS, terminal, web, or Drive) |
| `gdrive-tracker-sync` | `["terminal", "file"]` | Upload approved `staging/` `.docx`; targeted row append/update in Sheets | Rebuilding/deleting Dashboard charts, editing Master CV, scraping |
| `portal-autofill` | `["terminal"]` | `ego-lite` form fill & `.docx` attach from `staging/` | Hard-blocked from clicking final `Submit` (`allow_submit: false`), Drive/Sheets writes |

---

## Cross-CLI Setup (Zero Prompt Duplication)

1. **Hermes Desktop / CLI:** Reads `AGENTS.md` and `.agents/skills/*/SKILL.md`. Copy `config/hermes.profile.example.yaml` into `~/.hermes/config.yaml`.
2. **Claude Code:** Reads `CLAUDE.md` (`@AGENTS.md`) and `.claude/skills` (symlinked to `../.agents/skills`).
3. **OpenAI Codex / OpenCode / Antigravity CLI:** Read `AGENTS.md` and `.agents/skills/` natively.
4. **GitHub Copilot CLI:** Reads `AGENTS.md` and `.github/skills` (symlinked to `../.agents/skills`).

---

## Installation & Quickstart (`--dry-run` Out of the Box)

> For full step-by-step daily usage across the Web UI, CLI, and Hermes Desktop, see [USAGE_GUIDE.md](USAGE_GUIDE.md). For planned enhancements (including Token & Budget Management), see [ROADMAP.md](ROADMAP.md). For migrating to another macOS user account, see [MOVE_TO_ANOTHER_USER.md](MOVE_TO_ANOTHER_USER.md).

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Build the React/Tailwind Web UI
cd ui && npm install && npm run build && cd ..

# Auto-wire gitignored config/config.yaml from detected active providers (e.g. 9Router)
python -m src.cli doctor --auto-wire

# Run the out-of-the-box end-to-end --dry-run demo using sanitized fixtures in examples/
python -m examples.run_dry_run_demo

# Launch the local tabbed Web Dashboard at http://127.0.0.1:8420
python -m src.cli ui --dry-run
```

---

## Multi-Provider Routing, `9Router` & Fallbacks

- `config/config.example.yaml` defines reusable named profiles (`9router`, `anthropic`, `gemini`, `openai`, `openrouter`, `mock`).
- **9Router (`http://localhost:20128/v1`):** Start 9Router locally; `python -m src.cli doctor --auto-wire` detects reachable models automatically.
- **Tiered Failover:** `worker` tier handles scraping extraction, triage, CV generation, and sync; `advisor` tier (`frontier-advisor`) is consulted *only* on ATS multi-req collisions, borderline fit (`6.0–7.5/10`), or Loop 1 Red-Team failure (`< 7.0`). Any `429`, `5xx`, `401/403`, timeout, or missing/locked key fails over automatically to the next provider and logs token telemetry in `data/state.db`.

---

## MCP Discovery Pilot (Phase A)

- Discovery can run via configured MCP server(s) using `mcp_integration` in [config/config.yaml](/Users/sandeep/Projects/hermes-job-ops/config/config.yaml).
- Mode control:
  - `best_effort`: fallback to native discovery on MCP failure
  - `fail_closed`: return explicit error on MCP failure
- Tier gates:
  - Tier 1 enabled by default
  - Tier 2 enabled for pilot
  - Tier 3 remains opt-in (`tier3_enabled: false`)
- Operational rollback and KPI signoff are documented in [MCP_DISCOVERY_RUNBOOK.md](/Users/sandeep/Projects/hermes-job-ops/docs/MCP_DISCOVERY_RUNBOOK.md).

---

## `ego-lite` & Local-Only Portal Credentials (LinkedIn / Naukri)

1. Install `citrolabs/ego-lite` on macOS and sign in once to isolated Spaces (`job-ops-linkedin`, `job-ops-naukri`) so your browser session persists without passwords.
2. If you want local automated fallback login when a session expires, store credentials **only locally** in either:
   - Gitignored `.env` (`LINKEDIN_EMAIL`, `LINKEDIN_PASSWORD`, `NAUKRI_EMAIL`, `NAUKRI_PASSWORD`), **or**
   - Gitignored `config/credentials.local.yaml` (copy from `config/credentials.example.yaml` and run `chmod 600 config/credentials.local.yaml`).
3. Credentials are read locally inside `src/scrapers/ego_lite.py` and are **never** committed to git, sent to any LLM, stored in SQLite, or returned by Web UI endpoints (only `SET` / `NOT SET` is shown).

---

## Google Workspace Setup

- **Precondition Outside the Sandbox (Standalone OAuth Desktop, `backend: auto` or `api`):**
  1. Initialize/unlock the encrypted vault (`config/credentials.local.enc`) in Tab 5 or `python -m src.cli vault setup`.
  2. In [Google Cloud Console](https://console.cloud.google.com/), create a project, enable **Google Drive API** and **Google Sheets API**, set the OAuth consent screen to **External** (Testing) with your Gmail under **Test users**, and create an **OAuth client ID → Desktop app** (`client_secret_*.json`).
  3. Connect in Tab 5 (**Google Drive & Sheets Connection → Connect Google Account**) or run `python -m src.cli google-auth --client-secret-file ~/Downloads/client_secret.json --backend api` (stores refresh token encrypted in `config/credentials.local.enc`).
- **Inside Antigravity Sandbox (`backend: cli`):** Authenticate `gdrive` and `gsheets` CLI shims when running inside an agent environment.
- **Target IDs:** Optionally set `GDRIVE_MASTER_PROMPT_ID`, `GDRIVE_MASTER_CV_ID`, `GDRIVE_APPLICATIONS_FOLDER_ID`, `GSHEET_TRACKER_ID`, and `GSHEET_REPORTS_ID` in your gitignored `.env` (or leave blank to resolve by exact file title).

---

## CLI Stage Reference

```bash
python -m src.cli doctor
python -m src.cli discover --jd-file examples/sample_jd.md --company "Acme Cloud" --title "Principal Test Architect" --dry-run
python -m src.cli generate --job-id 1 --dry-run
python -m src.cli review --job-id 1 --dry-run
python -m src.cli sync --job-id 1 --dry-run
python -m src.cli prefill --job-id 1 --dry-run
python -m src.cli ui
```

---

## Running Tests

```bash
pytest -v
```
