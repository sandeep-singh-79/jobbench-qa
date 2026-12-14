"""Tests for SQLite O(1) deduplication, today snapshot, funnel, and token accounting."""

from __future__ import annotations

from pathlib import Path

from src.state_db import StateDB


def test_sqlite_dedup_and_analytics(tmp_path: Path):
    db = StateDB(tmp_path / "state.db")
    j1, is_new_1 = db.upsert_job(
        {
            "company": "Acme Cloud",
            "title": "Test Architect",
            "external_id": "REQ-100",
            "portal": "linkedin",
            "work_mode": "Remote",
            "fit_score": 8.5,
            "verdict": "Apply (High Priority)",
            "status": "discovered",
        }
    )
    assert is_new_1 is True

    # Identical company + external_id -> O(1) dedup updates existing row instead of duplicating
    j2, is_new_2 = db.upsert_job(
        {
            "company": "  acme cloud ",
            "title": "Test Architect",
            "external_id": "req-100",
            "portal": "linkedin",
            "work_mode": "Remote",
            "fit_score": 8.7,
            "verdict": "Apply (High Priority)",
        }
    )
    assert is_new_2 is False
    assert j2 == j1
    assert db.find_duplicate("Acme Cloud", "Test Architect", external_id="REQ-100") is not None

    db.log_telemetry(
        step="discover",
        tier="worker",
        provider="mock",
        model="mock-worker",
        input_tokens=100,
        output_tokens=50,
        status="ok",
        job_id=j1,
    )
    snap = db.get_today_snapshot()
    assert snap["discovered_today"] == 1
    assert snap["pending_approvals"] == 1

    funnel = db.get_funnel_metrics()
    assert funnel["total_surfaced"] == 1
    assert funnel["work_mode_split"]["Remote"] == 1

    tel = db.get_telemetry_summary()
    assert tel["cumulative"]["input_tokens"] == 100
    assert tel["cumulative"]["output_tokens"] == 50
