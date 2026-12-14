# Roadmap & Planned Next Steps

This file tracks planned enhancements beyond the core v0.1.0 pipeline.

---

## 1. Budget & Token Management (Planned)

The system already logs per-call `input_tokens`, `output_tokens`, `step`, `tier` (`worker` vs. `advisor`), `provider`, `model`, and `fallback_used` into `data/state.db` (`token_telemetry` table) and enforces per-step `max_tokens` caps in `config/config.yaml`.

Planned additions:
- **Provider Pricing Table (`config/config.yaml`):**
  - Store `input_cost_per_1m` and `output_cost_per_1m` per provider/model (with `0.0` for local/free routes).
  - Compute estimated USD cost per call and per job in `StateDB`.
- **Daily / Monthly & Per-Job Spend Caps:**
  - `budget.daily_usd_cap`, `budget.monthly_usd_cap`, and `budget.max_tokens_per_job`.
  - Pre-flight check inside `LLMRouter.complete()` before sending requests.
- **Budget-Aware Auto-Downgrade:**
  - At configurable soft threshold (e.g., `80%` of daily cap), automatically downgrade `worker` steps (`discover`, `generate`, `review`) from Sonnet-class models to fast Flash/Mini models and suppress optional `frontier-advisor` escalations unless explicitly approved.
  - At `100%` hard cap, block non-essential LLM calls cleanly with a clear UI/CLI prompt (while deterministic `sync` and `prefill` continue to run at 0 LLM cost).
- **Dashboard & Config UI Controls:**
  - Add a **Daily / Monthly Budget & Cost Breakdown** card in **Tab 0 (`Dashboard & Today`)**.
  - Add a **Per-Stage Model & Budget Policy** editor in **Tab 5 (`Config & Permissions`)**.

---

## 2. Per-Stage Model Optimization (Available Now in `config.yaml`, UI Picker Planned)

- Today, `config/config.yaml` already supports independent `primary`, `fallback_chain`, and `max_tokens` overrides under `steps:` (`discover`, `generate`, `review`, `escalate`).
- `sync` and `prefill` execute deterministically in Python (`gdrive`/`gsheets`/`ego-browser`) and consume **0 LLM tokens**.
- **Planned UI Enhancement:** Expose per-stage model dropdowns in **Tab 5 (`Config & Permissions`)** so you can swap `discover` (e.g., Flash/Mini) vs. `generate`/`review` (Sonnet) vs. `escalate` (Opus) without editing YAML.
