"""Tests for USD cost estimation, soft-downgrade at >=80%, hard caps, and per-job token caps."""

from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.config import EXAMPLE_CONFIG_PATH, load_config
from src.llm_router import BudgetExceededError, LLMRouter, estimate_cost_usd
from src.state_db import StateDB
from src.web.app import create_app


def test_estimate_cost_usd():
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    # 1M input + 1M output for ag/claude-sonnet-4-6 ($3 + $15 = $18)
    assert estimate_cost_usd("ag/claude-sonnet-4-6", 1_000_000, 1_000_000, cfg.budget) == 18.0
    # Mock models always cost $0
    assert estimate_cost_usd("mock-worker", 50_000, 20_000, cfg.budget) == 0.0


def test_soft_downgrade_and_hard_stop(tmp_path: Path):
    env_file = tmp_path / ".env"
    env_file.write_text("GEMINI_API_KEY=g-test\n", encoding="utf-8")
    cfg = load_config(EXAMPLE_CONFIG_PATH, env_path=env_file)
    cfg.budget.daily_usd_cap = 1.0
    cfg.budget.monthly_usd_cap = 10.0
    cfg.budget.soft_downgrade_pct = 0.80
    cfg.budget.downgrade_model = "gemini/gemini-2.5-flash"
    cfg.budget.downgrade_fallback_chain = []
    db = StateDB(tmp_path / "budget.db")

    # Seed $0.85 spend today (>= 80% of $1.00 daily cap -> soft downgrade active)
    db.log_telemetry(
        step="generate",
        tier="worker",
        provider="9router",
        model="ag/claude-sonnet-4-6",
        input_tokens=50000,
        output_tokens=40000,
        status="ok",
        cost_usd=0.85,
    )

    used_models: list[str] = []

    def fake_caller(prov_name, prov, model_id, messages, max_tokens, temperature, api_key):
        used_models.append(f"{prov_name}/{model_id}")
        return '{"ok": true}', 1000, 500

    router = LLMRouter(cfg, db=db, dry_run=False, env_path=env_file, http_caller=fake_caller)
    res = router.complete("generate", [{"role": "user", "content": "write cv"}])
    assert res.budget_downgraded is True
    assert used_models == ["gemini/gemini-2.5-flash"]

    # Seed extra $0.20 -> total $1.05 (>= 100% cap -> hard stop raises BudgetExceededError)
    db.log_telemetry(
        step="review",
        tier="worker",
        provider="gemini",
        model="gemini-2.5-flash",
        input_tokens=1000,
        output_tokens=500,
        status="ok",
        cost_usd=0.20,
    )
    with pytest.raises(BudgetExceededError, match="Budget hard cap reached"):
        router.complete("generate", [{"role": "user", "content": "write cv"}])


def test_per_job_token_cap_enforced(tmp_path: Path):
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    cfg.budget.max_tokens_per_job = 1000
    db = StateDB(tmp_path / "job_cap.db")
    jid, _ = db.upsert_job({"company": "CapCo", "title": "Architect", "portal": "direct_ats"})
    db.log_telemetry(
        step="discover",
        tier="worker",
        provider="mock",
        model="mock-worker",
        input_tokens=600,
        output_tokens=500,
        status="ok",
        job_id=jid,
    )
    router = LLMRouter(cfg, db=db, dry_run=True)
    with pytest.raises(BudgetExceededError, match="Per-job token cap reached"):
        router.complete("generate", [{"role": "user", "content": "test"}], job_id=jid)


def test_sqlite_migrates_legacy_telemetry_table(tmp_path: Path):
    db_path = tmp_path / "legacy.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE token_telemetry (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id INTEGER,
                step TEXT NOT NULL,
                tier TEXT NOT NULL,
                provider TEXT NOT NULL,
                model TEXT NOT NULL,
                fallback_used INTEGER DEFAULT 0,
                fallback_from TEXT DEFAULT '',
                input_tokens INTEGER DEFAULT 0,
                output_tokens INTEGER DEFAULT 0,
                latency_ms INTEGER DEFAULT 0,
                status TEXT NOT NULL,
                error_reason TEXT DEFAULT '',
                created_at TEXT NOT NULL
            )
            """
        )
    db = StateDB(db_path)
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    st = db.get_budget_status(cfg.budget)
    assert st["today_usd"] == 0.0


def test_web_api_budget_dashboard_and_update(tmp_path: Path):
    cfg_copy = tmp_path / "config.yaml"
    raw = EXAMPLE_CONFIG_PATH.read_text(encoding="utf-8").replace(
        'staging_dir: "staging"',
        f'staging_dir: "{tmp_path / "staging"}"',
    )
    cfg_copy.write_text(raw, encoding="utf-8")
    app = create_app(config_path=cfg_copy, dry_run=True, db_path_override=tmp_path / "web_budget.db")
    client = TestClient(app)

    dash = client.get("/api/dashboard").json()
    assert "budget" in dash
    assert dash["budget"]["daily_usd_cap"] == 5.0

    upd = client.put(
        "/api/config/thresholds",
        json={"daily_usd_cap": 2.5, "monthly_usd_cap": 25.0, "max_tokens_per_job": 20000},
    )
    assert upd.status_code == 200
    assert upd.json()["budget"]["daily_usd_cap"] == 2.5
    assert upd.json()["budget"]["monthly_usd_cap"] == 25.0
    assert upd.json()["budget"]["max_tokens_per_job"] == 20000
