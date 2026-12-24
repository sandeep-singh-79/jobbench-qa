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
- **Applied Date Tracking, Backfill & Follow-Up Queue (`src/state_db.py`, `src/pipeline.py`, `DashboardTab.tsx`, `DiscoveryTab.tsx`):** Persists `applied_date` (`YYYY-MM-DD`) cleanly across submissions and Tracker/Reports pulls, displays `Applications Submitted by Date` and `Follow-Up Due (≥ 7d)` on **Tab 0**, and filters/sorts by `Applied Date` inside **Tab 1 → Applied**.
- **Pluggable MCP Server Integration (MVP for Discovery):** Delivered Slice A/B/C + Sprint 4 hardening for stdio MCP discovery with server registry CRUD, env-key vault support, policy guardrails (role/phase/tool allowlists), tier gating, `best_effort`/`fail_closed` runtime modes, telemetry (`mcp_server_test`, `mcp_call`, `mcp_policy_block`), persisted discovery source metadata, and Config/UI operability.

---

## 2. Future Enhancements (Open)

- **P0 — Incremental Drive/Sheets Pull by Date Range (New-Only Sync):** Add `pull` filters for `date_from`, `date_to`, and optional `only_new` so the harness can import only newly identified jobs for specific days/ranges, reduce sheet scan scope, and lower API/read overhead.
- **P0 — Login-Gated JD Verification + Exact Posting URL Guarantee in Phase A:** Add a verification pass for `login-gated` / thin JDs using stored encrypted portal credentials, then persist/show the exact validated posting URL in **Phase A → Discovery** listings and related job detail payloads.
- **P0 — MCP Integration Runtime Controls in Config UI:** Add frontend controls for `mcp_integration` (`enabled`, `mode`, `server_id`, `preferred_tool`, and tier toggles) so operators can activate/deactivate MCP discovery and change runtime behavior without editing YAML manually.
- **P1 — MCP Integration Post-MVP (Pending):** Extend beyond current MVP with HTTP/SSE transports, broader cross-phase orchestration, advanced reliability controls (circuit-breakers/backpressure), and Tier 3 opt-in governance refinements.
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
- **Hybrid Deterministic + LLM Phase A Triage Gate:** Pre-score jobs deterministically (hard filters for location/night-shift/years + weighted keyword/BM25 stack match) so clear rejects (`< 5.5`) and clear passes (`> 7.5`) skip the LLM at `$0`/ms latency, escalating only borderline `5.5–7.5` JDs (or missing metadata) to `LLMRouter` (`orca/deepseek/deepseek-v4.1-flash-1214-free` / `nvidia/poolside/laguna-xs-2.1`). Keep **Phase B1/B2** on LLM.
