"""Tests for config loading, secret redaction, and local portal credentials isolation."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from src.config import (
    EXAMPLE_CONFIG_PATH,
    check_portal_credentials_status,
    check_provider_health,
    delete_provider_api_key,
    get_portal_credentials,
    load_config,
    redact_config_for_ui,
    resolve_provider_api_key,
    save_provider_api_key,
    test_provider_key as run_provider_key_probe,
)
from src.vault import VaultLockedError, lock_vault, setup_or_rotate_vault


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


def test_provider_key_resolution_precedence_lock_and_test_probe(tmp_path: Path, monkeypatch):
    from src import vault

    fake_kr: dict[tuple[str, str], str] = {}
    monkeypatch.setattr(vault, "_keyring_backend_ready", lambda: True)
    monkeypatch.setattr(vault.keyring, "get_password", lambda s, a: fake_kr.get((s, a)))
    monkeypatch.setattr(vault.keyring, "set_password", lambda s, a, v: fake_kr.__setitem__((s, a), v))
    monkeypatch.setattr(vault.keyring, "delete_password", lambda s, a: fake_kr.pop((s, a), None))
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    for env_name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY", "NINE_ROUTER_API_KEY"):
        monkeypatch.delenv(env_name, raising=False)

    env_file = tmp_path / ".env"
    env_file.write_text("GSHEET_TRACKER_ID=keep-me\n", encoding="utf-8")
    cfg = load_config(EXAMPLE_CONFIG_PATH, env_path=env_file)
    cfg.storage.credentials_file = str(tmp_path / "credentials.local.yaml")
    cfg.storage.vault_file = str(tmp_path / "credentials.local.enc")

    # 1. Uninitialized vault: saving falls back to .env (matching credentials vault)
    key_env, stored_path = save_provider_api_key("openai", "sk-openai-uninit", cfg, env_path=env_file)
    assert key_env == "OPENAI_API_KEY"
    assert stored_path == env_file
    assert resolve_provider_api_key("openai", cfg, env_path=env_file) == ("sk-openai-uninit", "dotenv")

    # 2. Initialize vault: auto-migrates & scrubs .env
    setup_or_rotate_vault(cfg, "Passphrase!2026", remember_in_keyring=False, env_path=env_file)
    assert "OPENAI_API_KEY" not in env_file.read_text(encoding="utf-8")
    assert resolve_provider_api_key("openai", cfg, env_path=env_file) == ("sk-openai-uninit", "encrypted_vault")

    # 3. Save another key directly to unlocked vault; .env stays clean
    _, stored_vault = save_provider_api_key("anthropic", "sk-ant-vault-123", cfg, env_path=env_file)
    assert stored_vault == Path(cfg.storage.vault_file)
    assert "ANTHROPIC_API_KEY" not in env_file.read_text(encoding="utf-8")
    assert resolve_provider_api_key("anthropic", cfg, env_path=env_file) == ("sk-ant-vault-123", "encrypted_vault")

    # 4. Shell env overrides encrypted vault
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-shell-override")
    assert resolve_provider_api_key("anthropic", cfg, env_path=env_file) == ("sk-ant-shell-override", "shell_env")
    monkeypatch.delenv("ANTHROPIC_API_KEY")

    # 5. Locking vault exposes LOCKED status ONLY for vault-indexed keys, blocks save/delete, and flags test_provider_key
    lock_vault(cfg)
    assert resolve_provider_api_key("anthropic", cfg, env_path=env_file) == ("", "encrypted_vault_locked")
    assert resolve_provider_api_key("gemini", cfg, env_path=env_file) == ("", "none")

    health_locked = check_provider_health(cfg, env_path=env_file)
    assert health_locked["anthropic"]["key_status"] == "LOCKED"
    assert health_locked["anthropic"]["key_source"] == "encrypted_vault_locked"
    assert health_locked["anthropic"]["ready"] is False
    assert health_locked["gemini"]["key_status"] == "NOT SET"
    assert health_locked["gemini"]["key_source"] == "none"

    cfg.app.dry_run = True
    probe_locked = run_provider_key_probe("anthropic", cfg, env_path=env_file)
    assert probe_locked["ok"] is False
    assert probe_locked["status"] == "vault_locked"

    with pytest.raises(VaultLockedError):
        save_provider_api_key("gemini", "sk-gem-blocked", cfg, env_path=env_file)
    assert "GEMINI_API_KEY" not in env_file.read_text(encoding="utf-8")

    with pytest.raises(VaultLockedError):
        delete_provider_api_key("anthropic", cfg, env_path=env_file)
