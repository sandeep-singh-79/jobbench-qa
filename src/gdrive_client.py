"""Google Drive and Google Sheets adapter (dual ID + exact-title resolution, targeted row ops)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from src.config import AppConfig, load_env_dict
from src.permissions import assert_permitted
from src.state_db import today_date_str


class GoogleDriveClient:
    """Thin adapter around gdrive / gsheets CLIs with safe --dry-run simulation."""

    def __init__(self, cfg: AppConfig, dry_run: bool | None = None, env_path: Path | None = None) -> None:
        self.cfg = cfg
        self.dry_run = cfg.app.dry_run if dry_run is None else dry_run
        self.env = load_env_dict(env_path)

    def _run_cli(self, cmd: list[str]) -> str:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise RuntimeError(f"Command failed ({' '.join(cmd)}): {proc.stderr.strip() or proc.stdout.strip()}")
        return proc.stdout

    def resolve_file_id(self, env_var: str, exact_title: str) -> str | None:
        """Resolve Drive/Sheet ID by configured env var first, then exact-title lookup."""
        from_env = self.env.get(env_var, "").strip()
        if from_env:
            return from_env
        if self.dry_run:
            return f"dryrun-{exact_title.lower().replace(' ', '-')}"
        try:
            out = self._run_cli(["gdrive", "readonly", "search", "--name-exact", exact_title, "--json"])
            items = json.loads(out)
            if isinstance(items, list) and items:
                return str(items[0]["id"])
        except (RuntimeError, json.JSONDecodeError, KeyError):
            return None
        return None

    def fetch_existing_tracker_rows(self) -> list[dict[str, str]]:
        """Read-only lookup of Job Application Tracker - 2026 for duplicate checks."""
        assert_permitted("job-discovery-triage", "gsheets_read")
        if self.dry_run:
            return []
        sheet_id = self.resolve_file_id(
            self.cfg.google_drive.tracker_sheet_id_env,
            self.cfg.google_drive.tracker_sheet_title,
        )
        if not sheet_id:
            return []
        try:
            out = self._run_cli(
                ["gsheets", "readonly", "read", sheet_id, self.cfg.google_drive.tracker_append_range, "--json"]
            )
            rows = json.loads(out)
            if not rows or len(rows) < 2:
                return []
            headers = rows[0]
            results: list[dict[str, str]] = []
            for row in rows[1:]:
                if not any(str(c).strip() for c in row):
                    continue
                item = {str(headers[i]): str(row[i]) if i < len(row) else "" for i in range(len(headers))}
                results.append(item)
            return results
        except (RuntimeError, json.JSONDecodeError, KeyError):
            return []

    def ensure_folder(self, parent_id: str, name: str) -> str:
        assert_permitted("gdrive-tracker-sync", "gdrive_write")
        if self.dry_run:
            return f"dryrun-folder-{name}"
        out = self._run_cli(["gdrive", "readonly", "ls", parent_id, "--json"])
        items = json.loads(out)
        for item in items:
            if item.get("name") == name and item.get("mimeType") == "application/vnd.google-apps.folder":
                return str(item["id"])
        created = self._run_cli(["gdrive", "mutate", "mkdir", name, "--parent", parent_id, "--json"])
        data = json.loads(created)
        return str(data["id"])

    def upload_application_artifacts(
        self,
        company_folder_name: str,
        cv_path: Path,
        cover_letter_path: Path,
        date_str: str | None = None,
    ) -> dict[str, str]:
        """Upload staged CV & Cover Letter to job_applications/<YYYY-MM-DD>/<Company_Name>/."""
        assert_permitted("gdrive-tracker-sync", "gdrive_write")
        date_folder = date_str or today_date_str()
        if self.dry_run:
            base = f"https://drive.google.com/drive/folders/dryrun-{date_folder}-{company_folder_name}"
            return {
                "folder_url": base,
                "cv_url": f"https://docs.google.com/document/d/dryrun-{cv_path.stem}",
                "cover_letter_url": f"https://docs.google.com/document/d/dryrun-{cover_letter_path.stem}",
            }

        root_id = self.resolve_file_id(
            self.cfg.google_drive.applications_folder_id_env,
            self.cfg.google_drive.applications_folder_title,
        )
        if not root_id:
            raise RuntimeError("Could not resolve job_applications root folder ID in Google Drive.")

        date_id = self.ensure_folder(root_id, date_folder)
        comp_id = self.ensure_folder(date_id, company_folder_name)

        cv_res = json.loads(self._run_cli(["gdrive", "mutate", "upload", str(cv_path), "--parent", comp_id, "--json"]))
        cl_res = json.loads(self._run_cli(["gdrive", "mutate", "upload", str(cover_letter_path), "--parent", comp_id, "--json"]))
        return {
            "folder_url": f"https://drive.google.com/drive/folders/{comp_id}",
            "cv_url": cv_res.get("webViewLink", f"https://drive.google.com/file/d/{cv_res.get('id', '')}/view"),
            "cover_letter_url": cl_res.get("webViewLink", f"https://drive.google.com/file/d/{cl_res.get('id', '')}/view"),
        }

    def sync_tracker_row(self, job: dict[str, Any], drive_folder_path: str) -> dict[str, Any]:
        """Targeted row append on Job Application Tracker - 2026 (never touches charts)."""
        assert_permitted("gdrive-tracker-sync", "gsheets_write_targeted")
        if not self.cfg.google_drive.preserve_dashboard_charts:
            raise RuntimeError("preserve_dashboard_charts invariant must remain True.")

        row_values = [
            str(job.get("title", "")),
            str(job.get("company", "")),
            f"{job.get('location', '')} ({job.get('work_mode', '')})".strip(),
            f"{job.get('portal', '')} ({job.get('url', '')})".strip(),
            "Ready to Apply" if job.get("status") in ("ready_to_sync", "synced") else str(job.get("status", "Ready to Apply")),
            today_date_str(),
            f"Fit {job.get('fit_score', 0)}/10 | {drive_folder_path}",
            "Submit application with staged tailored CV & Cover Letter.",
        ]

        if self.dry_run:
            return {
                "synced": True,
                "dry_run": True,
                "tracker_sheet": self.cfg.google_drive.tracker_sheet_title,
                "range": self.cfg.google_drive.tracker_append_range,
                "row": row_values,
            }

        sheet_id = self.resolve_file_id(
            self.cfg.google_drive.tracker_sheet_id_env,
            self.cfg.google_drive.tracker_sheet_title,
        )
        if not sheet_id:
            raise RuntimeError("Could not resolve Job Application Tracker - 2026 spreadsheet ID.")

        escaped = "|".join(v.replace(",", "\\,") for v in row_values)
        self._run_cli(["gsheets", "mutate", "append", sheet_id, self.cfg.google_drive.tracker_append_range, escaped])
        return {
            "synced": True,
            "dry_run": False,
            "tracker_sheet_id": sheet_id,
            "range": self.cfg.google_drive.tracker_append_range,
            "row": row_values,
        }
