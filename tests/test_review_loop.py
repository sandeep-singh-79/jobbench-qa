"""Tests for Phase B2 Recruiter Red-Team Gate (<= 2 loops, < 7.0 threshold, Advisor escalation)."""

from __future__ import annotations

from pathlib import Path

from src.config import EXAMPLE_CONFIG_PATH, REPO_ROOT, load_config
from src.docx_engine import generate_staged_documents
from src.llm_router import LLMRouter
from src.pipeline import run_review
from src.state_db import StateDB


def test_review_loop_escalates_on_low_loop1_and_caps_at_2(tmp_path: Path):
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    cfg.storage.staging_dir = str(tmp_path / "staging")
    db = StateDB(tmp_path / "state.db")
    router = LLMRouter(cfg, db=db, dry_run=True)

    # Mock trigger phrase 'force_low_score_loop1' forces Loop 1 score=6.2 (< 7.0), escalating to advisor and running Loop 2
    jid, _ = db.upsert_job(
        {
            "company": "Escalation Corp",
            "title": "Test Architect",
            "portal": "direct_ats",
            "work_mode": "Remote",
            "jd_text": "force_low_score_loop1 Playwright CI/CD quality gates.",
        }
    )
    job = db.get_job(jid)
    generate_staged_documents(
        job=job,
        master_cv_path=REPO_ROOT / "examples" / "sample_master_cv.docx",
        staging_root=tmp_path / "staging",
        cfg=cfg,
        router=router,
        db=db,
    )

    res = run_review(job_id=jid, cfg=cfg, db=db, router=router, auto_revise=True)
    assert res["loops_count"] == 2
    assert res["max_review_loops"] == 2
    assert res["loops"][0]["score"] < 7.0
    assert res["loops"][0]["advisor_escalated"] is True
    assert res["loops"][1]["score"] >= 7.0
    assert res["passed"] is True

    tel = db.get_telemetry_summary()
    tiers = {r["tier"] for r in tel["by_step_tier"]}
    assert "worker" in tiers
    assert "advisor" in tiers
