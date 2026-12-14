"""End-to-end --dry-run pipeline demo using sanitized fixtures in examples/."""

from __future__ import annotations

import json

from src.config import REPO_ROOT, load_config
from src.gdrive_client import GoogleDriveClient
from src.llm_router import LLMRouter
from src.pipeline import run_discover, run_generate, run_prefill, run_review, run_sync
from src.state_db import StateDB


def main() -> None:
    cfg = load_config()
    cfg.app.dry_run = True
    db_path = REPO_ROOT / "data" / "dry_run_demo.db"
    db = StateDB(db_path)
    router = LLMRouter(cfg, db=db, dry_run=True)
    drive = GoogleDriveClient(cfg, dry_run=True)

    jd_text = (REPO_ROOT / "examples" / "sample_jd.md").read_text(encoding="utf-8")
    disc = run_discover(
        cfg=cfg,
        db=db,
        router=router,
        drive=drive,
        portal="direct_ats",
        company="Acme Cloud Systems",
        title="Principal Test Architect",
        location="Remote (India)",
        jd_text=jd_text,
    )
    job_id = int(disc["job_id"])
    db.update_job_fields(job_id, status="approved")
    gen = run_generate(job_id=job_id, cfg=cfg, db=db, router=router)
    rev = run_review(job_id=job_id, cfg=cfg, db=db, router=router)
    sync_res = run_sync(job_id=job_id, cfg=cfg, db=db, drive=drive) if rev["passed"] else None
    prefill = run_prefill(job_id=job_id, cfg=cfg, db=db, dry_run=True) if rev["passed"] else None

    print(json.dumps({"discover": disc, "generate": gen, "review": rev, "sync": sync_res, "prefill": prefill}, indent=2))


if __name__ == "__main__":
    main()
