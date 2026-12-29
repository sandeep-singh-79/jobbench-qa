"""Tests for Drive-native caching, auto-sync on Phase B2 pass, and QA Leadership Reports sync."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from src.config import EXAMPLE_CONFIG_PATH, REPO_ROOT, load_config
from src.gdrive_client import GoogleDriveClient, format_report_tab_name, sanitize_sheet_cell
from src.llm_router import LLMRouter
from src.pipeline import run_generate, run_pull, run_review, run_sync
from src.state_db import StateDB, today_date_str
from src.web.app import create_app


def test_format_report_tab_name():
    assert format_report_tab_name("2026-12-14") == "Dec 14, 2026"
    assert format_report_tab_name("2026-12-04") == "Dec 4, 2026"


def test_build_tracker_row_applied_unparseable_date_falls_back_to_today():
    row = GoogleDriveClient._build_tracker_row(
        {
            "title": "Principal QA Architect",
            "company": "Crewlia",
            "location": "Remote",
            "work_mode": "Remote",
            "portal": "direct_ats",
            "url": "https://careers.example/jobs/1",
            "status": "applied",
            "applied_date": "TBD",
            "fit_score": 8.8,
        },
        "job_applications/2026-12-18/Crewlia/",
    )
    assert row[5] == format_report_tab_name(today_date_str())


def test_sanitize_sheet_cell_blocks_formula_injection():
    assert sanitize_sheet_cell("=IMPORTXML(\"http://evil\", \"//a\")").startswith("'=")
    assert sanitize_sheet_cell("+1+1").startswith("'+")
    assert sanitize_sheet_cell("-cmd|'/C calc'!A0").startswith("'-")
    assert sanitize_sheet_cell("@SUM(A1:A2)").startswith("'@")
    assert sanitize_sheet_cell("Principal Test Architect") == "Principal Test Architect"


def test_drive_native_fetch_uses_mtime_cache(tmp_path: Path, monkeypatch):
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    cfg.app.dry_run = False
    cfg.google_drive.drive_native = True
    cfg.google_drive.drive_cache_dir = str(tmp_path / "drive_cache")
    monkeypatch.setenv("GDRIVE_MASTER_CV_ID", "drive-cv-123")

    calls: list[list[str]] = []
    sample_cv = REPO_ROOT / "examples" / "sample_master_cv.docx"

    def fake_run_cli(self, cmd: list[str]) -> str:
        calls.append(cmd)
        if cmd[:3] == ["gdrive", "readonly", "info"]:
            return json.dumps({"id": "drive-cv-123", "modifiedTime": "2026-12-14T10:00:00Z", "name": "Master.docx"})
        if cmd[:3] == ["gdrive", "readonly", "download"]:
            out_path = Path(cmd[cmd.index("--out") + 1])
            out_path.write_bytes(sample_cv.read_bytes())
            return "ok"
        return "{}"

    monkeypatch.setattr(GoogleDriveClient, "_run_cli", fake_run_cli)
    client = GoogleDriveClient(cfg, dry_run=False)

    # First fetch downloads from Drive
    p1 = client.fetch_master_cv()
    assert p1.exists()
    assert sum(1 for c in calls if c[:3] == ["gdrive", "readonly", "download"]) == 1

    # Second fetch with identical modifiedTime hits local cache without re-downloading
    p2 = client.fetch_master_cv()
    assert p2 == p1
    assert sum(1 for c in calls if c[:3] == ["gdrive", "readonly", "download"]) == 1


def test_auto_sync_and_reports_workbook_sync(tmp_path: Path, monkeypatch):
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    cfg.app.dry_run = True
    cfg.storage.staging_dir = str(tmp_path / "staging")
    cfg.google_drive.auto_sync_on_pass = True
    cfg.google_drive.sync_reports_workbook = True

    db = StateDB(tmp_path / "state.db")
    router = LLMRouter(cfg, db=db, dry_run=True)
    drive = GoogleDriveClient(cfg, dry_run=True)

    jid, _ = db.upsert_job(
        {
            "company": "DriveNative Corp",
            "title": "Test Architect",
            "portal": "direct_ats",
            "work_mode": "Remote",
            "status": "approved",
            "fit_score": 8.6,
            "jd_text": "Playwright CI/CD OpenTelemetry.",
        }
    )
    run_generate(job_id=jid, cfg=cfg, db=db, router=router, drive=drive)
    rev = run_review(job_id=jid, cfg=cfg, db=db, router=router, drive=drive)
    assert rev["passed"] is True
    assert rev["auto_sync"] is not None
    assert rev["auto_sync"]["tracker"]["synced"] is True
    assert rev["auto_sync"]["reports"]["synced"] is True
    assert rev["auto_sync"]["reports"]["tracker_sync_tab"] == "Tracker Sync"

    job = db.get_job(jid)
    assert job is not None
    assert job["status"] == "synced"
    assert job["tracker_synced"] is True


def test_reports_workbook_batch_writes_live_mode(tmp_path: Path, monkeypatch):
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    cfg.app.dry_run = False
    monkeypatch.setenv("GSHEET_REPORTS_ID", "reports-sheet-xyz")

    executed_cmds: list[list[str]] = []
    batch_payloads: list[object] = []

    def fake_run_cli(self, cmd: list[str]) -> str:
        executed_cmds.append(cmd)
        if cmd[:3] == ["gsheets", "readonly", "list-sheets"]:
            return json.dumps([{"id": 0, "title": "Dashboard"}, {"id": 1, "title": "Tracker Sync"}])
        if cmd[:3] == ["gsheets", "readonly", "read"]:
            if "Tracker Sync" in cmd[4]:
                return json.dumps([["Job Title", "Company", "Location / Details", "Portal", "Application Status", "Date Logged / Applied", "Review Summary & Fit", "Action Items"]])
            if "Report Template" in cmd[4]:
                return json.dumps([["Company Name", "Job Title", "Location / Work Mode", "Source", "Salary Range", "Posting Date", "Direct Application Link", "Key Qualifications & Verification Flags", "Application Status (Live Tracker Sync)"]])
            return json.dumps([["Company Name", "Job Title"]])
        if cmd[:3] == ["gsheets", "mutate", "batch"]:
            payload_file = Path(cmd[cmd.index("-f") + 1])
            batch_payloads.append(json.loads(payload_file.read_text(encoding="utf-8")))
            return "{}"
        return "{}"

    monkeypatch.setattr(GoogleDriveClient, "_run_cli", fake_run_cli)
    client = GoogleDriveClient(cfg, dry_run=False)
    res = client.sync_reports_workbook(
        {
            "title": "Test Architect",
            "company": "Acme Corp",
            "location": "Remote",
            "work_mode": "Remote",
            "portal": "linkedin",
            "url": "https://example.com/job/1",
            "fit_score": 8.5,
            "status": "ready_to_sync",
        },
        "job_applications/2026-12-14/Acme_Corp/",
    )
    assert res["synced"] is True
    assert any(c[:3] == ["gsheets", "mutate", "add-sheet"] for c in executed_cmds)
    assert len(batch_payloads) >= 2
    # Confirm live INDEX/FILTER formula is preserved in Daily tab col I
    daily_write = batch_payloads[-1][0]["data"][0]
    assert "=IF(A2=" in daily_write[-1]
    assert "'Tracker Sync'!$E$2:$E$200" in daily_write[-1]


def test_sync_supports_applied_status(tmp_path: Path):
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    cfg.app.dry_run = True
    cfg.storage.staging_dir = str(tmp_path / "staging")
    db = StateDB(tmp_path / "applied.db")
    router = LLMRouter(cfg, db=db, dry_run=True)
    drive = GoogleDriveClient(cfg, dry_run=True)

    jid, _ = db.upsert_job(
        {"company": "ApplyCorp", "title": "QA Lead", "portal": "linkedin", "status": "approved", "jd_text": "Playwright"}
    )
    run_generate(job_id=jid, cfg=cfg, db=db, router=router, drive=drive)
    run_review(job_id=jid, cfg=cfg, db=db, router=router, drive=drive)
    db.update_job_fields(jid, status="applied")
    sync_res = run_sync(job_id=jid, cfg=cfg, db=db, drive=drive)
    assert sync_res["tracker"]["row"][4] == "Applied"
    assert db.get_job(jid)["status"] == "applied"


def test_pull_from_drive_imports_tracker_and_reports(tmp_path: Path, monkeypatch):
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    cfg.app.dry_run = False
    cfg.storage.db_path = str(tmp_path / "pull.db")
    cfg.google_drive.drive_native = False
    monkeypatch.setenv("GSHEET_TRACKER_ID", "tracker-sheet-pull")
    monkeypatch.setenv("GSHEET_REPORTS_ID", "reports-sheet-pull")

    def fake_run_cli(self, cmd: list[str]) -> str:
        if cmd[:3] == ["gsheets", "readonly", "list-sheets"]:
            return json.dumps([{"id": 0, "title": "Dashboard"}, {"id": 1, "title": "Tracker Sync"}, {"id": 2, "title": "Mar 30, 2026"}])
        if cmd[:3] == ["gsheets", "readonly", "read"] and cmd[3] == "tracker-sheet-pull":
            return json.dumps(
                [
                    ["Job Title", "Company", "Location / Details", "Portal", "Application Status", "Date Logged / Applied", "Review Summary & Fit", "Action Items"],
                    ["Principal QA Architect", "Crewlia", "Remote", "LinkedIn", "Applied", "2026-03-30", "8.8/10 strong", "Follow up"],
                    ["Test Architect", "Deltek", "Gurugram | Hybrid", "Naukri - https://deltek.example/jobs/1", "Decision Pending", "2026-03-29", "7.9/10", "Wait"],
                ]
            )
        if cmd[:3] == ["gsheets", "readonly", "read"] and cmd[3] == "reports-sheet-pull":
            return json.dumps(
                [
                    ["Company Name", "Job Title", "Location / Work Mode", "Source", "Salary Range", "Posting Date", "Direct Application Link", "Key Qualifications", "Application Status"],
                    ["Crewlia", "Principal QA Architect", "Remote", "LinkedIn", "50 LPA", "2026-03-30", "https://crewlia.example/1", "Playwright, CI/CD", "Applied"],
                    ["UntrackedCorp", "Director of QE", "Bengaluru | Hybrid", "Direct", "", "2026-03-30", "https://untracked.example/2", "API & AI testing", "Surfaced"],
                ]
            )
        return "{}"

    monkeypatch.setattr(GoogleDriveClient, "_run_cli", fake_run_cli)
    db = StateDB(tmp_path / "pull.db")
    drive = GoogleDriveClient(cfg, dry_run=False)

    res = run_pull(cfg=cfg, db=db, drive=drive)
    assert res["tracker_rows_read"] == 2
    assert res["report_rows_read"] == 2
    assert res["imported"] == 3

    jobs = db.list_jobs(limit=10)
    by_company = {j["company"]: j for j in jobs}
    assert by_company["Crewlia"]["status"] == "applied"
    assert by_company["Crewlia"]["portal"] == "linkedin"
    assert by_company["Deltek"]["status"] == "hold"
    assert by_company["Deltek"]["portal"] == "naukri"
    assert by_company["UntrackedCorp"]["status"] == "discovered"

    # Re-pulling the same sheets via API updates idempotently without duplicating rows
    cfg_file = tmp_path / "pull_config.yaml"
    cfg_data = cfg.model_dump()
    cfg_file.write_text(json.dumps(cfg_data), encoding="utf-8")
    app = create_app(config_path=cfg_file, dry_run=False, db_path_override=tmp_path / "pull.db")
    client = TestClient(app)
    resp = client.post("/api/sync/pull")
    assert resp.status_code == 200
    body = resp.json()
    assert body["imported"] == 0
    assert body["updated"] >= 2
    assert len(db.list_jobs(limit=10)) == 3


def test_fetch_drive_docs_and_audit_only_review(tmp_path: Path, monkeypatch):
    import shutil

    cfg = load_config(EXAMPLE_CONFIG_PATH)
    cfg.app.dry_run = False
    cfg.storage.staging_dir = str(tmp_path / "staging")
    cfg.google_drive.drive_native = False
    monkeypatch.setenv("GDRIVE_APPLICATIONS_FOLDER_ID", "root-apps-id")

    sample_docx = REPO_ROOT / "examples" / "sample_master_cv.docx"
    downloaded_calls: list[list[str]] = []

    def fake_run_cli(self, cmd: list[str]) -> str:
        if cmd[:3] == ["gdrive", "readonly", "ls"]:
            parent = cmd[3]
            if parent == "root-apps-id":
                return json.dumps(
                    [{"id": "date-14", "name": "2026-12-14", "mimeType": "application/vnd.google-apps.folder"}]
                )
            if parent == "date-14":
                return json.dumps(
                    [{"id": "natwest-dir", "name": "NatWest_Group", "mimeType": "application/vnd.google-apps.folder"}]
                )
            if parent == "natwest-dir":
                return json.dumps(
                    [
                        {"id": "cv-file", "name": "Sandeep_AVP_NatWest.docx", "mimeType": "application/vnd.openxmlformats"},
                        {"id": "cl-file", "name": "Sandeep_Cover_Letter_NatWest.docx", "mimeType": "application/vnd.openxmlformats"},
                    ]
                )
        if cmd[:3] == ["gdrive", "readonly", "download"]:
            downloaded_calls.append(cmd)
            out_path = Path(cmd[cmd.index("--out") + 1])
            out_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(sample_docx, out_path)
            return "{}"
        return "[]"

    monkeypatch.setattr(GoogleDriveClient, "_run_cli", fake_run_cli)
    db = StateDB(tmp_path / "audit_drive.db")
    jid, _ = db.upsert_job(
        {
            "company": "NatWest Group (Req R-00287678)",
            "title": "Quality Automation Specialist (AVP)",
            "posted_date": "2026-12-14",
            "discovery_date": "2026-12-14",
            "status": "ready_to_sync",
            "jd_text": "Playwright, Python, TypeScript, REST API testing, CI/CD.",
        }
    )

    drive = GoogleDriveClient(cfg, dry_run=False)
    router = LLMRouter(cfg, db=db, dry_run=True)
    res = run_review(job_id=jid, cfg=cfg, db=db, router=router, auto_revise=False, drive=drive, audit_only=True)

    assert res["fetched_from_drive"] is True
    assert res["audit_only"] is True
    assert res["auto_sync"] is None
    assert len(downloaded_calls) == 2
    updated = db.get_job(jid)
    assert updated is not None
    assert updated["status"] == "ready_to_sync"
    assert updated["cv_path"].endswith("Sandeep_AVP_NatWest.docx")
    assert updated["cover_letter_path"].endswith("Sandeep_Cover_Letter_NatWest.docx")
    assert "drive.google.com/drive/folders/natwest-dir" in updated["drive_folder_url"]


def test_gdrive_run_cli_retries_rate_limit(tmp_path: Path, monkeypatch) -> None:
    import subprocess

    from src import gdrive_client

    cfg = load_config(Path("config/config.example.yaml"))
    drive = GoogleDriveClient(cfg, dry_run=False)

    attempts = {"count": 0}
    sleeps: list[float] = []

    def fake_run(cmd, capture_output=True, text=True, check=False):
        attempts["count"] += 1
        if attempts["count"] < 3:
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="googleapi: Error 403: ... rateLimitExceeded")
        return subprocess.CompletedProcess(cmd, 0, stdout='[{"id": "ok"}]', stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(gdrive_client.time, "sleep", lambda sec: sleeps.append(sec))

    out = drive._run_cli(["gdrive", "readonly", "ls", "folder-id", "--json"])
    assert out == '[{"id": "ok"}]'
    assert attempts["count"] == 3
    assert sleeps == [3.0, 6.0]


def test_upload_application_artifacts_reuses_identical_and_updates_changed(tmp_path: Path, monkeypatch) -> None:
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    cfg.app.dry_run = False
    monkeypatch.setenv("GDRIVE_APPLICATIONS_FOLDER_ID", "root-apps-id")

    cv_path = tmp_path / "CV_NatWest.docx"
    cl_path = tmp_path / "CL_NatWest.docx"
    cv_path.write_bytes(b"identical-cv")
    cl_path.write_bytes(b"updated-cover-letter")

    cmds: list[list[str]] = []

    def fake_run_cli(self, cmd: list[str]) -> str:
        cmds.append(cmd)
        if cmd[:3] == ["gdrive", "readonly", "ls"]:
            target = cmd[3]
            if target == "root-apps-id":
                return json.dumps([{"id": "date-id", "name": "2026-12-14", "mimeType": "application/vnd.google-apps.folder"}])
            if target == "date-id":
                return json.dumps([{"id": "comp-id", "name": "NatWest_Group", "mimeType": "application/vnd.google-apps.folder"}])
            if target == "comp-id":
                return json.dumps(
                    [
                        {
                            "id": "cv-existing-id",
                            "name": "CV_NatWest.docx",
                            "size": str(len(b"identical-cv")),
                            "mimeType": "application/vnd.openxmlformats",
                            "webViewLink": "https://drive.google.com/file/d/cv-existing-id/view",
                        },
                        {
                            "id": "cl-existing-id",
                            "name": "CL_NatWest.docx",
                            "size": "1",
                            "mimeType": "application/vnd.openxmlformats",
                        },
                    ]
                )
        if cmd[:3] == ["gdrive", "mutate", "update"]:
            return json.dumps({"id": "cl-existing-id", "webViewLink": "https://drive.google.com/file/d/cl-existing-id/view"})
        return "{}"

    monkeypatch.setattr(GoogleDriveClient, "_run_cli", fake_run_cli)
    drive = GoogleDriveClient(cfg, dry_run=False)
    res = drive.upload_application_artifacts("NatWest_Group", cv_path, cl_path, date_str="2026-12-14")

    assert res["cv_url"] == "https://drive.google.com/file/d/cv-existing-id/view"
    assert res["cover_letter_url"] == "https://drive.google.com/file/d/cl-existing-id/view"
    assert not any(c[:3] == ["gdrive", "mutate", "upload"] for c in cmds)
    assert any(c[:4] == ["gdrive", "mutate", "update", "cl-existing-id"] for c in cmds)


def test_sheet_row_matching_ignores_parentheticals_and_guards_reqs(tmp_path: Path, monkeypatch) -> None:
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    cfg.app.dry_run = False
    monkeypatch.setenv("GSHEET_REPORTS_ID", "reports-sheet-match")

    batch_ops: list[dict] = []

    def fake_run_cli(self, cmd: list[str]) -> str:
        if cmd[:3] == ["gsheets", "readonly", "list-sheets"]:
            from src.gdrive_client import format_report_tab_name

            return json.dumps([{"id": 1, "title": "Tracker Sync"}, {"id": 2, "title": format_report_tab_name()}])
        if cmd[:3] == ["gsheets", "readonly", "read"]:
            rng = cmd[4]
            if "Tracker Sync" in rng:
                return json.dumps(
                    [
                        ["Job Title", "Company", "Location", "Portal", "Status", "Date", "Notes", "Action"],
                        [
                            "AVP, Quality Engineering (QE) Automation Architect",
                            "Synchrony (Synchrony International Services)",
                            "Delhi",
                            "Foundit",
                            "Ready to Apply",
                            "Dec 14, 2026",
                            "Notes",
                            "Apply",
                        ],
                        [
                            "Quality Automation Specialist (AVP)",
                            "NatWest Group (National Westminster Bank PLC — Req R-00284531)",
                            "Gurugram",
                            "Direct",
                            "Ready to Apply",
                            "Dec 14, 2026",
                            "Other req",
                            "Apply",
                        ],
                    ]
                )
            return json.dumps(
                [
                    ["Company Name", "Job Title", "Location", "Source", "Salary", "Posted", "Link", "Flags", "Status"],
                    [
                        "Synchrony (Synchrony International Services)",
                        "AVP, Quality Engineering (QE) Automation Architect",
                        "Delhi",
                        "Foundit",
                        "Undisclosed",
                        "2026-12-10",
                        "https://example.com",
                        "Active",
                        "Ready to Apply",
                    ],
                ]
            )
        if cmd[:3] == ["gsheets", "mutate", "batch"]:
            payload_file = Path(cmd[cmd.index("-f") + 1])
            batch_ops.extend(json.loads(payload_file.read_text(encoding="utf-8")))
            return "{}"
        return "{}"

    monkeypatch.setattr(GoogleDriveClient, "_run_cli", fake_run_cli)
    drive = GoogleDriveClient(cfg, dry_run=False)

    # Synchrony with extra "(L11)" in title matches Row 2 cleanly and preserves original labels
    res_sync = drive.sync_reports_workbook(
        {
            "title": "AVP, Quality Engineering (QE) Automation Architect (L11)",
            "company": "Synchrony",
            "location": "Delhi",
            "work_mode": "Delhi",
            "portal": "foundit",
            "url": "https://example.com/sync",
            "fit_score": 8.0,
            "status": "applied",
        },
        "job_applications/2026-12-14/Synchrony/",
    )
    assert res_sync["tracker_sync_action"] == "updated:'Tracker Sync'!E2"
    assert res_sync["daily_action"].startswith("kept:")
    # Only the status cell changes; hand-written title, company, notes and dates stay as they were.
    assert batch_ops[0]["range"] == "'Tracker Sync'!E2"
    assert batch_ops[0]["data"] == [["Applied"]]

    # Distinct Req ID on same base company & title must NOT overwrite existing row
    res_other_req = drive.sync_reports_workbook(
        {
            "title": "Quality Automation Specialist (AVP)",
            "company": "NatWest Group (Req R-00287678)",
            "location": "Gurugram",
            "work_mode": "Gurugram",
            "portal": "direct_ats",
            "url": "https://example.com/nw2",
            "fit_score": 7.5,
            "status": "applied",
        },
        "job_applications/2026-12-14/NatWest_Group/",
    )
    assert res_other_req["tracker_sync_action"].startswith("appended:")


def test_run_generate_uploads_to_drive_when_drive_native_enabled(tmp_path: Path, monkeypatch) -> None:
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    cfg.app.dry_run = True
    cfg.storage.staging_dir = str(tmp_path / "staging")
    cfg.google_drive.drive_native = True

    db = StateDB(tmp_path / "gen_drive.db")
    router = LLMRouter(cfg, db=db, dry_run=True)
    drive = GoogleDriveClient(cfg, dry_run=True)

    jid, _ = db.upsert_job(
        {
            "company": "DriveGenCorp",
            "title": "Test Architect",
            "portal": "direct_ats",
            "work_mode": "Remote",
            "status": "approved",
            "jd_text": "Playwright CI/CD OpenTelemetry.",
        }
    )
    res = run_generate(job_id=jid, cfg=cfg, db=db, router=router, drive=drive)
    assert res["uploads"]["synced"] is True
    assert "DriveGenCorp" in res["uploads"]["folder_url"]
    job = db.get_job(jid)
    assert job is not None
    assert job["status"] == "drafted"
    assert job["tracker_synced"] is False
    assert "DriveGenCorp" in job["drive_folder_url"]
    assert job["drive_cv_url"].startswith("https://")
    assert job["drive_cl_url"].startswith("https://")

    # Transient Drive outage preserves local staging artifacts and reports deferred upload
    def boom(*args, **kwargs):
        raise RuntimeError("temporary drive error")

    monkeypatch.setattr(drive, "upload_application_artifacts", boom)
    res_deferred = run_generate(job_id=jid, cfg=cfg, db=db, router=router, drive=drive, force=True)
    assert Path(res_deferred["cv_path"]).exists()
    assert res_deferred["uploads"]["synced"] is False
    assert "temporary drive error" in res_deferred["uploads"]["error"]


def test_upload_resolves_when_cli_returns_non_json(tmp_path: Path, monkeypatch) -> None:
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    cfg.app.dry_run = False
    monkeypatch.setenv("GDRIVE_APPLICATIONS_FOLDER_ID", "apps-root")

    cv_path = tmp_path / "CV_DXC.docx"
    cl_path = tmp_path / "CL_DXC.docx"
    notes_path = tmp_path / "Recruiter_Audit_Notes.md"
    cv_path.write_bytes(b"cv-bytes")
    cl_path.write_bytes(b"cl-bytes")
    notes_path.write_text("# Notes", encoding="utf-8")

    uploaded: set[str] = set()

    def fake_run_cli(self, cmd: list[str]) -> str:
        if cmd[:3] == ["gdrive", "readonly", "ls"]:
            target = cmd[3]
            if target == "apps-root":
                return json.dumps([{"id": "date-id", "name": "2026-12-15", "mimeType": "application/vnd.google-apps.folder"}])
            if target == "date-id":
                return json.dumps([{"id": "comp-id", "name": "DXC_Technology", "mimeType": "application/vnd.google-apps.folder"}])
            if target == "comp-id":
                return json.dumps(
                    [
                        {
                            "id": f"id-{name}",
                            "name": name,
                            "size": "7",
                            "mimeType": "text/markdown",
                            "webViewLink": f"https://drive.google.com/file/d/id-{name}/view",
                        }
                        for name in sorted(uploaded)
                    ]
                )
        if cmd[:3] == ["gdrive", "mutate", "upload"]:
            uploaded.add(Path(cmd[3]).name)
            return f"Uploaded {Path(cmd[3]).name} successfully"
        return "{}"

    monkeypatch.setattr(GoogleDriveClient, "_run_cli", fake_run_cli)
    drive = GoogleDriveClient(cfg, dry_run=False)
    res = drive.upload_application_artifacts("DXC_Technology", cv_path, cl_path, audit_notes_path=notes_path, date_str="2026-12-15")

    assert res["cv_url"] == "https://drive.google.com/file/d/id-CV_DXC.docx/view"
    assert res["cover_letter_url"] == "https://drive.google.com/file/d/id-CL_DXC.docx/view"
    assert res["audit_notes_url"] == "https://drive.google.com/file/d/id-Recruiter_Audit_Notes.md/view"


def test_run_pull_syncs_staged_drive_artifacts_into_staging_and_db(tmp_path: Path, monkeypatch) -> None:
    import shutil

    cfg = load_config(EXAMPLE_CONFIG_PATH)
    cfg.app.dry_run = False
    cfg.storage.staging_dir = str(tmp_path / "staging")
    cfg.google_drive.drive_cache_dir = str(tmp_path / ".drive_cache")
    cfg.google_drive.drive_native = True
    monkeypatch.setenv("GSHEET_TRACKER_ID", "tracker-pull-docs")
    monkeypatch.setenv("GSHEET_REPORTS_ID", "reports-pull-docs")
    monkeypatch.setenv("GDRIVE_APPLICATIONS_FOLDER_ID", "apps-root-id")
    monkeypatch.setenv("GDRIVE_MASTER_PROMPT_ID", "")
    monkeypatch.setenv("GDRIVE_MASTER_CV_ID", "")

    sample_docx = REPO_ROOT / "examples" / "sample_master_cv.docx"
    download_calls: list[str] = []

    def fake_run_cli(self, cmd: list[str]) -> str:
        if cmd[:3] == ["gsheets", "readonly", "list-sheets"]:
            return json.dumps([{"id": 0, "title": "Dashboard"}])
        if cmd[:3] == ["gsheets", "readonly", "read"] and cmd[3] == "tracker-pull-docs":
            return json.dumps(
                [
                    ["Job Title", "Company", "Location / Details", "Portal", "Application Status", "Date Logged / Applied", "Review Summary & Fit", "Action Items"],
                    ["Quality Assurance Architect", "SBS (Sopra Banking Software)", "Noida", "Instahyre (https://www.instahyre.com/job-571094)", "Ready to Apply", "Dec 21, 2026", "Strong fit", "Apply"],
                    ["Lead QA", "EXL Service", "Gurugram", "Naukri", "Applied", "Dec 18, 2026", "Applied cleanly", "Wait"],
                    ["Staff QA (BLE)", "Unknown / Hirist", "Panchkula", "Hirist", "Discarded", "Dec 21, 2026", "Discard", "None"],
                ]
            )
        if cmd[:3] == ["gdrive", "readonly", "ls"]:
            parent = cmd[3]
            if parent == "apps-root-id":
                return json.dumps(
                    [
                        {"id": "d-21", "name": "2026-12-21", "mimeType": "application/vnd.google-apps.folder"},
                        {"id": "d-18", "name": "2026-12-18", "mimeType": "application/vnd.google-apps.folder"},
                    ]
                )
            if parent == "d-21":
                return json.dumps([{"id": "f-sbs", "name": "SBS", "mimeType": "application/vnd.google-apps.folder"}])
            if parent == "d-18":
                return json.dumps([{"id": "f-exl", "name": "EXL_Service", "mimeType": "application/vnd.google-apps.folder"}])
            if parent == "f-sbs":
                return json.dumps(
                    [
                        {"id": "sbs-cv", "name": "Sandeep_Singh_QA_SBS.docx", "mimeType": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"},
                        {"id": "sbs-cl", "name": "Sandeep_Singh_Cover_Letter_SBS.docx", "mimeType": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"},
                        {"id": "sbs-notes", "name": "Recruiter_Audit_Notes.md", "mimeType": "text/markdown"},
                    ]
                )
            if parent == "f-exl":
                return json.dumps(
                    [
                        {"id": "exl-cv", "name": "Sandeep_Singh_Lead_QA_EXL.docx", "mimeType": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"},
                        {"id": "exl-cl", "name": "Sandeep_Singh_Cover_Letter_EXL.docx", "mimeType": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"},
                    ]
                )
        if cmd[:3] == ["gdrive", "readonly", "download"]:
            fid = cmd[3]
            out_path = Path(cmd[5])
            download_calls.append(fid)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            if out_path.suffix == ".docx":
                shutil.copy(sample_docx, out_path)
            else:
                out_path.write_text("# Audit passed\n", encoding="utf-8")
            return f"Downloaded {out_path.name}"
        return "{}"

    monkeypatch.setattr(GoogleDriveClient, "_run_cli", fake_run_cli)
    db = StateDB(tmp_path / "pull_docs.db")
    drive = GoogleDriveClient(cfg, dry_run=False)

    res = run_pull(cfg=cfg, db=db, drive=drive)
    assert res["artifacts_synced"] == 2
    assert len(download_calls) == 5

    by_company = {j["company"]: j for j in db.list_jobs(limit=10)}
    assert by_company["SBS (Sopra Banking Software)"]["cv_path"].endswith("Sandeep_Singh_QA_SBS.docx")
    assert by_company["SBS (Sopra Banking Software)"]["cover_letter_path"].endswith("Sandeep_Singh_Cover_Letter_SBS.docx")
    assert by_company["SBS (Sopra Banking Software)"]["audit_notes_path"].endswith("Recruiter_Audit_Notes.md")
    assert by_company["SBS (Sopra Banking Software)"]["drive_folder_url"].endswith("/f-sbs")
    assert (tmp_path / "staging" / "2026-12-21" / "SBS" / "Sandeep_Singh_QA_SBS.docx").exists()
    assert by_company["EXL Service"]["cv_path"].endswith("Sandeep_Singh_Lead_QA_EXL.docx")
    assert (tmp_path / "staging" / "2026-12-18" / "EXL_Service" / "Sandeep_Singh_Lead_QA_EXL.docx").exists()

    # Subsequent pull must not re-download already-staged artifacts
    download_calls.clear()
    res2 = run_pull(cfg=cfg, db=db, drive=drive)
    assert res2["artifacts_synced"] == 0
    assert download_calls == []


def test_run_pull_enriches_tracker_jobs_with_report_date_and_salary(tmp_path: Path, monkeypatch) -> None:
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    cfg.app.dry_run = False
    cfg.google_drive.drive_native = False
    monkeypatch.setenv("GSHEET_TRACKER_ID", "tracker-enrich")
    monkeypatch.setenv("GSHEET_REPORTS_ID", "reports-enrich")

    def fake_run_cli(self, cmd: list[str]) -> str:
        if cmd[:3] == ["gsheets", "readonly", "list-sheets"]:
            return json.dumps([{"id": 0, "title": "Dashboard"}, {"id": 1, "title": "Dec 17, 2026"}])
        if cmd[:3] == ["gsheets", "readonly", "read"] and cmd[3] == "tracker-enrich":
            return json.dumps(
                [
                    ["Job Title", "Company", "Location / Details", "Portal", "Application Status", "Date Logged / Applied", "Review Summary & Fit", "Action Items"],
                    ["QA Architect / QA Engineering Manager", "Remotestate", "Noida", "Foundit", "Ready to Apply", "Dec 17, 2026", "Good fit", "Apply"],
                ]
            )
        if cmd[:3] == ["gsheets", "readonly", "read"] and cmd[3] == "reports-enrich":
            return json.dumps(
                [
                    ["Company Name", "Job Title", "Location / Work Mode", "Source", "Salary Range", "Posting Date", "Direct Application Link", "Key Qualifications & Verification Flags", "Application Status (Live Tracker Sync)"],
                    ["Remotestate", "QA Architect / QA Engineering Manager", "Noida | Hybrid", "Foundit", "45-55 LPA", "Dec 16, 2026", "https://www.foundit.in/job/70317233", "Playwright, Python", "Not Applied"],
                ]
            )
        return "{}"

    monkeypatch.setattr(GoogleDriveClient, "_run_cli", fake_run_cli)
    db = StateDB(tmp_path / "enrich.db")
    drive = GoogleDriveClient(cfg, dry_run=False)

    res = run_pull(cfg=cfg, db=db, drive=drive)
    assert res["imported"] == 1
    jobs = db.list_jobs(limit=10)
    assert len(jobs) == 1
    job = jobs[0]
    assert job["status"] == "ready_to_sync"
    assert job["discovery_date"] == "2026-12-17"
    assert job["salary"] == "45-55 LPA"
    assert job["url"] == "https://www.foundit.in/job/70317233"


def test_download_file_cli_exports_google_doc_instead_of_binary_download(tmp_path: Path, monkeypatch) -> None:
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    cfg.app.dry_run = False
    recorded: list[list[str]] = []

    def fake_run_cli(self, cmd: list[str]) -> str:
        recorded.append(cmd)
        return "ok"

    monkeypatch.setattr(GoogleDriveClient, "_run_cli", fake_run_cli)
    drive = GoogleDriveClient(cfg, dry_run=False)
    drive._download_file("doc-123", tmp_path / "Recruiter_Audit_Notes.md", mime_type="application/vnd.google-apps.document")
    drive._download_file("doc-456", tmp_path / "Tailored_CV.docx", mime_type="application/vnd.google-apps.document")
    drive._download_file("bin-789", tmp_path / "Binary_CV.docx", mime_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")

    assert recorded[0] == ["gdrive", "readonly", "export", "doc-123", str(tmp_path / "Recruiter_Audit_Notes.md"), "--format", "md"]
    assert recorded[1] == ["gdrive", "readonly", "export", "doc-456", str(tmp_path / "Tailored_CV.docx"), "--format", "docx"]
    assert recorded[2] == ["gdrive", "readonly", "download", "bin-789", "--out", str(tmp_path / "Binary_CV.docx")]
