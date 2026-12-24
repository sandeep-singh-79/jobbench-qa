# MCP Discovery Pilot Runbook (Sprint 4 Hardening)

This runbook covers operational rollback, pilot KPIs, and hardening checks for MCP-backed Phase A discovery.

## 1) Native-Only Rollback Procedure (Incident Response)

Use this when MCP discovery causes elevated failures, policy blocks, or payload contract breaks.

1. Edit [config/config.yaml](/Users/sandeep/Projects/hermes-job-ops/config/config.yaml):
   - Set `mcp_integration.enabled: false`
   - Keep `mcp_servers` entries unchanged (for later recovery)
2. Restart the app/runtime:
   - `python -m src.cli ui` (or restart the active process)
3. Validate fallback health:
   - `POST /api/jobs/discover` should return `"discovery_source": "native"`
   - No `fail_closed` blocking errors should appear for discovery runs
4. Keep MCP telemetry for root-cause analysis:
   - filter events by `mcp_call`, `mcp_policy_block`, `mcp_server_test`

### Emergency fast-toggle (config snippet)

```yaml
mcp_integration:
  enabled: false
  mode: best_effort
  server_id: briansjobsearch
  preferred_tool: find_jobs
  allowed_portals: [direct_ats]
  tier1_enabled: true
  tier2_enabled: true
  tier3_enabled: false
```

## 2) Pilot KPIs (Signoff Gate)

Success KPIs:
- MCP discovery success ratio (status=`ok`) **>= 95%**
- p95 end-to-end `/api/jobs/discover` wall time **< 2500 ms**
- Native rollback path always available (`mcp_integration.enabled=false`)
- Tier enforcement:
  - Tier 1 enabled
  - Tier 2 enabled for pilot
  - Tier 3 opt-in only (`tier3_enabled=false`)

Failure KPIs (rollback triggers):
- MCP success ratio < 95% for two consecutive windows
- Contract errors (`protocol_error`) > 5% of MCP discovery calls
- Any approval-gate bypass regression
- `fail_closed` blocking discovery in routine operations without active incident approval

## 3) Hardening Test Matrix

Run:

```bash
.venv/bin/pytest -q tests/test_config.py tests/test_web_api.py
```

Key coverage includes:
- `best_effort` and `fail_closed` behavior
- MCP disabled native regression
- policy-block handling
- tier gates (Tier 2 disabled/enabled)
- standard MCP `content[].text` JSON contract parsing
- multi-job persistence and response accounting
- reliability baseline gate (`test_discover_mcp_reliability_baseline`)

## 4) Tier Promotion Status

- Tier 1: enabled (default)
- Tier 2: promoted for pilot (enabled by default)
- Tier 3: remains opt-in (disabled by default)
