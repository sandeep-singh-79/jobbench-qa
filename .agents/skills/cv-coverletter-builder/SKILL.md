---
name: cv-coverletter-builder
description: Build tailored .docx CVs and cover letters strictly inside staging/ using reuse-first role archetypes, Master CV facts, and zero-contamination linting.
allowed-tools: Read Write(staging/**) Bash(python -m src.cli generate:*) Bash(gdrive readonly:*)
---

# CV & Cover Letter Studio (Phase B1)

Generate or revise tailored `.docx` resumes and cover letters inside `staging/<YYYY-MM-DD>/<Company_Name>/` for user-approved roles.

## Workflow
1. **Reuse-First Archetype Lookup:** Inspect `job_applications/` (read-only) for the closest role archetype (`Test Architect / QA Modernization`, `QA Delivery Lead / Manager`, `AI & Quality Intelligence Architect`, `Senior / Principal SDET`, `Mobile/API QA Lead`), falling back to the Master CV `.docx`.
2. **Generate Staged Artifacts:** Run `python -m src.cli generate --job-id <id>` (or `--notes <Recruiter_Audit_Notes.md>` during Loop 2 revision).
3. **Preserve `.docx` Formatting:** A4 page size, 1-inch margins, Calibri 11pt typography, pipe-delimited single-line contact header, uniform section headings, and clean bullet formatting.
4. **Factual & Anti-Contamination Discipline:**
   - Ground every company, date, title, metric, and tool strictly in the Master CV.
   - Eliminate all banned AI clichés (`results-driven`, `dynamic`, `passionate about`, `tapestry`, `testament to`, `synergy`, `delve`).
   - Confirm zero leftover company names, job IDs, or stale dates from cloned archetypes.

## Tool Permissions & Forbidden Actions
- **Allowed:** Read-only Master CV and `job_applications/` archetype search; writing `.docx` and audit files strictly inside `staging/`; running `python -m src.cli generate`.
- **Forbidden:**
  - Never scrape the web or call external job portals.
  - Never upload files to Google Drive or edit Google Sheets.
  - Never launch browser autofill or interact with application forms.
  - Never write tailored files outside `staging/`.
