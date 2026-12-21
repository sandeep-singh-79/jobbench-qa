"""TDD tests for Bulk Phase B1 + B2 orchestration, readiness checks, budget halt, cancel, and API."""

from __future__ import annotations

import shutil
import time
from pathlib import Path

from fastapi.testclient import TestClient

from src.config import EXAMPLE_CONFIG_PATH, load_config
from src.llm_router import BudgetExceededError
from src.pipeline import (
    assess_phase_b_readiness,
    execute_phase_b_for_job,
    run_bulk_phase_b,
    wait_for_batch_run,
)
from src.state_db import StateDB, make_dedup_key
from src.web.app import create_app


def _seed_job(
    db: StateDB,
    *,
    company: str,
    title: str,
    status: str = "approved",
    jd_text: str = (
        "Lead Playwright and Python API test automation architecture, CI/CD release gates, "
        "OpenTelemetry observability, and LLM evaluation pipelines across remote engineering teams."
    ),
    verification_status: str = "Active",
    archetype: str = "Test Architect / QA Modernization",
) -> int:
    jid, _ = db.upsert_job(
        {
            "dedup_key": make_dedup_key(company, title, url=f"https://example.com/{company.lower()}"),
            "portal": "direct_ats",
            "url": f"https://example.com/{company.lower()}",
            "title": title,
            "company": company,
            "location": "Remote - India",
            "work_mode": "Remote",
            "jd_text": jd_text,
            "verification_status": verification_status,
            "fit_score": 8.5,
            "verdict": "Apply (High Priority)",
            "status": status,
            "archetype": archetype,
        }
    )
    return jid


def test_assess_phase_b_readiness_categories(tmp_path: Path) -> None:
    db = StateDB(tmp_path / "readiness.db")
    j_ready = _seed_job(db, company="ReadyCorp", title="QA Architect", status="approved")
    j_thin = _seed_job(
        db,
        company="ThinCorp",
        title="QA Lead",
        status="approved",
        jd_text="Login gated.",
        verification_status="⚠️ Unverified (Login-Gated)",
    )
    j_passed = _seed_job(db, company="PassedCorp", title="Principal SDET", status="ready_to_sync")
    db.update_job_fields(j_passed, cv_path="staging/cv.docx", cover_letter_path="staging/cl.docx")
    j_disc = _seed_job(db, company="DiscCorp", title="QA Manager", status="discovered")

    assert assess_phase_b_readiness(db.get_job(j_ready) or {})["readiness"] == "ready"
    assert assess_phase_b_readiness(db.get_job(j_thin) or {})["readiness"] == "thin_jd"
    assert assess_phase_b_readiness(db.get_job(j_passed) or {})["readiness"] == "already_passed"
    assert assess_phase_b_readiness(db.get_job(j_disc) or {})["readiness"] == "ineligible"


def test_bulk_phase_b_sequential_execution_and_archetype_override(tmp_path: Path) -> None:
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    cfg.app.dry_run = True
    cfg.storage.staging_dir = str(tmp_path / "staging")
    db = StateDB(tmp_path / "bulk.db")

    j1 = _seed_job(db, company="AlphaQA", title="Test Architect", status="approved")
    j2 = _seed_job(db, company="BetaQE", title="QA Delivery Lead", status="approved")

    batch = run_bulk_phase_b(
        job_ids=[j1, j2],
        cfg=cfg,
        db_path=tmp_path / "bulk.db",
        stages="generate_and_review",
        auto_revise=True,
        audit_only=False,
        auto_sync=True,
        archetype_overrides={j2: "QA Delivery Lead / Manager"},
        dry_run=True,
    )
    final = wait_for_batch_run(db, int(batch["id"]), timeout=15.0)
    assert final["status"] == "completed"
    assert len(final["items"]) == 2
    assert all(it["state"] == "passed" and it["passed"] is True for it in final["items"])
    assert (db.get_job(j2) or {})["archetype"] == "QA Delivery Lead / Manager"
    assert Path(tmp_path / (db.get_job(j1) or {})["cv_path"]).exists() or bool((db.get_job(j1) or {})["cv_path"])


def test_bulk_phase_b_halts_on_budget_exceeded_preserving_completed(tmp_path: Path, monkeypatch) -> None:
    import src.pipeline as pl

    cfg = load_config(EXAMPLE_CONFIG_PATH)
    cfg.app.dry_run = True
    cfg.storage.staging_dir = str(tmp_path / "staging")
    db = StateDB(tmp_path / "budget_halt.db")

    j1 = _seed_job(db, company="FirstCo", title="Test Architect", status="approved")
    j2 = _seed_job(db, company="SecondCo", title="Test Architect", status="approved")
    j3 = _seed_job(db, company="ThirdCo", title="Test Architect", status="approved")

    orig_exec = execute_phase_b_for_job

    def _fail_second(*, job_id: int, **kwargs):
        if job_id == j2:
            raise BudgetExceededError("Daily USD cap reached")
        return orig_exec(job_id=job_id, **kwargs)

    monkeypatch.setattr(pl, "execute_phase_b_for_job", _fail_second)

    batch = run_bulk_phase_b(
        job_ids=[j1, j2, j3],
        cfg=cfg,
        db_path=tmp_path / "budget_halt.db",
        stages="generate_and_review",
        dry_run=True,
    )
    final = wait_for_batch_run(db, int(batch["id"]), timeout=15.0)
    assert final["status"] == "halted_budget"
    states = {it["job_id"]: it["state"] for it in final["items"]}
    assert states[j1] == "passed"
    assert states[j2] == "budget_stopped"
    assert states[j3] == "halted"


def test_bulk_phase_b_cancel_stops_after_current_job(tmp_path: Path, monkeypatch) -> None:
    import threading
    import src.pipeline as pl

    cfg = load_config(EXAMPLE_CONFIG_PATH)
    cfg.app.dry_run = True
    cfg.storage.staging_dir = str(tmp_path / "staging")
    db = StateDB(tmp_path / "cancel.db")

    j1 = _seed_job(db, company="SlowCo1", title="Test Architect", status="approved")
    j2 = _seed_job(db, company="SlowCo2", title="Test Architect", status="approved")

    orig_exec = execute_phase_b_for_job
    started = threading.Event()

    def _slow_first(*, job_id: int, **kwargs):
        if job_id == j1:
            started.set()
            time.sleep(0.15)
        return orig_exec(job_id=job_id, **kwargs)

    monkeypatch.setattr(pl, "execute_phase_b_for_job", _slow_first)

    batch = run_bulk_phase_b(
        job_ids=[j1, j2],
        cfg=cfg,
        db_path=tmp_path / "cancel.db",
        stages="generate_and_review",
        dry_run=True,
    )
    assert started.wait(timeout=5.0)
    db.request_batch_cancel(int(batch["id"]))
    final = wait_for_batch_run(db, int(batch["id"]), timeout=15.0)
    assert final["status"] == "cancelled"
    states = {it["job_id"]: it["state"] for it in final["items"]}
    assert states[j1] == "passed"
    assert states[j2] == "halted"


def test_bulk_phase_b_web_api_202_poll_and_validation(tmp_path: Path) -> None:
    cfg_copy = tmp_path / "config.yaml"
    raw = EXAMPLE_CONFIG_PATH.read_text(encoding="utf-8").replace(
        'staging_dir: "staging"',
        f'staging_dir: "{tmp_path / "staging"}"',
    )
    cfg_copy.write_text(raw, encoding="utf-8")
    db_path = tmp_path / "api_bulk.db"
    env_file = tmp_path / ".env"
    env_file.write_text("", encoding="utf-8")

    app = create_app(
        config_path=cfg_copy,
        dry_run=True,
        db_path_override=db_path,
        env_path_override=env_file,
    )
    client = TestClient(app)
    db = StateDB(db_path)

    j_ineligible = _seed_job(db, company="NotApproved", title="QA Lead", status="discovered")
    bad = client.post("/api/pipeline/bulk-phase-b", json={"job_ids": [j_ineligible]})
    assert bad.status_code == 400

    j1 = _seed_job(db, company="ApiBulk1", title="Test Architect", status="approved")
    j2 = _seed_job(db, company="ApiBulk2", title="QA Manager", status="approved")

    res = client.post(
        "/api/pipeline/bulk-phase-b",
        json={"job_ids": [j1, j2], "stages": "generate_and_review", "auto_revise": True, "auto_sync": True},
    )
    assert res.status_code == 202
    batch_id = res.json()["id"]

    latest = {}
    for _ in range(50):
        poll = client.get(f"/api/pipeline/bulk-phase-b/{batch_id}")
        assert poll.status_code == 200
        latest = poll.json()
        if latest["status"] not in ("queued", "running"):
            break
        time.sleep(0.05)

    assert latest["status"] == "completed"
    assert len(latest["items"]) == 2
    assert all(it["state"] == "passed" for it in latest["items"])

    latest_ep = client.get("/api/pipeline/bulk-phase-b/latest")
    assert latest_ep.status_code == 200
    assert latest_ep.json()["id"] == batch_id
