"""Local decisions and hand-written sheet cells must survive pull and sync."""

from pathlib import Path

from src.config import AppConfig
from src.gdrive_client import GoogleDriveClient
from src.pipeline import run_pull
from src.state_db import StateDB, utc_now_iso


class FakeDrive:
    dry_run = True

    def __init__(self, status: str) -> None:
        self.status = status

    def fetch_existing_tracker_rows(self):
        return [{"Job Title": "Test Architect", "Company": "Acme", "Application Status": self.status}]

    def fetch_daily_report_rows(self):
        return []


def _decide(db: StateDB, status: str) -> int:
    job_id = db.list_jobs()[0]["id"]
    db.update_job_fields(job_id, status=status, local_decision_at=utc_now_iso())
    return job_id


def test_pull_keeps_local_decision_and_reports_conflict(tmp_path: Path):
    db = StateDB(tmp_path / "s.db")
    drive = FakeDrive("Decision Pending")
    run_pull(AppConfig(), db, drive)
    job_id = _decide(db, "discarded")

    result = run_pull(AppConfig(), db, drive)

    assert db.get_job(job_id)["status"] == "discarded"
    assert result["conflicts"][0]["sheet"] == "hold"


def test_pull_still_updates_undecided_jobs(tmp_path: Path):
    db = StateDB(tmp_path / "s.db")
    run_pull(AppConfig(), db, FakeDrive("Decision Pending"))
    run_pull(AppConfig(), db, FakeDrive("Applied"))
    assert db.list_jobs()[0]["status"] == "applied"


def test_rediscovery_keeps_local_decision(tmp_path: Path):
    db = StateDB(tmp_path / "s.db")
    run_pull(AppConfig(), db, FakeDrive("Decision Pending"))
    job_id = _decide(db, "discarded")
    db.upsert_job({"company": "Acme", "title": "Test Architect", "status": "discovered"})
    assert db.get_job(job_id)["status"] == "discarded"


def test_migration_protects_earlier_decisions(tmp_path: Path):
    db = StateDB(tmp_path / "s.db")
    run_pull(AppConfig(), db, FakeDrive("Decision Pending"))
    job_id = db.list_jobs()[0]["id"]
    db.log_step_run("decision", "ok", "Human action: approve -> approved", job_id=job_id)
    with db._connect() as conn:
        conn.execute("ALTER TABLE jobs DROP COLUMN local_decision_at")

    assert StateDB(tmp_path / "s.db").get_job(job_id)["local_decision_at"]


def test_existing_sheet_row_changes_status_only(monkeypatch):
    client = GoogleDriveClient(AppConfig(), dry_run=False)
    rows = [["Job Title"], ["Test Architect", "Acme", "my loc", "portal", "Ready to Apply", "Dec 2, 2026", "my notes"]]
    writes = []
    monkeypatch.setattr(client, "_read_sheet_rows", lambda *a: rows)
    monkeypatch.setattr(client, "_batch_sheet_op", lambda sid, op, rng, vals: writes.append((rng, vals)))
    new = ["Test Architect", "Acme", "x", "y", "Applied", "Dec 29, 2026", "generated", "generated"]

    client._upsert_sheet_row("id", "Job Applications", "B", "I", 22, (0, 1), new)

    assert writes == [("'Job Applications'!F23", ["Applied"]), ("'Job Applications'!G23", ["Dec 29, 2026"])]
