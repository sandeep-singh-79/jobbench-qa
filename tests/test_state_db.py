"""Tests for SQLite O(1) deduplication, today snapshot, funnel, and token accounting."""

from __future__ import annotations

from pathlib import Path

from src.state_db import StateDB, today_date_str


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


def test_channel_yield_categorization_and_hierarchy(tmp_path: Path):
    db = StateDB(tmp_path / "channels.db")
    samples = [
        {"company": "C1", "title": "QA1", "portal": "instahyre", "status": "applied"},
        {"company": "C2", "title": "QA2", "portal": "instahyre / zyoin", "status": "discovered"},
        {"company": "C3", "title": "QA3", "portal": "instahyre / scaling theory", "status": "hold"},
        {
            "company": "C4",
            "title": "QA4",
            "portal": "https://jobs.natwestgroup.com/se",
            "url": "https://jobs.natwestgroup.com/search/jobs/1",
            "status": "ready_to_sync",
        },
        {"company": "C5", "title": "QA5", "portal": "naukri", "status": "applied"},
        {"company": "C6", "title": "QA6", "portal": "lever", "status": "discarded"},
    ]
    for s in samples:
        db.upsert_job(s)

    funnel = db.get_funnel_metrics()
    assert funnel["channel_yield"]["Instahyre"] == 3
    assert funnel["channel_yield"]["Naukri"] == 1
    assert funnel["channel_yield"]["Company Career Pages"] == 1
    assert funnel["channel_yield"]["ATS Platforms"] == 1

    by_cat = {c["channel"]: c for c in funnel["channel_hierarchy"]}
    instahyre = by_cat["Instahyre"]
    assert instahyre["total"] == 3
    assert instahyre["applied"] == 1
    assert instahyre["decision_pending"] == 2
    sub_names = {s["name"] for s in instahyre["subchannels"]}
    assert {"Instahyre Direct", "Zyoin", "Scaling Theory"} <= sub_names
    career_subs = {s["name"] for s in by_cat["Company Career Pages"]["subchannels"]}
    assert "jobs.natwestgroup.com" in career_subs


def test_snapshot_separates_total_identified_from_identified_today(tmp_path: Path):
    db = StateDB(tmp_path / "dates.db")
    today = today_date_str()
    # Historical imported row logged on Dec 2, 2026 (should NOT count toward identified_today)
    db.upsert_job(
        {
            "company": "OldCorp",
            "title": "QA Lead",
            "posted_date": "Dec 2, 2026",
            "verification_status": "Imported from Tracker",
            "status": "applied",
        }
    )
    # Historical imported row logged today (counts toward BOTH total and today)
    db.upsert_job(
        {
            "company": "TodayImported",
            "title": "Test Architect",
            "posted_date": today,
            "verification_status": "Imported from Tracker",
            "status": "discovered",
            "verdict": "Apply (High Priority)",
        }
    )
    # Live discovered row today (counts toward BOTH total and today)
    db.upsert_job(
        {
            "company": "LiveDiscovered",
            "title": "Principal SDET",
            "posted_date": today,
            "verification_status": "Active",
            "status": "discovered",
            "verdict": "Apply (High Priority)",
        }
    )

    snap = db.get_today_snapshot()
    assert snap["total_identified"] == 3
    assert snap["identified_today"] == 2
    assert snap["discovered_today"] == 2


def test_list_jobs_orders_expiring_soon_then_latest_discovery(tmp_path: Path):
    from datetime import datetime, timedelta

    today_dt = datetime.strptime(today_date_str(), "%Y-%m-%d").date()
    today_s = today_dt.strftime("%Y-%m-%d")
    in_2d = (today_dt + timedelta(days=2)).strftime("%Y-%m-%d")
    older_s = (today_dt - timedelta(days=5)).strftime("%Y-%m-%d")
    past_s = (today_dt - timedelta(days=2)).strftime("%Y-%m-%d")

    db = StateDB(tmp_path / "order.db")
    db.upsert_job(
        {
            "company": "OlderNoExpiry",
            "title": "QA Lead",
            "posted_date": older_s,
            "verification_status": "Imported from Tracker",
            "fit_score": 9.0,
        }
    )
    db.upsert_job(
        {
            "company": "TodayNoExpiry",
            "title": "Test Architect",
            "posted_date": today_s,
            "verification_status": "Imported from Tracker",
            "fit_score": 7.5,
        }
    )
    db.upsert_job(
        {
            "company": "ExpiringIn2Days",
            "title": "Director QE",
            "posted_date": older_s,
            "verification_status": "Imported from Tracker",
            "jd_text": f"Deadline: {in_2d}",
            "fit_score": 7.0,
        }
    )
    db.upsert_job(
        {
            "company": "ClosingToday",
            "title": "AVP QA",
            "posted_date": f"{older_s} (Closing Date: {today_s})",
            "verification_status": "Imported from Daily Report",
            "fit_score": 7.0,
        }
    )
    db.upsert_job(
        {
            "company": "AlreadyExpired",
            "title": "Old Req",
            "posted_date": older_s,
            "verification_status": "Imported from Tracker",
            "jd_text": f"Closing Date: {past_s}",
            "fit_score": 9.5,
        }
    )

    ordered = [j["company"] for j in db.list_jobs(limit=10)]
    assert ordered == [
        "ClosingToday",
        "ExpiringIn2Days",
        "TodayNoExpiry",
        "OlderNoExpiry",
        "AlreadyExpired",
    ]


def test_applied_date_backfill_preservation_and_followup_snapshot(tmp_path: Path):
    from datetime import datetime, timedelta

    today_dt = datetime.strptime(today_date_str(), "%Y-%m-%d").date()
    today_s = today_dt.strftime("%Y-%m-%d")
    ten_days_ago = (today_dt - timedelta(days=10)).strftime("%Y-%m-%d")

    db_file = tmp_path / "applied_backfill.db"
    db = StateDB(db_file)
    j1, _ = db.upsert_job(
        {
            "company": "FollowUpCorp",
            "title": "Test Architect",
            "posted_date": ten_days_ago,
            "status": "applied",
        }
    )
    j2, _ = db.upsert_job(
        {
            "company": "TodayAppliedCorp",
            "title": "Principal SDET",
            "posted_date": ten_days_ago,
            "status": "ready_to_sync",
        }
    )
    db.update_job_fields(j2, status="applied")

    # Simulate legacy DB missing applied_date on j1, verify _init_schema backfills cleanly
    with db._connect() as conn:
        conn.execute("UPDATE jobs SET applied_date = '' WHERE id = ?", (j1,))
    reopened = StateDB(db_file)
    row1 = reopened.get_job(j1)
    row2 = reopened.get_job(j2)
    assert row1 is not None and row1["applied_date"] == ten_days_ago
    assert row1["days_since_applied"] == 10
    assert row2 is not None and row2["applied_date"] == today_s
    assert row2["days_since_applied"] == 0

    # Re-updating status to applied must preserve initial applied_date
    reopened.update_job_fields(j1, status="applied")
    assert reopened.get_job(j1)["applied_date"] == ten_days_ago

    snap = reopened.get_today_snapshot()
    assert snap["applied_today"] == 1
    assert snap["follow_ups_due_count"] == 1
    assert snap["follow_up_queue"][0]["company"] == "FollowUpCorp"
    assert any(item["date"] == ten_days_ago and item["count"] == 1 for item in snap["applied_by_date"])


def test_dedup_handles_url_upgrade_and_preserves_distinct_reqs_and_merges_existing(tmp_path: Path):
    db = StateDB(tmp_path / "dedup_upgrade.db")

    # 1. Generic search URL -> upgraded to direct job URL should NOT duplicate
    j_search, is_new_1 = db.upsert_job(
        {
            "company": "Aigen Technologies",
            "title": "QA Architect",
            "portal": "instahyre",
            "url": "https://www.instahyre.com/test-architect-quality-assurance-lead-jobs-in-delhi-ncr/",
            "status": "hold",
            "posted_date": "Dec 21, 2026",
        }
    )
    assert is_new_1 is True
    assert db.find_duplicate(
        "Aigen Technologies",
        "QA Architect",
        url="https://www.instahyre.com/job-448140-qa-architect-at-aigen-technologies-noida/",
    ) is not None

    j_direct, is_new_2 = db.upsert_job(
        {
            "company": "Aigen Technologies",
            "title": "QA Architect",
            "portal": "instahyre",
            "url": "https://www.instahyre.com/job-448140-qa-architect-at-aigen-technologies-noida/",
            "status": "ready_to_sync",
            "posted_date": "Dec 21, 2026",
        }
    )
    assert is_new_2 is False
    assert j_direct == j_search
    updated = db.get_job(j_search)
    assert updated is not None
    assert updated["url"] == "https://www.instahyre.com/job-448140-qa-architect-at-aigen-technologies-noida/"
    assert updated["status"] == "ready_to_sync"

    # 2. Distinct explicit job IDs on same company+title remain separate records
    a1, new_a1 = db.upsert_job(
        {
            "company": "Amazon",
            "title": "Lead SDET",
            "portal": "instahyre",
            "url": "https://www.instahyre.com/job-424468-lead-sdet-at-amazon-noida/",
            "status": "applied",
        }
    )
    a2, new_a2 = db.upsert_job(
        {
            "company": "Amazon",
            "title": "Lead SDET",
            "portal": "instahyre",
            "url": "https://www.instahyre.com/job-433895-qa-manager-at-amazon-work-from-home/",
            "status": "applied",
        }
    )
    assert new_a1 is True and new_a2 is True and a1 != a2

    # 3. Legacy duplicate cleanup preserves populated cv_path/cover_letter_path and merges cleanly
    n1, _ = db.upsert_job(
        {
            "dedup_key": "legacy-natwest-1",
            "company": "NatWest Group (Req R-00287678)",
            "title": "AVP Quality Automation",
            "portal": "direct_ats",
            "url": "https://jobs.natwestgroup.com/search/natwest-digital-x/jobs/in/gurugram",
            "status": "applied",
        }
    )
    db.update_job_fields(
        n1,
        cv_path="staging/2026-12-14/NatWest_Group/CV.docx",
        cover_letter_path="staging/2026-12-14/NatWest_Group/CL.docx",
    )
    n2, _ = db.upsert_job(
        {
            "dedup_key": "legacy-natwest-2",
            "company": "NatWest Group (Req R-00287678)",
            "title": "AVP Quality Automation",
            "portal": "direct_ats",
            "url": "https://jobs.natwestgroup.com/se",
            "status": "applied",
            "discovery_date": "2026-12-14",
        }
    )
    assert n1 != n2
    merged = db.deduplicate_existing_jobs()
    assert merged >= 1
    assert db.get_job(n2) is None
    survivor = db.get_job(n1)
    assert survivor is not None
    assert survivor["cv_path"] == "staging/2026-12-14/NatWest_Group/CV.docx"
    assert survivor["discovery_date"] == "2026-12-14"


def test_upsert_job_updates_fields_without_clobbering_richer_jd(tmp_path: Path):
    db = StateDB(tmp_path / "upsert_refresh.db")
    rich_jd = "Full live job description: " + ("Playwright TypeScript OpenTelemetry CI/CD " * 10)
    jid, _ = db.upsert_job(
        {
            "company": "Delta6Labs",
            "title": "Head QA",
            "portal": "hirist",
            "url": "",
            "location": "Noida",
            "work_mode": "Unknown",
            "jd_text": rich_jd,
            "status": "approved",
        }
    )
    jid2, is_new = db.upsert_job(
        {
            "company": "Delta6Labs",
            "title": "Head QA",
            "portal": "hirist",
            "url": "https://www.hirist.com/j/delta6labs-1679252",
            "location": "Gurugram | Hybrid",
            "work_mode": "Hybrid",
            "salary": "50 LPA",
            "jd_text": "Short summary from tracker.",
            "status": "ready_to_sync",
        }
    )
    assert is_new is False
    assert jid2 == jid
    job = db.get_job(jid)
    assert job is not None
    assert job["url"] == "https://www.hirist.com/j/delta6labs-1679252"
    assert job["location"] == "Gurugram | Hybrid"
    assert job["work_mode"] == "Hybrid"
    assert job["salary"] == "50 LPA"
    assert job["jd_text"] == rich_jd
    assert job["status"] == "ready_to_sync"
