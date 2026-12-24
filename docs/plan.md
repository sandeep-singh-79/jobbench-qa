# Temporary Implementation Plan — Pluggable MCP Servers

## 0) Discovery Summary (External MCP Explored First)

Repository explored: `sandeep-singh-79/briansjobsearch-mcp`

### Observed capabilities
- MCP stdio server with discovery/job-search focus and ATS board intelligence.
- Core + advanced tool surface includes:
  - Core workflow tools: `plan_search`, `find_jobs`, `verify_jobs`, `expand_boards`, `render_report`, `sweep_results`, `cancel_sweep`, `list_sources`, `catalog_boards`, `scan_site`, `expand_career_page`.
  - Advanced/hidden-by-default tools: `deep_sweep`, `vendor_search`, `refine_search`, `discover_wellfound`, `discover_hacker_news`, `discover_bluesky`.
- Supports long-running background sweeps with polling and cancellation semantics.
- MCP metadata exists in `server.json` with environment variables, stdio transport, and package distribution.

### Fit assessment for Agentic Job Ops
- Strong fit for **Phase A discovery augmentation** (job source expansion, posting freshness verification).
- Not a replacement for full pipeline (B1/B2/C phases remain app-specific: CV generation, red-team review, Drive/Sheets sync, portal prefill).
- Recommended approach: **optional pluggable provider** behind explicit allowlist + approval gates.

### Discovery Capability Coverage (New Findings)
#### What the harness already performs well today
- O(1)-style dedup + upsert/merge behavior in local SQLite.
- Multi-portal daily discovery loop with stale-window filtering.
- Live JD fetch/refresh from stored job links.
- Phase A fit scoring + watchouts + ATS collision escalation workflow.

#### What is partially covered today
- ATS intelligence breadth is narrower than MCP (current platform detection is limited).
- Listing-to-job-link extraction is mostly heuristic and portal-dependent.
- Authoritative timestamp normalization across ATS platforms is incomplete.

#### What MCP can add materially
- Board expansion and catalog-first discovery (`expand_boards`, `catalog_boards`).
- Source inventory/control-plane visibility (`list_sources`).
- Company-site ATS resolution + non-ATS career page extraction (`scan_site`, `expand_career_page`).
- Cross-company ATS index search and iterative query shaping (`vendor_search`, `refine_search`).
- Optional long-running sweep orchestration for exhaustive runs (`deep_sweep`, `sweep_results`, `cancel_sweep`).

---

## 1) Current-State Gap Check: MCP Plug-in Support in This System

Current codebase does **not** provide first-class pluggable MCP server management yet:
- No MCP server registry/config schema in app config model.
- No backend API endpoints for registering/testing/listing MCP servers.
- No middleware execution policy layer for external MCP tool invocation.
- No Config UI section to add/manage external MCP servers.

Conclusion: we need implementation work before adopting external MCP servers.

---

## 2) Implementation Plan (Temp)

## Goal
Add a safe, auditable, least-privilege mechanism to plug approved MCP servers into the harness, starting with discovery-only use-cases.

## Scope (MVP)
1. Register MCP server definitions (name, **stdio** transport, command/args, env-key references, allowed phases, enabled state).
2. Validate connection + list tools.
3. Enforce policy at middleware/runtime (phase + role + tool allowlist).
4. Expose Config UI management (create/edit/test/enable/disable).
5. Add telemetry for MCP invocation and failures.

## MVP Discovery Capability Rollout (Revised)
Most MCP discovery tools are relevant. To keep delivery safe, roll out in capability tiers:

- **Tier 1 (default-on in MVP pilot):**
  - `plan_search`, `find_jobs`, `verify_jobs`
  - Primary value: authoritative freshness + safer initial ingestion.

- **Tier 2 (enable after Tier 1 contract tests pass):**
  - `expand_boards`, `list_sources`, `catalog_boards`, `scan_site`, `expand_career_page`, `vendor_search`, `refine_search`, `discover_wellfound`
  - Primary value: board-level expansion, broader coverage, better source control.

- **Tier 3 (operator opt-in, non-default even during pilot):**
  - `deep_sweep`, `sweep_results`, `cancel_sweep`, `discover_hacker_news`, `discover_bluesky`
  - Primary value: exhaustive discovery; higher runtime/network cost and operational complexity.

Note: `render_report` remains optional and non-blocking for harness ingestion, since the harness already has a native UI and state model.

## Out of Scope (MVP)
- Automatic ingestion of arbitrary MCP servers from remote catalogs.
- HTTP/SSE MCP transports (defer until post-pilot; MVP is stdio-only).
- Non-discovery phases using external MCP tools.
- Multi-tenant secrets orchestration.

## Architecture Steps
1. **Config & persistence layer**
   - Add `mcp_servers` schema to config and optional DB cache for last health/tool snapshot.
2. **Backend execution adapter**
   - Add MCP client adapter abstraction with **stdio-first** implementation and transport interface ready for post-MVP HTTP/SSE.
3. **Policy middleware**
   - Add enforcement for role/phase/tool gates + timeout/rate limits + explicit error surfacing.
   - Add non-bypass enforcement so MCP usage cannot skip Phase A human approval gates.
4. **API surface**
   - Add endpoints: list/upsert/delete/test/discover-tools/enable-disable.
5. **UI surface**
   - Config Tab subsection for lifecycle management and test feedback.
6. **Observability + rollout**
   - Telemetry events, dry-run mode behavior, feature flag (`mcp_integration.enabled`).

## Deterministic Fallback & Gate Policy (Non-Negotiable)
1. Add `mcp_integration.mode` with two explicit modes:
   - `fail_closed`: MCP failure stops discovery step with explicit error.
   - `best_effort`: MCP failure falls back to native discovery path with warning + telemetry.
2. No silent fallbacks in either mode.
3. Regardless of mode, Phase A approval-gate behavior remains unchanged and mandatory.
4. Secrets and sensitive env values are redacted from logs, telemetry, and API responses.

---

## 3) User Stories (INVEST-compliant, split by Backend/Middleware/Frontend per slice)

## Slice A — Server Registration & Health Validation

### Story A-BE (Backend)
**Title:** Persisting MCP server definitions  
**As a** platform operator  
**I want** to save/update/delete MCP server definitions in config  
**So that** approved servers can be managed without code edits.

**Acceptance Criteria**
1. Given valid payload, when saving an MCP server, then config persists `id`, `name`, `transport=stdio`, `command`, `args`, `env_refs`, `allowed_phases`, `enabled`.
2. Given duplicate `id`, when creating, then API returns 409 with actionable error.
3. Given delete request, when server exists, then server is removed and response confirms deletion.
4. Given malformed payload, then API returns 400 with field-level validation.

**Dependencies**
- App config schema extension.
- Backward-compatible config migration.

**INVEST check**
- I: independent CRUD scope.
- N: naming + required fields negotiable.
- V: immediate operational control.
- E: 3–5 dev-days.
- S: bounded to persistence/API validation.
- T: API contract fully testable.

### Story A-MW (Middleware)
**Title:** Validating MCP connectivity and tool discovery  
**As a** platform operator  
**I want** a test action to validate server reachability and list tools  
**So that** broken registrations are caught before runtime.

**Acceptance Criteria**
1. Test endpoint starts stdio MCP process, performs handshake, and returns status (`ok|failed`), latency, and discovered tool names.
2. Failures return explicit cause categories (`connection_failed`, `auth_failed`, `protocol_error`, `timeout`).
3. Discovery results are cached with timestamp for UI display.
4. Timeout and output-size limits are configurable and default to safe values.

**Dependencies**
- Story A-BE.
- MCP client adapter base.

**INVEST check**
- Independent from UI; testable via API.

### Story A-FE (Frontend)
**Title:** Managing MCP servers in Config tab  
**As a** platform operator  
**I want** a UI to add/edit/delete/test MCP servers  
**So that** I can onboard servers without touching YAML.

**Acceptance Criteria**
1. Config tab shows MCP server table with status, enabled flag, allowed phases, last test time.
2. Add/edit form validates required fields before submit.
3. “Test connection” action shows success/failure + discovered tools.
4. Delete action requires confirmation.

**Dependencies**
- Story A-BE.
- Story A-MW for test feedback.

**INVEST check**
- Small, demonstrable admin workflow.

---

## Slice B — Policy Guardrails (Least Privilege + Phase Gating)

### Story B-BE (Backend)
**Title:** Defining MCP policy model  
**As a** product owner  
**I want** per-server policy metadata (`allowed_roles`, `allowed_phases`, `allowed_tools`)  
**So that** usage aligns with orchestrator guardrails.

**Acceptance Criteria**
1. Policy fields are required for enabled MCP servers.
2. Policy defaults are deny-by-default.
3. Config load fails fast with clear error on invalid policy combinations.
4. Redacted config response includes policy summary for UI.

**Dependencies**
- Slice A completed.

### Story B-MW (Middleware)
**Title:** Enforcing MCP policy at invocation time  
**As a** security-conscious operator  
**I want** middleware to block unauthorized MCP tool calls  
**So that** external servers cannot bypass role/phase constraints.

**Acceptance Criteria**
1. Invocation blocked when role/phase/tool not explicitly allowed.
2. Blocks are logged in telemetry with reason code.
3. Allowed invocations include correlation ID for traceability.
4. Middleware never silently falls back; explicit error returned.
5. Middleware enforces allowlist-only command execution paths for stdio MCP servers.

**Dependencies**
- Story B-BE.
- Existing permissions model integration.

### Story B-FE (Frontend)
**Title:** Configuring MCP policy safely in UI  
**As a** platform operator  
**I want** clear policy controls with deny-by-default UX  
**So that** misconfiguration risk is minimized.

**Acceptance Criteria**
1. UI exposes allowlists (roles/phases/tools) with safe defaults (none selected).
2. Enabling server is blocked until minimum policy fields are set.
3. Inline warnings explain high-risk choices.
4. Saved policy round-trips correctly from API.

**Dependencies**
- Story B-BE.
- Story B-MW (for validation behavior parity).

---

## Slice C — Discovery Workflow Integration (Phase A only, behind flag)

### Story C-BE (Backend)
**Title:** Routing discovery via MCP integration path  
**As a** workflow operator  
**I want** Phase A to optionally call configured MCP tools  
**So that** discovery quality improves while existing path remains intact.

**Acceptance Criteria**
1. Feature flag `mcp_integration.enabled` gates MCP route.
2. Discovery pipeline can choose MCP strategy per portal/profile and per capability tier.
3. If MCP path fails in `fail_closed`, pipeline returns explicit error and preserves current job state.
4. If MCP path fails in `best_effort`, pipeline falls back to native discovery and records warning telemetry.
5. Existing non-MCP discovery path continues unchanged when flag off.
6. MCP-enabled discovery cannot bypass Phase A approval gates (`Apply/Hold/Discard` flow remains enforced).
7. Tier 1 tools are available by default in pilot; Tier 2/3 are gated by explicit config flags.

**Dependencies**
- Slice A + B complete.
- Pipeline integration points in discovery step.
- `mcp_integration.mode` config support.

### Story C-MW (Middleware)
**Title:** Normalizing MCP outputs for internal ingestion  
**As a** pipeline maintainer  
**I want** mapper/validator middleware for MCP tool outputs  
**So that** downstream dedup/scoring gets consistent schema.

**Acceptance Criteria**
1. Output mapper validates required fields (`url`, `title`, `company`, `posted_date/source`).
2. Invalid payloads are rejected with structured errors.
3. Mapper includes source attribution (`mcp_server_id`, `tool_name`, `run_id`).
4. Contract tests cover at least one successful and one malformed response.

**Dependencies**
- Story C-BE.
- Existing job schema + dedup contract.

### Story C-FE (Frontend)
**Title:** Showing MCP discovery usage and health in UI  
**As a** user  
**I want** visibility when discovery used MCP and whether it succeeded  
**So that** I can trust or troubleshoot results.

**Acceptance Criteria**
1. Discovery results include “source: native/mcp:<server>”.
2. UI displays MCP run summary (tool used, duration, status).
3. Errors/fallbacks surface actionable text, including whether run was `fail_closed` or `best_effort`.
4. Telemetry filters include MCP events.

**Dependencies**
- Story C-BE.
- Story C-MW.

---

## 4) Senior PO Review (Gate)

Review outcome: **PASS with refinement notes applied**

### PO assessment
- Stories are vertically sliceable and independently demonstrable.
- Scope is constrained to MVP + Phase A (good risk control).
- Acceptance criteria are testable and behavior-focused.
- Dependency chain is clear and avoids frontend-first deadlocks.

### Refinements applied
1. Enforced deny-by-default policy as non-negotiable in Slice B.
2. Added explicit no-silent-fallback criterion for middleware and UI.
3. Kept Slice C behind feature flag for safe rollout.
4. Narrowed MVP to stdio transport first; deferred HTTP/SSE.
5. Added deterministic fallback modes and explicit Phase A gate non-bypass criteria.

---

## 5) Sprint Plan (Vertical Slicing)

## Sprint 1 — Foundation + Operability (Slice A)
- A-BE, A-MW, A-FE
- Exit criteria: server can be registered/tested/managed end-to-end.
- Definition of Done:
  - Unit + API tests for CRUD/validation and stdio handshake paths.
  - Config docs updated with `mcp_servers` schema and examples.
  - Telemetry entries emitted for test runs (`ok` and failure categories).

## Sprint 2 — Security & Governance (Slice B)
- B-BE, B-MW, B-FE
- Exit criteria: policy enforcement blocks unauthorized invocations with traceability.
- Definition of Done:
  - Policy enforcement tests for role/phase/tool denies and allow cases.
  - Secret-redaction tests for logs/API/telemetry.
  - Threat-model checklist for allowlist-only stdio command execution completed.

## Sprint 3 — Discovery Integration Pilot (Slice C)
- C-BE, C-MW, C-FE
- Exit criteria: Phase A can run with MCP path behind feature flag, with telemetry and UI visibility.
- Definition of Done:
  - Integration tests for `fail_closed` and `best_effort` modes.
  - Regression tests proving native discovery unchanged when feature flag is off.
  - Approval-gate regression checks proving MCP route cannot bypass human decision gate.
  - Tier 1 tool contracts validated and enabled by default for pilot.

## Sprint 4 — Hardening (optional)
- Contract-test expansion, performance tuning, docs/runbook updates, rollback drills.
- Definition of Done:
  - Load/reliability baseline captured for representative discovery runs.
  - Runbook includes incident rollback procedure to native-only mode.
  - Pilot-readiness signoff with success/failure KPIs.
  - Tier 2 capability set promoted after contract and regression pass; Tier 3 remains opt-in.

### Sprint 4 Implementation Notes (2026-12-24)
- Added hardening runbook: [MCP_DISCOVERY_RUNBOOK.md](/Users/sandeep/Projects/hermes-job-ops/docs/MCP_DISCOVERY_RUNBOOK.md).
- Expanded Slice C contract tests:
  - MCP `content[].text` wrapped JSON payload parsing
  - native-path regression when MCP integration is disabled
  - fail-closed policy block behavior
  - Tier 2 disabled/enabled gate coverage
  - multi-job MCP discovery persistence checks
  - reliability baseline test for MCP discovery success ratio and p95 wall time
- Promoted Tier 2 pilot defaults in config model + examples; Tier 3 remains opt-in.

---

## 6) Decision

Proceed with a **pilot integration** of external MCP servers (starting with discovery-only use-cases like `briansjobsearch-mcp`) rather than replacing native pipeline behavior wholesale.

---

## 7) Post-MVP Full Integration Roadmap (Future Scope)

This section defines what “full integration” means beyond the current MVP/pilot.

## Full Integration Objective
Evolve from Phase A-only MCP augmentation to a platform-grade MCP integration layer spanning discovery, generation, review, sync, and prefill workflows with enterprise-grade policy, reliability, and observability.

## Full Integration Epics

### Epic F1 — Transport & Runtime Expansion
- Add HTTP/SSE MCP transports in addition to stdio.
- Introduce connection pooling, retries, circuit breakers, concurrency controls, and backpressure.
- Add per-server runtime profiles (timeouts, retry budgets, output caps, rate windows).

### Epic F2 — Cross-Phase MCP Orchestration
- Extend integration points from Phase A into B1/B2/C where appropriate.
- Define per-phase MCP capability contracts and explicit phase boundaries.
- Preserve all human approval gates and non-bypass controls across phases.

### Epic F3 — Policy & Trust Model v2
- Add per-tool risk classification and policy templates by role/phase.
- Add signed allowlists and server provenance/attestation checks.
- Add organization-wide kill switch + per-server emergency disable controls.

### Epic F4 — Contract & Adapter Framework
- Add versioned schema contracts for MCP inputs/outputs.
- Add compatibility checks for server/tool contract drift.
- Add adapter plugins to normalize heterogeneous MCP tool payloads.

### Epic F5 — Platform UI & Ops Controls
- Add full MCP admin console: registry, policy editing, rollout rings, and audit history.
- Add run-inspection views (invocation traces, retries, policy decisions, failures).
- Add guided remediation UX for auth/config/contract errors.

### Epic F6 — Security, Compliance & Data Governance
- Add hardened secret lifecycle management and strict redaction controls.
- Add command/path allowlist enforcement and execution isolation policies.
- Add auditable data-handling controls for external MCP responses.

### Epic F7 — SRE, Observability & Release Engineering
- Add end-to-end tracing and SLOs for MCP-backed workflows.
- Add alerting on error budgets, latency, and policy-deny anomalies.
- Add canary rollout/rollback automation and resilience test suite (fault injection/chaos).

## Dependency Order (Recommended)
1. F1 (runtime foundations)
2. F3 (trust/policy hardening) in parallel with late F1
3. F4 (contracts/adapters)
4. F2 (cross-phase orchestration)
5. F5 (platform UI/ops)
6. F6 + F7 (hardening and productionization)

## Suggested Future Sprinting (After MVP)
- **Sprint F-1:** F1 baseline (HTTP/SSE transport + runtime controls)
- **Sprint F-2:** F3 baseline (trust model v2 + kill switches)
- **Sprint F-3:** F4 baseline (versioned contracts + adapter framework)
- **Sprint F-4:** F2 Phase B1/B2 pilot integration
- **Sprint F-5:** F2 Phase C pilot integration + F5 admin console v1
- **Sprint F-6:** F6/F7 hardening, SLOs, canary rollout readiness

## Full Integration Readiness Gates
1. **Security Gate:** policy bypass rate = 0; redaction tests pass; allowlist enforcement verified.
2. **Reliability Gate:** defined SLOs met for latency/success under load.
3. **Operability Gate:** alerts, runbooks, rollback controls tested in drills.
4. **Product Gate:** cross-phase flows validated with approval-gate invariants preserved.

## Out-of-Scope Until Full Integration Starts
- Auto-installing arbitrary MCP servers from public registries.
- Ungated cross-phase MCP writes without explicit policy and contract controls.

---

## 8) Discovery MCP Enablement Checklist (Execution-Ready)

Use this checklist to promote tools from gated to active status safely.

## Tier 1 (Default-On in MVP Pilot)

### `plan_search`
- **Enable Flag:** `mcp_integration.tools.plan_search=true`
- **Required Tests:** request/response contract test, timeout test, malformed-input test.
- **Success Metric:** >=95% successful plan responses within configured timeout.
- **Rollback Trigger:** repeated protocol/timeouts crossing error budget for 2 consecutive windows.

### `find_jobs`
- **Enable Flag:** `mcp_integration.tools.find_jobs=true`
- **Required Tests:** schema validation, dedup compatibility test, stale/empty result handling.
- **Success Metric:** stable ingestion with no schema-break incidents and no approval-gate bypass.
- **Rollback Trigger:** ingestion contract break or duplicate explosion above baseline threshold.

### `verify_jobs`
- **Enable Flag:** `mcp_integration.tools.verify_jobs=true`
- **Required Tests:** authoritative date mapping test, closed/invalid URL handling, fallback-mode behavior.
- **Success Metric:** measurable lift in high-confidence freshness attribution vs native-only baseline.
- **Rollback Trigger:** freshness fields missing/corrupt beyond tolerated threshold.

## Tier 2 (Promote After Tier 1 Stability)

### `expand_boards`
- **Enable Flag:** `mcp_integration.tools.expand_boards=true`
- **Required Tests:** board expansion contract test, pagination/limit handling, dedup merge test.
- **Success Metric:** net increase in valid fresh postings without error-budget breach.
- **Rollback Trigger:** large-volume malformed payloads or DB write amplification anomalies.

### `list_sources`
- **Enable Flag:** `mcp_integration.tools.list_sources=true`
- **Required Tests:** source metadata schema test, cache/read path test.
- **Success Metric:** stable source inventory visibility in UI/API.
- **Rollback Trigger:** metadata instability causing policy/render failures.

### `catalog_boards`
- **Enable Flag:** `mcp_integration.tools.catalog_boards=true`
- **Required Tests:** offset/page contract tests, bounds/filters validation.
- **Success Metric:** repeatable board retrieval with bounded latency.
- **Rollback Trigger:** unbounded pagination errors or repeated partial-response corruption.

### `scan_site`
- **Enable Flag:** `mcp_integration.tools.scan_site=true`
- **Required Tests:** domain restriction test, ATS extraction contract test, invalid-site handling.
- **Success Metric:** consistent ATS resolution on sampled company domains.
- **Rollback Trigger:** off-domain traversal or high false-positive ATS identification rate.

### `expand_career_page`
- **Enable Flag:** `mcp_integration.tools.expand_career_page=true`
- **Required Tests:** listing/detail extraction tests, date extraction tests, JS-thin-page handling.
- **Success Metric:** incremental coverage from non-ATS career pages with acceptable precision.
- **Rollback Trigger:** noisy extraction causing high false positives in discovery results.

### `vendor_search`
- **Enable Flag:** `mcp_integration.tools.vendor_search=true`
- **Required Tests:** result schema test, dedup compatibility, source attribution test.
- **Success Metric:** faster coverage gain for supported vendor indexes.
- **Rollback Trigger:** systemic relevance degradation or unmanageable duplicate clusters.

### `refine_search`
- **Enable Flag:** `mcp_integration.tools.refine_search=true`
- **Required Tests:** directive handling tests (`broaden|narrow|more_recent`), safe-parameter bounds.
- **Success Metric:** improved second-pass hit rate for low-yield searches.
- **Rollback Trigger:** query drift reducing precision/recall beyond baseline tolerance.

### `discover_wellfound`
- **Enable Flag:** `mcp_integration.tools.discover_wellfound=true`
- **Required Tests:** URL extraction test, verification handoff test, rate-limit behavior test.
- **Success Metric:** additional valid postings from Wellfound path after verification.
- **Rollback Trigger:** persistent host throttling with low net validated yield.

## Tier 3 (Operator Opt-In Only)

### `deep_sweep`
- **Enable Flag:** `mcp_integration.tools.deep_sweep=true`
- **Required Tests:** long-run stability test, cancellation safety test, resource-usage guard tests.
- **Success Metric:** controlled exhaustive runs within runtime/network budgets.
- **Rollback Trigger:** sustained resource pressure or runaway execution incidents.

### `sweep_results`
- **Enable Flag:** `mcp_integration.tools.sweep_results=true`
- **Required Tests:** cursor progression test, partial/final state handling, superseded-result handling.
- **Success Metric:** reliable progress reporting and resumable pagination.
- **Rollback Trigger:** cursor corruption or inconsistent status transitions.

### `cancel_sweep`
- **Enable Flag:** `mcp_integration.tools.cancel_sweep=true`
- **Required Tests:** idempotent cancel test, post-cancel no-new-work verification.
- **Success Metric:** deterministic operator stop control for long-running jobs.
- **Rollback Trigger:** cancellation failing to halt active sweep activity.

### `discover_hacker_news`
- **Enable Flag:** `mcp_integration.tools.discover_hacker_news=true`
- **Required Tests:** board-link validation test, source-age handling, noise-filter test.
- **Success Metric:** net-new valid board discoveries with acceptable validation ratio.
- **Rollback Trigger:** high invalid-link ratio causing operational overhead.

### `discover_bluesky`
- **Enable Flag:** `mcp_integration.tools.discover_bluesky=true`
- **Required Tests:** feed parsing test, board-link extraction test, attribution test.
- **Success Metric:** net-new validated boards from curated feeds.
- **Rollback Trigger:** low signal-to-noise and frequent ingestion rejects.

## Optional (Non-Blocking for Harness Ingestion)

### `render_report`
- **Enable Flag:** `mcp_integration.tools.render_report=true`
- **Required Tests:** local output-path safety test, partial-report policy test.
- **Success Metric:** usable local report generation without affecting harness DB/UI ingestion.
- **Rollback Trigger:** filesystem policy violations or user confusion with duplicate reporting surfaces.
