"""Tests for least-privilege permission enforcement across all 7 agent roles."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.config import EXAMPLE_CONFIG_PATH, load_config
from src.permissions import PermissionDeniedError, assert_permitted
from src.scrapers.ego_lite import EgoLiteScraper


def test_least_privilege_boundaries(tmp_path: Path):
    # portal-scraper cannot write docx or touch gdrive or submit
    with pytest.raises(PermissionDeniedError):
        assert_permitted("portal-scraper", "docx_write_staging")
    with pytest.raises(PermissionDeniedError):
        assert_permitted("portal-scraper", "gdrive_write")

    # job-discovery-triage cannot write sheets/drive or docx
    with pytest.raises(PermissionDeniedError):
        assert_permitted("job-discovery-triage", "gsheets_write_targeted")

    # cv-coverletter-builder cannot write outside staging/
    staging = tmp_path / "staging"
    staging.mkdir()
    with pytest.raises(PermissionDeniedError):
        assert_permitted(
            "cv-coverletter-builder",
            "docx_write_staging",
            target_path=tmp_path / "outside.docx",
            staging_root=staging,
        )
    assert_permitted(
        "cv-coverletter-builder",
        "docx_write_staging",
        target_path=staging / "2026-12-14" / "cv.docx",
        staging_root=staging,
    )

    # recruiter-redteam-review is strictly read-only
    with pytest.raises(PermissionDeniedError):
        assert_permitted("recruiter-redteam-review", "file_write")
    with pytest.raises(PermissionDeniedError):
        assert_permitted("recruiter-redteam-review", "docx_write_staging")

    # frontier-advisor has zero external tools
    with pytest.raises(PermissionDeniedError):
        assert_permitted("frontier-advisor", "file_read")
    with pytest.raises(PermissionDeniedError):
        assert_permitted("frontier-advisor", "terminal")
    assert_permitted("frontier-advisor", "llm_advisor_reason")

    # gdrive-tracker-sync cannot rebuild dashboard charts
    with pytest.raises(PermissionDeniedError):
        assert_permitted("gdrive-tracker-sync", "gsheets_rebuild_charts")

    # portal-autofill is hard-blocked from clicking final Submit
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    cv = staging / "cv.docx"
    cl = staging / "cl.docx"
    cv.write_text("x", encoding="utf-8")
    cl.write_text("y", encoding="utf-8")
    with pytest.raises(PermissionDeniedError):
        EgoLiteScraper(cfg, dry_run=True).prefill_application(
            {"portal": "direct_ats", "url": "https://example.com"},
            cv_path=cv,
            cover_letter_path=cl,
            click_submit=True,
        )
