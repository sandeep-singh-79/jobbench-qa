---
name: portal-autofill
description: Populate career portal form fields and attach staged .docx resumes via ego-lite browser Spaces, always pausing before final Submit for human review.
allowed-tools: Bash(python -m src.cli prefill:*)
---

# Portal Autofill Helper (Phase C2)

Pre-populate application forms using `ego-lite` isolated browser Spaces and local staged `.docx` files, stopping strictly before final submission.

## Workflow
1. **Check Readiness:** Verify staged `.docx` CV and Cover Letter exist for the selected `job_id` and that `allow_submit` remains `false`.
2. **Launch Local Prefill:** Run `python -m src.cli prefill --job-id <id>`.
3. **Authenticate Locally if Needed:** Rely on the existing `ego-lite` macOS Space session first; if expired, `ego_lite.py` uses local-only `.env` or `config/credentials.local.yaml` without exposing passwords to LLMs or logs.
4. **Pause Before Submit:** Fill candidate contact fields, upload the tailored CV/cover letter `.docx`, capture prefill status (`prefilled_awaiting_submit`), and hand control back to the user to review and click `Submit` manually.

## Tool Permissions & Forbidden Actions
- **Allowed:** `ego-lite` form field population and `.docx` attachment from `staging/` via `python -m src.cli prefill`.
- **Forbidden:**
  - **Hard-blocked from clicking final `Submit` / `Send Application` buttons** (`allow_submit: false`).
  - Never access or write to Google Drive or Google Sheets.
  - Never modify CV content during prefill.
  - Never print, log, or send portal credentials to any LLM.
