"""Security hardening and workflow gate tests (SSRF, LFI, approval gate, JSON fences)."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.config import EXAMPLE_CONFIG_PATH, load_config
from src.gdrive_client import GoogleDriveClient
from src.llm_router import LLMRouter, parse_llm_json
from src.pipeline import run_discover, run_generate
from src.scrapers.bs4_scraper import Bs4Scraper
from src.state_db import StateDB


def test_ssrf_and_local_file_read_blocked():
    scraper = Bs4Scraper()
    with pytest.raises((PermissionError, ValueError)):
        scraper.fetch_html(".env")
    with pytest.raises((PermissionError, ValueError)):
        scraper.fetch_html("/etc/passwd")
    with pytest.raises(ValueError):
        scraper.fetch_html("file:///etc/passwd")
    with pytest.raises(ValueError):
        scraper.fetch_html("http://169.254.169.254/latest/meta-data/")
    with pytest.raises(ValueError):
        scraper.fetch_html("http://127.0.0.1:8420/api/config")


def test_approval_gate_blocks_unapproved_generate(tmp_path: Path):
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    cfg.storage.staging_dir = str(tmp_path / "staging")
    db = StateDB(tmp_path / "gate.db")
    router = LLMRouter(cfg, db=db, dry_run=True)
    drive = GoogleDriveClient(cfg, dry_run=True)

    disc = run_discover(
        cfg=cfg,
        db=db,
        router=router,
        drive=drive,
        company="GateCorp",
        title="Test Architect",
        location="Remote",
        jd_text="Playwright, REST-Assured, CI/CD.",
    )
    jid = disc["job_id"]
    with pytest.raises(ValueError, match="Approve job for prep"):
        run_generate(job_id=jid, cfg=cfg, db=db, router=router)


def test_parse_llm_json_strips_fences():
    fenced = 'Here is the result:\n```json\n{"score": 8.5, "verdict": "Apply"}\n```'
    parsed = parse_llm_json(fenced)
    assert parsed["score"] == 8.5
    assert parsed["verdict"] == "Apply"
