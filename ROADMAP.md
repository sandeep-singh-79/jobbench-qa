# Roadmap & Planned Next Steps

---

## 1. Budget & Token Management (**Implemented**)

The following budget and token controls are now active in `config/config.yaml`, `src/llm_router.py`, `src/state_db.py`, `src/web/`, and the Web Dashboard:
- **Provider Pricing Table (`budget.pricing_per_1m_usd`):** Calculates estimated USD cost per LLM call (`cost_usd`) and stores it in `data/state.db`.
- **Daily, Monthly & Per-Job Caps (`daily_usd_cap`, `monthly_usd_cap`, `max_tokens_per_job`):** Checked by `LLMRouter` before dispatching any call.
- **Soft Downgrade (`soft_downgrade_pct: 0.80`):** Automatically downgrades `worker`/`escalate` calls to `budget.downgrade_model` (`9router/ag/gemini-3.8-flash`) once daily or monthly spend reaches 80% of cap.
- **Hard Stop (`hard_stop_at_cap: true`):** Blocks further LLM calls cleanly (`BudgetExceededError` / HTTP `429`) at 100% cap while deterministic `sync` and `prefill` remain usable at 0 LLM cost.
- **Dashboard & Config Controls:** Live Daily/Monthly USD spend bars in **Tab 0** and editable budget inputs in **Tab 5**.

---

## 2. Future Enhancements (Next)

- **Web UI Per-Stage Model Dropdowns:** Allow changing `steps.<stage>.primary` directly in **Tab 5** without editing YAML.
- **Live OpenRouter / Provider Balance Polling:** Fetch remaining credit balance from provider billing APIs where supported.
- **Semantic Archive Search (`SQLite FTS5` / `sqlite-vec`):** Index 200+ past applications and interview prep notes inside `data/state.db` if the archive grows large.
