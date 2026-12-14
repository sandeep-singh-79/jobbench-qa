---
name: gdrive-tracker-sync
description: Upload Red-Team-approved staging/ artifacts to job_applications/<YYYY-MM-DD>/<Company_Name>/ and perform targeted row syncs to Tracker and Reports sheets.
allowed-tools: Read Bash(python -m src.cli sync:*) Bash(gdrive:*) Bash(gsheets:*)
---

# Google Drive & Sheets Sync (Phase C1)

Sync approved application packages to Google Drive and update `Job Application Tracker - 2026` and `QA Leadership Job Reports - 2026` using targeted row operations only.

## Workflow
1. **Verify Approval & Gate:** Confirm the job has user approval and passed `recruiter-redteam-review` (`>= 7.0`) in `data/state.db`.
2. **Drive Hierarchy Upload:** Ensure `job_applications/<YYYY-MM-DD>/<Company_Name>/` exists (resolving root folder by configured ID env var or exact-title lookup) and upload the tailored CV and Cover Letter `.docx` files.
3. **Targeted Sheets Updates:**
   - Append or update only the targeted row in `Job Application Tracker - 2026` (`Job Applications!B22:I200`) with exact 8-column schema (`Job Title`, `Company`, `Location / Details`, `Portal`, `Application Status`, `Date Logged / Applied`, `Review Summary & Fit`, `Action Items`).
   - When syncing `QA Leadership Job Reports - 2026`, update only the targeted rows in `Tracker Sync`, the active date tab (`Report Template` 9-column schema), and `Dashboard` roll-up counts.
4. **Return Links:** Record Drive folder/file URLs in `data/state.db` and display concise links.

## Tool Permissions & Forbidden Actions
- **Allowed:** Read approved `staging/` artifacts; `gdrive` folder/file upload; targeted `gsheets` row append/update; `python -m src.cli sync`.
- **Forbidden:**
  - Never delete, rebuild, or alter existing Dashboard charts unless explicitly instructed by the user.
  - Never edit or overwrite the Master CV template in Drive.
  - Never run web scraping or browser autofill.
  - Never dump entire spreadsheet tables into chat output.
