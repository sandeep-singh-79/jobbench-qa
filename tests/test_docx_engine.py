"""Tests for .docx staging generation and zero-contamination / banned-phrase linting."""

from __future__ import annotations

from pathlib import Path

from src.config import EXAMPLE_CONFIG_PATH, REPO_ROOT, load_config
from src.docx_engine import generate_staged_documents, lint_document, read_docx_text
from src.llm_router import LLMRouter
from src.state_db import StateDB


def test_lint_document_catches_banned_and_leftover_terms():
    bad = "I am a results-driven Test Architect applying to OldCompanyName for REQ-999."
    res = lint_document(
        bad,
        banned_phrases=["results-driven", "synergy"],
        forbidden_terms=["OldCompanyName", "REQ-999"],
    )
    assert res["passed"] is False
    assert "results-driven" in res["banned_hits"]
    assert "OldCompanyName" in res["leftover_hits"]
    assert "REQ-999" in res["leftover_hits"]


def test_generate_staged_docx_inside_staging(tmp_path: Path):
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    db = StateDB(tmp_path / "state.db")
    router = LLMRouter(cfg, db=db, dry_run=True)
    master_cv = REPO_ROOT / "examples" / "sample_master_cv.docx"
    staging_root = tmp_path / "staging"

    jid, _ = db.upsert_job(
        {
            "company": "Acme Cloud",
            "title": "Principal Test Architect",
            "portal": "direct_ats",
            "work_mode": "Remote",
            "jd_text": "Playwright, REST-Assured, GitHub Actions, OpenTelemetry quality engineering.",
        }
    )
    job = db.get_job(jid)
    out = generate_staged_documents(
        job=job,
        master_cv_path=master_cv,
        staging_root=staging_root,
        cfg=cfg,
        router=router,
        db=db,
        forbidden_terms=["StaleCompanyX"],
    )
    cv_path = Path(out["cv_path"])
    cl_path = Path(out["cover_letter_path"])
    assert cv_path.exists()
    assert cl_path.exists()
    assert staging_root.resolve() in cv_path.resolve().parents
    assert out["lint"]["passed"] is True
    assert "PROFESSIONAL SUMMARY" in read_docx_text(cv_path)
