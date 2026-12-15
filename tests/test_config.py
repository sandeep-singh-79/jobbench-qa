"""Tests for config loading, secret redaction, and local portal credentials isolation."""

from __future__ import annotations

from pathlib import Path

import yaml

from src.config import (
    EXAMPLE_CONFIG_PATH,
    check_portal_credentials_status,
    get_portal_credentials,
    load_config,
    redact_config_for_ui,
)


def test_load_example_config():
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    assert cfg.review_gate.review_threshold == 7.0
    assert cfg.review_gate.max_review_loops == 2
    assert "9router" in cfg.providers
    assert "anthropic" in cfg.providers
    assert "gemini" in cfg.providers
    assert "openai" in cfg.providers
    assert "openrouter" in cfg.providers
    assert cfg.portals["direct_ats"].allow_submit is False


def test_local_credentials_never_leaked_in_ui_redaction(tmp_path: Path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "LINKEDIN_EMAIL=user@example.com\n"
        "LINKEDIN_PASSWORD=super-secret-pass\n"
        "OPENAI_API_KEY=sk-secret-key-123\n",
        encoding="utf-8",
    )
    cfg = load_config(EXAMPLE_CONFIG_PATH, env_path=env_file)
    cfg.storage.credentials_file = str(tmp_path / "creds.yaml")
    cfg.storage.vault_file = str(tmp_path / "creds.enc")

    email, pw = get_portal_credentials("linkedin", cfg, env_path=env_file)
    assert email == "user@example.com"
    assert pw == "super-secret-pass"

    status = check_portal_credentials_status(cfg, env_path=env_file)
    assert status["linkedin"]["email_status"] == "SET"
    assert status["linkedin"]["password_status"] == "SET"
    assert status["naukri"]["password_status"] == "NOT SET"

    redacted = redact_config_for_ui(cfg, env_path=env_file)
    serialized = yaml.safe_dump(redacted)
    assert "super-secret-pass" not in serialized
    assert "sk-secret-key-123" not in serialized
