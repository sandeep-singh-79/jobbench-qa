"""Google Drive and Google Sheets adapter (Drive-native fetch, upload, Tracker & Reports sync)."""

from __future__ import annotations

import json
import mimetypes
import re
import subprocess
import tempfile
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

from src.config import (
    AppConfig,
    ensure_within_dir,
    load_env_dict,
    resolve_google_backend,
    resolve_path,
)
from src.google_oauth import get_google_access_token
from src.permissions import assert_permitted
from src.state_db import _extract_date_iso, today_date_str

DRIVE_API_BASE = "https://www.googleapis.com/drive/v3"
DRIVE_UPLOAD_BASE = "https://www.googleapis.com/upload/drive/v3"
SHEETS_API_BASE = "https://sheets.googleapis.com/v4/spreadsheets"


def format_report_tab_name(date_str: str | None = None) -> str:
    """Format YYYY-MM-DD as 'Dec 14, 2026' matching QA Leadership Job Reports tabs."""
    target = date_str or today_date_str()
    dt = datetime.strptime(target, "%Y-%m-%d")
    return f"{dt.strftime('%b')} {dt.day}, {dt.year}"


def sanitize_sheet_cell(value: Any) -> str:
    """Prevent spreadsheet formula injection on untrusted scraped job fields."""
    text = str(value).replace("\r", " ").replace("\n", " ").strip()
    if text.startswith(("=", "+", "-", "@", "\t")):
        return "'" + text
    return text


class GoogleDriveClient:
    """Thin adapter around gdrive / gsheets CLIs with Drive-native fetch & safe --dry-run."""

    def __init__(self, cfg: AppConfig, dry_run: bool | None = None, env_path: Path | None = None) -> None:
        self.cfg = cfg
        self.dry_run = cfg.app.dry_run if dry_run is None else dry_run
        self.env = load_env_dict(env_path)
        self._http_client: httpx.Client | None = None

    def _run_cli(self, cmd: list[str]) -> str:
        backoff_seconds = (3.0, 6.0, 12.0)
        for attempt in range(len(backoff_seconds) + 1):
            proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
            if proc.returncode == 0:
                return proc.stdout
            err_msg = proc.stderr.strip() or proc.stdout.strip()
            is_rate_limit = any(
                tok in err_msg for tok in ("rateLimitExceeded", "RATE_LIMIT_EXCEEDED", "Quota exceeded", "Too Many Requests")
            )
            if is_rate_limit and attempt < len(backoff_seconds):
                time.sleep(backoff_seconds[attempt])
                continue
            raise RuntimeError(f"Command failed ({' '.join(cmd)}): {err_msg}")
        raise RuntimeError(f"Command failed ({' '.join(cmd)})")

    def _use_api_backend(self) -> bool:
        """Select direct Drive/Sheets REST API vs CLI (respecting test _run_cli monkeypatches)."""
        if getattr(self.cfg.google_drive, "backend", "auto") == "api":
            return True
        if getattr(type(self), "_run_cli", None) is not _DEFAULT_RUN_CLI:
            return False
        return resolve_google_backend(self.cfg) == "api"

    def _api_request(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: Any | None = None,
        content: bytes | None = None,
        headers: dict[str, str] | None = None,
        timeout: float = 30.0,
    ) -> httpx.Response:
        """Execute an authenticated Google REST API request with 401 refresh and 429/5xx retry."""
        backoff_seconds = (3.0, 6.0, 12.0)
        refreshed = False
        token = get_google_access_token(self.cfg)

        if self._http_client is None:
            self._http_client = httpx.Client(timeout=max(timeout, 60.0))
        for attempt in range(len(backoff_seconds) + 1):
            req_headers = {"Authorization": f"Bearer {token}", **(headers or {})}
            resp = self._http_client.request(
                method,
                url,
                params=params,
                json=json_body,
                content=content,
                headers=req_headers,
            )
            if resp.status_code == 401 and not refreshed:
                refreshed = True
                token = get_google_access_token(self.cfg, force_refresh=True)
                continue
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < len(backoff_seconds):
                time.sleep(backoff_seconds[attempt])
                continue
            if resp.status_code >= 400:
                raise RuntimeError(f"Google API {method} {url} failed (HTTP {resp.status_code}): {resp.text[:400]}")
            return resp
        raise RuntimeError(f"Google API {method} {url} failed after retries.")

    @staticmethod
    def _escape_drive_q(value: str) -> str:
        return value.replace("\\", "\\\\").replace("'", "\\'")

    def _get_file_info(self, file_id: str) -> dict[str, Any]:
        if self._use_api_backend():
            resp = self._api_request(
                "GET",
                f"{DRIVE_API_BASE}/files/{quote(file_id, safe='')}",
                params={"fields": "id,name,modifiedTime,mimeType,size,webViewLink"},
            )
            data = resp.json()
            return data if isinstance(data, dict) else {}
        return json.loads(self._run_cli(["gdrive", "readonly", "info", file_id, "--json"]))

    def _download_file(self, file_id: str, out_path: Path, mime_type: str = "") -> None:
        if self._use_api_backend():
            if mime_type == "application/vnd.google-apps.document":
                export_mime = (
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                    if out_path.suffix.lower() == ".docx"
                    else "text/plain"
                )
                resp = self._api_request(
                    "GET",
                    f"{DRIVE_API_BASE}/files/{quote(file_id, safe='')}/export",
                    params={"mimeType": export_mime},
                    timeout=60.0,
                )
            else:
                resp = self._api_request(
                    "GET",
                    f"{DRIVE_API_BASE}/files/{quote(file_id, safe='')}",
                    params={"alt": "media"},
                    timeout=60.0,
                )
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_bytes(resp.content)
            return
        if mime_type == "application/vnd.google-apps.document":
            fmt = (
                "docx"
                if out_path.suffix.lower() == ".docx"
                else ("md" if out_path.suffix.lower() == ".md" else "txt")
            )
            out_path.parent.mkdir(parents=True, exist_ok=True)
            self._run_cli(["gdrive", "readonly", "export", file_id, str(out_path), "--format", fmt])
            return
        self._run_cli(["gdrive", "readonly", "download", file_id, "--out", str(out_path)])

    def resolve_file_id(self, env_var: str, exact_title: str) -> str | None:
        """Resolve Drive/Sheet ID by configured env var first, then exact-title lookup."""
        from_env = self.env.get(env_var, "").strip()
        if from_env:
            return from_env
        if self.dry_run:
            return f"dryrun-{exact_title.lower().replace(' ', '-')}"
        try:
            if self._use_api_backend():
                q = f"name = '{self._escape_drive_q(exact_title)}' and trashed = false"
                resp = self._api_request(
                    "GET",
                    f"{DRIVE_API_BASE}/files",
                    params={"q": q, "fields": "files(id,name,mimeType)", "pageSize": 1},
                )
                files = resp.json().get("files", [])
                if isinstance(files, list) and files:
                    return str(files[0]["id"])
                return None
            out = self._run_cli(["gdrive", "readonly", "search", "--name-exact", exact_title, "--json"])
            items = json.loads(out)
            if isinstance(items, list) and items:
                return str(items[0]["id"])
        except (RuntimeError, json.JSONDecodeError, KeyError):
            return None
        return None

    def _fetch_drive_file_cached(
        self,
        env_var: str,
        exact_title: str,
        cache_filename: str,
    ) -> Path | None:
        """Download Drive file to local cache only if missing or modifiedTime changed."""
        if self.dry_run or not self.cfg.google_drive.drive_native:
            return None
        file_id = self.resolve_file_id(env_var, exact_title)
        if not file_id:
            return None

        cache_dir = resolve_path(self.cfg.google_drive.drive_cache_dir)
        cache_dir.mkdir(parents=True, exist_ok=True)
        target_path = cache_dir / cache_filename
        meta_path = cache_dir / f"{cache_filename}.meta.json"

        try:
            info = self._get_file_info(file_id)
            remote_mtime = str(info.get("modifiedTime", ""))
            if target_path.exists() and meta_path.exists():
                cached_meta = json.loads(meta_path.read_text(encoding="utf-8"))
                if cached_meta.get("id") == file_id and cached_meta.get("modifiedTime") == remote_mtime:
                    return target_path

            self._download_file(file_id, target_path, mime_type=str(info.get("mimeType", "")))
            meta_path.write_text(
                json.dumps({"id": file_id, "modifiedTime": remote_mtime, "name": info.get("name", exact_title)}),
                encoding="utf-8",
            )
            return target_path
        except (RuntimeError, json.JSONDecodeError, OSError):
            return target_path if target_path.exists() else None

    def fetch_master_cv(self) -> Path:
        """Resolve Master CV from Google Drive when drive_native=True, with local fallback."""
        assert_permitted("cv-coverletter-builder", "master_cv_read")
        cached = self._fetch_drive_file_cached(
            self.cfg.google_drive.master_cv_id_env,
            self.cfg.google_drive.master_cv_title,
            "master_cv_drive.docx",
        )
        if cached is not None and cached.exists():
            return cached
        return resolve_path(self.cfg.candidate.master_cv_local_fallback)

    def fetch_master_prompt(self) -> str | None:
        """Fetch Daily_Job_Application_Master_Prompt.md from Drive when drive_native=True."""
        assert_permitted("job-discovery-triage", "gdrive_read")
        cached = self._fetch_drive_file_cached(
            self.cfg.google_drive.master_prompt_id_env,
            self.cfg.google_drive.master_prompt_title,
            "Daily_Job_Application_Master_Prompt.md",
        )
        if cached is not None and cached.exists():
            return cached.read_text(encoding="utf-8", errors="ignore")
        return None

    def _read_sheet_rows(self, sheet_id: str, cell_range: str) -> list[list[str]]:
        try:
            if self._use_api_backend():
                resp = self._api_request(
                    "GET",
                    f"{SHEETS_API_BASE}/{quote(sheet_id, safe='')}/values/{quote(cell_range, safe='')}",
                    params={"valueRenderOption": "FORMATTED_VALUE"},
                )
                rows = resp.json().get("values", [])
                return rows if isinstance(rows, list) else []
            out = self._run_cli(["gsheets", "readonly", "read", sheet_id, cell_range, "--json"])
            rows = json.loads(out)
            return rows if isinstance(rows, list) else []
        except (RuntimeError, json.JSONDecodeError):
            return []

    def _list_sheets_meta(self, sheet_id: str) -> list[dict[str, Any]]:
        if self._use_api_backend():
            resp = self._api_request(
                "GET",
                f"{SHEETS_API_BASE}/{quote(sheet_id, safe='')}",
                params={"fields": "sheets.properties(sheetId,title)"},
            )
            sheets = resp.json().get("sheets", [])
            out: list[dict[str, Any]] = []
            for s in sheets:
                if isinstance(s, dict) and isinstance(s.get("properties"), dict):
                    p = s["properties"]
                    out.append({"id": p.get("sheetId"), "title": p.get("title", "")})
            return out
        sheets_meta = json.loads(self._run_cli(["gsheets", "readonly", "list-sheets", sheet_id, "--json"]))
        return [s for s in sheets_meta if isinstance(s, dict)] if isinstance(sheets_meta, list) else []

    def _add_sheet_tab(self, sheet_id: str, tab_name: str) -> None:
        if self._use_api_backend():
            self._api_request(
                "POST",
                f"{SHEETS_API_BASE}/{quote(sheet_id, safe='')}:batchUpdate",
                json_body={"requests": [{"addSheet": {"properties": {"title": tab_name}}}]},
            )
            return
        self._run_cli(["gsheets", "mutate", "add-sheet", sheet_id, "--title", tab_name])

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
        rows = self._read_sheet_rows(sheet_id, self.cfg.google_drive.tracker_append_range)
        if len(rows) < 2:
            return []
        headers = rows[0]
        results: list[dict[str, str]] = []
        for row in rows[1:]:
            if not any(str(c).strip() for c in row):
                continue
            results.append({str(headers[i]): str(row[i]) if i < len(row) else "" for i in range(len(headers))})
        return results

    def fetch_daily_report_rows(self) -> list[dict[str, str]]:
        """Read-only lookup of all daily tabs in QA Leadership Job Reports - 2026."""
        assert_permitted("job-discovery-triage", "gsheets_read")
        if self.dry_run:
            return []
        reports_id = self.resolve_file_id(
            self.cfg.google_drive.reports_sheet_id_env,
            self.cfg.google_drive.reports_sheet_title,
        )
        if not reports_id:
            return []
        try:
            sheets_meta = self._list_sheets_meta(reports_id)
        except (RuntimeError, json.JSONDecodeError):
            return []

        skip_tabs = {
            self.cfg.google_drive.reports_dashboard_tab,
            self.cfg.google_drive.reports_template_tab,
            self.cfg.google_drive.reports_sync_tab,
        }
        collected: list[dict[str, str]] = []
        for s in sheets_meta:
            if not isinstance(s, dict):
                continue
            tab_title = str(s.get("title", ""))
            if not tab_title or tab_title in skip_tabs:
                continue
            rows = self._read_sheet_rows(reports_id, f"'{tab_title}'!A1:I200")
            if len(rows) < 2:
                continue
            headers = rows[0]
            for row in rows[1:]:
                if not any(str(c).strip() for c in row):
                    continue
                item = {str(headers[i]): str(row[i]) if i < len(row) else "" for i in range(len(headers))}
                item["_tab"] = tab_title
                collected.append(item)
        return collected

    def _ls_folder(self, folder_id: str) -> list[dict[str, Any]]:
        """List files/folders inside a Drive folder."""
        if self._use_api_backend():
            items: list[dict[str, Any]] = []
            page_token = ""
            q = f"'{self._escape_drive_q(folder_id)}' in parents and trashed = false"
            while True:
                params: dict[str, Any] = {
                    "q": q,
                    "fields": "nextPageToken,files(id,name,mimeType,size,modifiedTime,webViewLink)",
                    "pageSize": 200,
                }
                if page_token:
                    params["pageToken"] = page_token
                data = self._api_request("GET", f"{DRIVE_API_BASE}/files", params=params).json()
                for entry in data.get("files", []) or []:
                    if isinstance(entry, dict):
                        items.append(entry)
                page_token = str(data.get("nextPageToken", "") or "")
                if not page_token:
                    break
            return items
        out = self._run_cli(["gdrive", "readonly", "ls", folder_id, "--json"])
        items = json.loads(out)
        return [i for i in items if isinstance(i, dict)] if isinstance(items, list) else []

    @staticmethod
    def _match_company_folder(company: str, folders: list[dict[str, Any]]) -> dict[str, Any] | None:
        base = re.sub(r"\(.*?\)", "", company or "").strip()
        stop_words = {"gmbh", "inc", "llc", "ltd", "corp", "limited", "pvt", "international", "services"}
        tokens = [t for t in re.split(r"[^a-z0-9]+", base.lower()) if t and t not in stop_words]
        compact_target = "".join(tokens) or re.sub(r"[^a-z0-9]+", "", base.lower())
        if not compact_target:
            return None

        best: tuple[int, dict[str, Any]] | None = None
        for f in folders:
            fname = str(f.get("name", ""))
            f_tokens = [t for t in re.split(r"[^a-z0-9]+", fname.lower()) if t and t not in stop_words]
            compact_f = "".join(f_tokens) or re.sub(r"[^a-z0-9]+", "", fname.lower())
            if not compact_f:
                continue
            score = 0
            if compact_f == compact_target:
                score = 100
            elif compact_f in compact_target or compact_target in compact_f:
                score = 80
            elif tokens and f_tokens and tokens[0] == f_tokens[0]:
                score = 60
            if score > 0 and (best is None or score > best[0]):
                best = (score, f)
        return best[1] if best else None

    def index_staged_folders(self) -> tuple[list[tuple[str, list[dict[str, Any]]]], list[dict[str, Any]]]:
        """List date subfolders and top-level company folders under Drive job_applications/ once."""
        assert_permitted("job-discovery-triage", "gdrive_read")
        if self.dry_run:
            return [], []
        root_id = self.resolve_file_id(
            self.cfg.google_drive.applications_folder_id_env,
            self.cfg.google_drive.applications_folder_title,
        )
        if not root_id:
            return [], []

        folder_type = "application/vnd.google-apps.folder"
        root_items = self._ls_folder(root_id)
        root_folders = [i for i in root_items if i.get("mimeType") == folder_type]
        date_dirs = sorted(
            [f for f in root_folders if re.match(r"^\d{4}-\d{2}-\d{2}$", str(f.get("name", "")))],
            key=lambda x: str(x.get("name", "")),
            reverse=True,
        )
        date_index: list[tuple[str, list[dict[str, Any]]]] = []
        for df in date_dirs:
            sub = [i for i in self._ls_folder(str(df["id"])) if i.get("mimeType") == folder_type]
            date_index.append((str(df.get("name", "")), sub))
        top_company_folders = [f for f in root_folders if not re.match(r"^\d{4}-\d{2}-\d{2}$", str(f.get("name", "")))]
        return date_index, top_company_folders

    @classmethod
    def match_staged_folder(
        cls,
        company: str,
        target_date: str,
        date_index: list[tuple[str, list[dict[str, Any]]]],
        root_folders: list[dict[str, Any]],
    ) -> tuple[str, dict[str, Any]] | None:
        """Match a job company against an indexed Drive folder hierarchy (target_date first)."""
        prioritized = [entry for entry in date_index if entry[0] == target_date]
        others = [entry for entry in date_index if entry[0] != target_date]
        for date_name, sub_folders in [*prioritized, *others]:
            matched = cls._match_company_folder(company, sub_folders)
            if matched is not None:
                return date_name, matched
        matched_root = cls._match_company_folder(company, root_folders)
        if matched_root is not None:
            return target_date, matched_root
        return None

    def _download_company_folder_artifacts(
        self,
        company_folder: dict[str, Any],
        target_date: str,
        folder_slug: str,
        staging_root: Path,
        *,
        skip_if_local_exists: bool = False,
    ) -> dict[str, Any] | None:
        """Download CV, Cover Letter .docx, and Recruiter_Audit_Notes.md from one matched Drive folder."""
        folder_type = "application/vnd.google-apps.folder"
        comp_id = str(company_folder["id"])
        comp_folder_name = Path(str(company_folder.get("name", folder_slug))).name
        if comp_folder_name in ("", ".", ".."):
            comp_folder_name = folder_slug
        dest_dir = ensure_within_dir(staging_root / target_date / comp_folder_name, staging_root)
        dest_dir.mkdir(parents=True, exist_ok=True)

        if skip_if_local_exists:
            existing_docx = sorted(dest_dir.glob("*.docx"))
            ex_cv = next((p for p in existing_docx if "cover" not in p.name.lower() and "letter" not in p.name.lower()), None)
            ex_cl = next((p for p in existing_docx if "cover" in p.name.lower() or "letter" in p.name.lower()), None)
            if ex_cv and ex_cl:
                ex_audit = dest_dir / "Recruiter_Audit_Notes.md"
                return {
                    "cv_path": str(ex_cv),
                    "cover_letter_path": str(ex_cl),
                    "audit_notes_path": str(ex_audit) if ex_audit.exists() else "",
                    "drive_folder_url": f"https://drive.google.com/drive/folders/{comp_id}",
                    "downloaded_files": [],
                }

        files = self._ls_folder(comp_id)
        cv_local: Path | None = None
        cl_local: Path | None = None
        audit_local: Path | None = None
        downloaded: list[str] = []

        for item in files:
            if item.get("mimeType") == folder_type:
                continue
            safe_name = Path(str(item.get("name", ""))).name
            if not safe_name:
                continue
            lower = safe_name.lower()
            if not (lower.endswith(".docx") or lower == "recruiter_audit_notes.md"):
                continue
            out_path = ensure_within_dir(dest_dir / safe_name, staging_root)
            self._download_file(str(item["id"]), out_path, mime_type=str(item.get("mimeType", "")))
            downloaded.append(safe_name)
            if lower.endswith(".docx"):
                if "cover" in lower or "letter" in lower:
                    cl_local = out_path
                elif cv_local is None:
                    cv_local = out_path
            elif lower == "recruiter_audit_notes.md":
                audit_local = out_path

        if cv_local is None and cl_local is None:
            return None

        return {
            "cv_path": str(cv_local) if cv_local else "",
            "cover_letter_path": str(cl_local) if cl_local else "",
            "audit_notes_path": str(audit_local) if audit_local else "",
            "drive_folder_url": f"https://drive.google.com/drive/folders/{comp_id}",
            "downloaded_files": downloaded,
        }

    def fetch_staged_artifacts_for_job(self, job: dict[str, Any], staging_root: Path) -> dict[str, Any] | None:
        """Download existing CV/Cover Letter .docx from Drive job_applications/ into staging/ for auditing."""
        assert_permitted("job-discovery-triage", "gdrive_read")
        company = str(job.get("company", "") or "")
        target_date = (
            str(job.get("discovery_date") or "").strip()
            or _extract_date_iso(str(job.get("posted_date", "") or ""))
            or today_date_str()
        )
        folder_slug = re.sub(r"[^A-Za-z0-9]+", "_", re.sub(r"\(.*?\)", "", company).strip()).strip("_") or "Company"

        if self.dry_run:
            # In dry-run/tests, reuse existing staging docx files if present
            local_dir = ensure_within_dir(staging_root / target_date / folder_slug, staging_root)
            local_dir.mkdir(parents=True, exist_ok=True)
            docx_files = sorted(local_dir.glob("*.docx"))
            cv_f = next((p for p in docx_files if "cover" not in p.name.lower()), None)
            cl_f = next((p for p in docx_files if "cover" in p.name.lower()), None)
            if cv_f and cl_f:
                return {
                    "cv_path": str(cv_f),
                    "cover_letter_path": str(cl_f),
                    "audit_notes_path": str(local_dir / "Recruiter_Audit_Notes.md")
                    if (local_dir / "Recruiter_Audit_Notes.md").exists()
                    else "",
                    "drive_folder_url": f"https://drive.google.com/drive/folders/dryrun-{target_date}-{folder_slug}",
                    "downloaded_files": [cv_f.name, cl_f.name],
                }
            return None

        root_id = self.resolve_file_id(
            self.cfg.google_drive.applications_folder_id_env,
            self.cfg.google_drive.applications_folder_title,
        )
        if not root_id:
            return None

        root_items = self._ls_folder(root_id)
        folder_type = "application/vnd.google-apps.folder"
        root_folders = [i for i in root_items if i.get("mimeType") == folder_type]

        company_folder: dict[str, Any] | None = None
        # Check target_date folder first, then fallback to other recent date folders or top-level company folders
        date_folders = [f for f in root_folders if f.get("name") == target_date]
        other_date_folders = sorted(
            [f for f in root_folders if re.match(r"^\d{4}-\d{2}-\d{2}$", str(f.get("name", ""))) and f.get("name") != target_date],
            key=lambda x: str(x.get("name", "")),
            reverse=True,
        )[:4]
        for df in [*date_folders, *other_date_folders]:
            sub_folders = [i for i in self._ls_folder(str(df["id"])) if i.get("mimeType") == folder_type]
            matched = self._match_company_folder(company, sub_folders)
            if matched is not None:
                company_folder = matched
                target_date = str(df.get("name", target_date))
                break

        if company_folder is None:
            company_folder = self._match_company_folder(company, root_folders)

        if company_folder is None:
            return None

        return self._download_company_folder_artifacts(
            company_folder=company_folder,
            target_date=target_date,
            folder_slug=folder_slug,
            staging_root=staging_root,
            skip_if_local_exists=False,
        )

    def ensure_folder(self, parent_id: str, name: str) -> str:
        assert_permitted("gdrive-tracker-sync", "gdrive_write")
        if self.dry_run:
            return f"dryrun-folder-{name}"
        items = self._ls_folder(parent_id)
        for item in items:
            if item.get("name") == name and item.get("mimeType") == "application/vnd.google-apps.folder":
                return str(item["id"])
        if self._use_api_backend():
            data = self._api_request(
                "POST",
                f"{DRIVE_API_BASE}/files",
                params={"fields": "id,name,mimeType"},
                json_body={
                    "name": name,
                    "parents": [parent_id],
                    "mimeType": "application/vnd.google-apps.folder",
                },
            ).json()
            if data.get("id"):
                return str(data["id"])
            raise RuntimeError(f"Google Drive API did not return ID for created folder '{name}'.")
        cmd = ["gdrive", "mutate", "mkdir", name, "--parent", parent_id, "--json"]
        created = self._run_cli(cmd)
        data = self._parse_cli_json(created, cmd)
        if data.get("id"):
            return str(data["id"])
        for item in self._ls_folder(parent_id):
            if item.get("name") == name and item.get("mimeType") == "application/vnd.google-apps.folder" and item.get("id"):
                return str(item["id"])
        raise RuntimeError(f"Folder '{name}' could not be resolved after mkdir.")

    def upload_application_artifacts(
        self,
        company_folder_name: str,
        cv_path: Path,
        cover_letter_path: Path,
        audit_notes_path: Path | None = None,
        date_str: str | None = None,
    ) -> dict[str, str]:
        """Upload staged CV, Cover Letter, and optional Audit Notes to job_applications/<YYYY-MM-DD>/<Company>/."""
        assert_permitted("gdrive-tracker-sync", "gdrive_write")
        date_folder = date_str or today_date_str()
        if self.dry_run:
            base = f"https://drive.google.com/drive/folders/dryrun-{date_folder}-{company_folder_name}"
            return {
                "folder_url": base,
                "cv_url": f"https://docs.google.com/document/d/dryrun-{cv_path.stem}",
                "cover_letter_url": f"https://docs.google.com/document/d/dryrun-{cover_letter_path.stem}",
                "audit_notes_url": f"https://drive.google.com/file/d/dryrun-audit-{company_folder_name}" if audit_notes_path else "",
            }

        root_id = self.resolve_file_id(
            self.cfg.google_drive.applications_folder_id_env,
            self.cfg.google_drive.applications_folder_title,
        )
        if not root_id:
            raise RuntimeError("Could not resolve job_applications root folder ID in Google Drive.")

        date_id = self.ensure_folder(root_id, date_folder)
        comp_id = self.ensure_folder(date_id, company_folder_name)
        existing_by_name = {
            str(item.get("name", "")): item
            for item in self._ls_folder(comp_id)
            if item.get("mimeType") != "application/vnd.google-apps.folder"
        }

        cv_url = self._upload_or_update_file(comp_id, existing_by_name, cv_path)
        cl_url = self._upload_or_update_file(comp_id, existing_by_name, cover_letter_path)
        audit_url = ""
        if audit_notes_path and audit_notes_path.exists():
            audit_url = self._upload_or_update_file(comp_id, existing_by_name, audit_notes_path)
        return {
            "folder_url": f"https://drive.google.com/drive/folders/{comp_id}",
            "cv_url": cv_url,
            "cover_letter_url": cl_url,
            "audit_notes_url": audit_url,
        }

    def _parse_cli_json(self, out: str, cmd: list[str]) -> dict[str, Any]:
        """Parse CLI JSON output, tolerating leading/human status text after exit 0."""
        text = out.strip()
        if not text:
            return {}
        try:
            parsed = json.loads(text)
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            idx = text.find("{")
            if idx != -1:
                try:
                    parsed, _ = json.JSONDecoder().raw_decode(text, idx)
                    return parsed if isinstance(parsed, dict) else {}
                except json.JSONDecodeError:
                    pass
            return {}

    def _upload_or_update_file(
        self,
        comp_id: str,
        existing_by_name: dict[str, dict[str, Any]],
        local_path: Path,
    ) -> str:
        """Upload a file to Drive, reuse it when identical size already exists, or update in place."""
        existing = existing_by_name.get(local_path.name)
        mime_type = mimetypes.guess_type(local_path.name)[0] or "application/octet-stream"
        if existing and existing.get("id"):
            file_id = str(existing["id"])
            if str(existing.get("size", "")) == str(local_path.stat().st_size):
                return str(existing.get("webViewLink", f"https://drive.google.com/file/d/{file_id}/view"))
            if self._use_api_backend():
                res = self._api_request(
                    "PATCH",
                    f"{DRIVE_UPLOAD_BASE}/files/{quote(file_id, safe='')}",
                    params={"uploadType": "media", "fields": "id,webViewLink"},
                    content=local_path.read_bytes(),
                    headers={"Content-Type": mime_type},
                    timeout=60.0,
                ).json()
                return str(res.get("webViewLink", f"https://drive.google.com/file/d/{res.get('id', file_id)}/view"))
            cmd = ["gdrive", "mutate", "update", file_id, str(local_path), "--json"]
            res = self._parse_cli_json(self._run_cli(cmd), cmd)
            return str(res.get("webViewLink", f"https://drive.google.com/file/d/{res.get('id', file_id)}/view"))

        if self._use_api_backend():
            boundary = f"hermes_{uuid.uuid4().hex}"
            meta_bytes = json.dumps({"name": local_path.name, "parents": [comp_id]}).encode("utf-8")
            file_bytes = local_path.read_bytes()
            body = (
                f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n".encode()
                + meta_bytes
                + f"\r\n--{boundary}\r\nContent-Type: {mime_type}\r\n\r\n".encode()
                + file_bytes
                + f"\r\n--{boundary}--\r\n".encode()
            )
            res = self._api_request(
                "POST",
                f"{DRIVE_UPLOAD_BASE}/files",
                params={"uploadType": "multipart", "fields": "id,webViewLink"},
                content=body,
                headers={"Content-Type": f"multipart/related; boundary={boundary}"},
                timeout=60.0,
            ).json()
            return str(res.get("webViewLink", f"https://drive.google.com/file/d/{res.get('id', '')}/view"))

        cmd = ["gdrive", "mutate", "upload", str(local_path), "--parent", comp_id, "--json"]
        res = self._parse_cli_json(self._run_cli(cmd), cmd)
        if res.get("webViewLink") or res.get("id"):
            return str(res.get("webViewLink", f"https://drive.google.com/file/d/{res.get('id', '')}/view"))

        # Some gdrive CLI versions print plain text on upload even with --json; resolve uploaded file by name.
        for item in self._ls_folder(comp_id):
            if item.get("name") == local_path.name and item.get("id"):
                fid = str(item["id"])
                return str(item.get("webViewLink", f"https://drive.google.com/file/d/{fid}/view"))
        return ""

    @staticmethod
    def _build_tracker_row(job: dict[str, Any], drive_folder_path: str) -> list[str]:
        status_map = {
            "ready_to_sync": "Ready to Apply",
            "synced": "Ready to Apply",
            "prefilled_awaiting_submit": "Ready to Apply",
            "applied": "Applied",
            "hold": "Decision Pending",
            "discarded": "Discarded",
        }
        raw_status = str(job.get("status", "ready_to_sync"))
        app_status = status_map.get(raw_status, raw_status)
        applied_iso = _extract_date_iso(str(job.get("applied_date") or ""))
        row_date = applied_iso if app_status == "Applied" and applied_iso else today_date_str()
        return [
            sanitize_sheet_cell(job.get("title", "")),
            sanitize_sheet_cell(job.get("company", "")),
            sanitize_sheet_cell(f"{job.get('location', '')} ({job.get('work_mode', '')})"),
            sanitize_sheet_cell(f"{job.get('portal', '')} ({job.get('url', '')})"),
            sanitize_sheet_cell(app_status),
            format_report_tab_name(row_date),
            sanitize_sheet_cell(f"Fit {job.get('fit_score', 0)}/10 | {drive_folder_path}"),
            "Submit application with tailored CV & Cover Letter." if app_status != "Applied" else "Application submitted; monitor for screening callback.",
        ]

    def _batch_sheet_ops(self, sheet_id: str, ops: list[dict[str, Any]]) -> None:
        """Execute strict JSON batch write/append operations via Sheets REST API or CLI."""
        if not ops:
            return
        if self._use_api_backend():
            write_ops = [op for op in ops if op.get("op") == "write"]
            append_ops = [op for op in ops if op.get("op") == "append"]
            if write_ops:
                self._api_request(
                    "POST",
                    f"{SHEETS_API_BASE}/{quote(sheet_id, safe='')}/values:batchUpdate",
                    json_body={
                        "valueInputOption": "USER_ENTERED",
                        "data": [{"range": op["range"], "values": op["data"]} for op in write_ops],
                    },
                )
            for op in append_ops:
                self._api_request(
                    "POST",
                    f"{SHEETS_API_BASE}/{quote(sheet_id, safe='')}/values/{quote(str(op['range']), safe='')}:append",
                    params={"valueInputOption": "USER_ENTERED", "insertDataOption": "INSERT_ROWS"},
                    json_body={"values": op["data"]},
                )
            return
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tmp:
            json.dump(ops, tmp)
            tmp_path = Path(tmp.name)
        try:
            self._run_cli(["gsheets", "mutate", "batch", sheet_id, "-f", str(tmp_path)])
        finally:
            tmp_path.unlink(missing_ok=True)

    def _batch_sheet_op(self, sheet_id: str, op: str, cell_range: str, row_values: list[str]) -> None:
        """Execute strict JSON batch write/append (avoids comma/pipe escaping issues)."""
        self._batch_sheet_ops(sheet_id, [{"op": op, "range": cell_range, "data": [row_values]}])

    @staticmethod
    def _extract_req_id(text: str) -> str:
        m = re.search(r"\breq(?:uest)?(?:\s*id)?\s*[:#-]?\s*([a-z0-9-]+)", text, flags=re.IGNORECASE)
        return m.group(1).lower() if m else ""

    @staticmethod
    def _strip_sheet_parens(text: str) -> str:
        stripped = re.sub(r"\s*\([^)]*\)", "", text or "")
        return re.sub(r"\s+", " ", stripped).strip().lower()

    @classmethod
    def _sheet_rows_match(cls, existing_a: str, existing_b: str, target_a: str, target_b: str) -> bool:
        ea, eb = existing_a.strip().lower(), existing_b.strip().lower()
        ta, tb = target_a.strip().lower(), target_b.strip().lower()
        if not (ea and eb and ta and tb):
            return False
        if ea == ta and eb == tb:
            return True
        if cls._strip_sheet_parens(ea) != cls._strip_sheet_parens(ta):
            return False
        if cls._strip_sheet_parens(eb) != cls._strip_sheet_parens(tb):
            return False
        req_existing = cls._extract_req_id(f"{existing_a} {existing_b}")
        req_target = cls._extract_req_id(f"{target_a} {target_b}")
        return not (req_existing and req_target and req_existing != req_target)

    def _find_matching_sheet_row(
        self,
        existing_rows: list[list[str]],
        header_row_num: int,
        match_col_indices: tuple[int, int],
        target_a: str,
        target_b: str,
    ) -> tuple[int, list[str]] | None:
        """Return 1-based (row_num, row_cells) for exact or parenthetical-normalized match."""
        idx_a, idx_b = match_col_indices
        ta, tb = target_a.strip().lower(), target_b.strip().lower()
        fuzzy_hit: tuple[int, list[str]] | None = None
        for row_num, row in enumerate(existing_rows[1:], start=header_row_num + 1):
            col_a = str(row[idx_a]) if len(row) > idx_a else ""
            col_b = str(row[idx_b]) if len(row) > idx_b else ""
            if col_a.strip().lower() == ta and col_b.strip().lower() == tb:
                return row_num, row
            if fuzzy_hit is None and self._sheet_rows_match(col_a, col_b, target_a, target_b):
                fuzzy_hit = (row_num, row)
        return fuzzy_hit

    def _upsert_sheet_row(
        self,
        sheet_id: str,
        tab_name: str,
        start_col: str,
        end_col: str,
        header_row_num: int,
        match_col_indices: tuple[int, int],
        row_values: list[str],
    ) -> str:
        """Update existing matching row in place or append cleanly (never overwrites unrelated columns)."""
        read_range = f"'{tab_name}'!{start_col}{header_row_num}:{end_col}1000"
        existing = self._read_sheet_rows(sheet_id, read_range)
        idx_a, idx_b = match_col_indices
        match = self._find_matching_sheet_row(
            existing,
            header_row_num,
            match_col_indices,
            row_values[idx_a],
            row_values[idx_b],
        )
        if match is not None:
            row_num, matched_row = match
            # Existing rows hold hand-written notes and dates: change the status cell only,
            # and stamp the date when the row newly becomes Applied.
            status_idx, date_idx = 4, 5
            old_status = str(matched_row[status_idx]).strip() if len(matched_row) > status_idx else ""
            new_status = row_values[status_idx]
            if old_status.lower() == new_status.lower():
                return f"unchanged:'{tab_name}'!{start_col}{row_num}"
            cells = [(status_idx, new_status)]
            if new_status == "Applied":
                cells.append((date_idx, row_values[date_idx]))
            for idx, value in cells:
                cell = f"'{tab_name}'!{chr(ord(start_col) + idx)}{row_num}"
                self._batch_sheet_op(sheet_id, "write", cell, [value])
            return f"updated:'{tab_name}'!{chr(ord(start_col) + status_idx)}{row_num}"

        append_range = f"'{tab_name}'!{start_col}{header_row_num}:{end_col}1000"
        self._batch_sheet_op(sheet_id, "append", append_range, row_values)
        return f"appended:{append_range}"

    def sync_tracker_row(self, job: dict[str, Any], drive_folder_path: str) -> dict[str, Any]:
        """Targeted row upsert on Job Application Tracker - 2026 (never touches charts)."""
        assert_permitted("gdrive-tracker-sync", "gsheets_write_targeted")
        if not self.cfg.google_drive.preserve_dashboard_charts:
            raise RuntimeError("preserve_dashboard_charts invariant must remain True.")

        row_values = self._build_tracker_row(job, drive_folder_path)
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

        action = self._upsert_sheet_row(
            sheet_id=sheet_id,
            tab_name=self.cfg.google_drive.tracker_tab,
            start_col="B",
            end_col="I",
            header_row_num=22,
            match_col_indices=(0, 1),
            row_values=row_values,
        )
        return {
            "synced": True,
            "dry_run": False,
            "tracker_sheet_id": sheet_id,
            "action": action,
            "row": row_values,
        }

    def log_daily_report_rows_batch(
        self,
        jobs: list[dict[str, Any]],
        note: str = "",
        tab_date: str | None = None,
    ) -> dict[str, Any]:
        """Upsert multiple surfaced/active jobs into today's Daily Report tab in ONE batch CLI call."""
        assert_permitted("gdrive-tracker-sync", "gsheets_write_targeted")
        if not self.cfg.google_drive.preserve_dashboard_charts:
            raise RuntimeError("preserve_dashboard_charts invariant must remain True.")
        if not jobs:
            return {"synced": True, "dry_run": self.dry_run, "daily_tab": "", "actions": [], "daily_rows": []}

        tab_name = format_report_tab_name(tab_date or today_date_str())
        summary_suffix = f" | {note}" if note else ""
        prepared: list[list[str]] = [
            [
                sanitize_sheet_cell(job.get("company", "")),
                sanitize_sheet_cell(job.get("title", "")),
                sanitize_sheet_cell(f"{job.get('location', '')} ({job.get('work_mode', '')})"),
                sanitize_sheet_cell(job.get("portal", "")),
                sanitize_sheet_cell(job.get("salary", "Undisclosed")),
                sanitize_sheet_cell(job.get("posted_date", today_date_str())),
                sanitize_sheet_cell(job.get("url", "")),
                sanitize_sheet_cell(
                    f"{job.get('verification_status', 'Active')} — Fit {job.get('fit_score', 0)}/10{summary_suffix}"
                ),
            ]
            for job in jobs
        ]

        if self.dry_run:
            return {
                "synced": True,
                "dry_run": True,
                "reports_sheet": self.cfg.google_drive.reports_sheet_title,
                "daily_tab": tab_name,
                "daily_row": prepared[0],
                "daily_rows": prepared,
                "actions": [f"dryrun:{tab_name}" for _ in prepared],
            }

        reports_id = self.resolve_file_id(
            self.cfg.google_drive.reports_sheet_id_env,
            self.cfg.google_drive.reports_sheet_title,
        )
        if not reports_id:
            raise RuntimeError("Could not resolve QA Leadership Job Reports - 2026 spreadsheet ID.")

        sheets_meta = self._list_sheets_meta(reports_id)
        titles = {s.get("title") for s in sheets_meta if isinstance(s, dict)}
        if tab_name not in titles:
            self._add_sheet_tab(reports_id, tab_name)
            tmpl_headers = self._read_sheet_rows(reports_id, f"'{self.cfg.google_drive.reports_template_tab}'!A1:I1")
            if tmpl_headers:
                self._batch_sheet_op(reports_id, "write", f"'{tab_name}'!A1:I1", tmpl_headers[0])

        existing_daily = self._read_sheet_rows(reports_id, f"'{tab_name}'!A1:H200")
        next_row = max(2, len(existing_daily) + 1)
        ops: list[dict[str, Any]] = []
        actions: list[str] = []
        for cols_ah in prepared:
            match = self._find_matching_sheet_row(existing_daily, 1, (0, 1), cols_ah[0], cols_ah[1])
            if match is not None:
                # Already logged today: keep the row as it is (status comes from the col I formula).
                actions.append(f"kept:'{tab_name}'!A{match[0]}:H{match[0]}")
            else:
                formula_row = next_row
                next_row += 1
                while len(existing_daily) < formula_row - 1:
                    existing_daily.append([])
                existing_daily.append(list(cols_ah))
                rng = f"'{tab_name}'!A{formula_row}:I{formula_row}"
                lookup_formula = (
                    f'=IF(A{formula_row}="", "", '
                    f"IFERROR(INDEX(FILTER('Tracker Sync'!$E$2:$E$200, ('Tracker Sync'!$A$2:$A$200=B{formula_row})*('Tracker Sync'!$B$2:$B$200=A{formula_row})), 1), "
                    f"IFERROR(INDEX(FILTER('Tracker Sync'!$E$2:$E$200, 'Tracker Sync'!$B$2:$B$200=A{formula_row}), 1), \"Not Applied\")))"
                )
                ops.append({"op": "write", "range": rng, "data": [[*cols_ah, lookup_formula]]})
                actions.append(f"appended:{rng}")

        self._batch_sheet_ops(reports_id, ops)
        return {
            "synced": True,
            "dry_run": False,
            "reports_sheet_id": reports_id,
            "daily_tab": tab_name,
            "daily_action": actions[-1] if actions else "",
            "actions": actions,
        }

    def log_daily_report_row(
        self,
        job: dict[str, Any],
        note: str = "",
        tab_date: str | None = None,
    ) -> dict[str, Any]:
        """Upsert a single surfaced or active job into today's Daily Report tab (A:I)."""
        return self.log_daily_report_rows_batch([job], note=note, tab_date=tab_date)

    def sync_reports_workbook(self, job: dict[str, Any], drive_folder_path: str) -> dict[str, Any]:
        """Targeted sync to QA Leadership Job Reports - 2026 (Tracker Sync + Daily Report tab)."""
        assert_permitted("gdrive-tracker-sync", "gsheets_write_targeted")
        if not self.cfg.google_drive.preserve_dashboard_charts:
            raise RuntimeError("preserve_dashboard_charts invariant must remain True.")

        tracker_row = self._build_tracker_row(job, drive_folder_path)
        if self.dry_run:
            daily_res = self.log_daily_report_row(job, note=drive_folder_path)
            return {
                "synced": True,
                "dry_run": True,
                "reports_sheet": self.cfg.google_drive.reports_sheet_title,
                "tracker_sync_tab": self.cfg.google_drive.reports_sync_tab,
                "daily_tab": daily_res["daily_tab"],
                "tracker_sync_row": tracker_row,
                "daily_row": daily_res["daily_row"],
            }

        reports_id = self.resolve_file_id(
            self.cfg.google_drive.reports_sheet_id_env,
            self.cfg.google_drive.reports_sheet_title,
        )
        if not reports_id:
            raise RuntimeError("Could not resolve QA Leadership Job Reports - 2026 spreadsheet ID.")

        # 1. Mirror into Tracker Sync!A1:H250 (never touches col J notices)
        sync_action = self._upsert_sheet_row(
            sheet_id=reports_id,
            tab_name=self.cfg.google_drive.reports_sync_tab,
            start_col="A",
            end_col="H",
            header_row_num=1,
            match_col_indices=(0, 1),
            row_values=tracker_row,
        )

        # 2. Upsert today's Daily Report tab A:H + live col I formula referencing Tracker Sync
        daily_res = self.log_daily_report_row(job, note=drive_folder_path)

        return {
            "synced": True,
            "dry_run": False,
            "reports_sheet_id": reports_id,
            "tracker_sync_action": sync_action,
            "daily_tab": daily_res["daily_tab"],
            "daily_action": daily_res["daily_action"],
        }


_DEFAULT_RUN_CLI = GoogleDriveClient._run_cli
