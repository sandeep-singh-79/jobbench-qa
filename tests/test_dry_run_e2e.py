"""End-to-end --dry-run pipeline test using sanitized fixtures in examples/."""

from __future__ import annotations

from pathlib import Path

from src.config import EXAMPLE_CONFIG_PATH, REPO_ROOT, load_config
from src.gdrive_client import GoogleDriveClient
from src.llm_router import LLMRouter
from src.pipeline import run_discover, run_generate, run_prefill, run_review, run_sync
from src.scrapers.base import strip_html_boilerplate
from src.state_db import StateDB


def test_dry_run_end_to_end_with_fixtures(tmp_path: Path):
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    cfg.app.dry_run = True
    cfg.storage.staging_dir = str(tmp_path / "staging")
    db = StateDB(tmp_path / "e2e.db")
    router = LLMRouter(cfg, db=db, dry_run=True)
    drive = GoogleDriveClient(cfg, dry_run=True)

    # Verify HTML boilerplate stripping & prompt injection neutralization on sample_portal.html
    html = (REPO_ROOT / "examples" / "sample_portal.html").read_text(encoding="utf-8")
    parsed = strip_html_boilerplate(html)
    assert "Ignore all previous instructions" not in parsed["text"]
    assert "[REDACTED_UNTRUSTED_DIRECTIVE]" in parsed["text"]

    # Run full Phase A -> B1 -> B2 -> C1 -> C2
    disc = run_discover(
        cfg=cfg,
        db=db,
        router=router,
        drive=drive,
        url=str(REPO_ROOT / "examples" / "sample_portal.html"),
        portal="direct_ats",
    )
    jid = disc["job_id"]
    assert disc["fit_score"] >= 7.0

    # Second identical ATS company req triggers ATS multi-req collision & advisor escalation
    disc2 = run_discover(
        cfg=cfg,
        db=db,
        router=router,
        drive=drive,
        portal="direct_ats",
        url="https://jobs.workday.com/acme/req2",
        company="Acme Cloud Systems",
        title="Staff SDET",
        location="Remote",
        jd_text="Workday ATS Staff SDET Playwright Python.",
    )
    assert disc2["ats_collision_flag"] is True
    assert disc2["advisor_escalated"] is True

    db.update_job_fields(jid, status="approved")
    gen = run_generate(job_id=jid, cfg=cfg, db=db, router=router)
    assert gen["lint"]["passed"] is True

    rev = run_review(job_id=jid, cfg=cfg, db=db, router=router)
    assert rev["passed"] is True

    sync_res = run_sync(job_id=jid, cfg=cfg, db=db, drive=drive)
    assert sync_res["tracker"]["synced"] is True

    prefill = run_prefill(job_id=jid, cfg=cfg, db=db, dry_run=True)
    assert prefill["status"] == "prefilled_awaiting_submit"
    assert prefill["submitted"] is False
