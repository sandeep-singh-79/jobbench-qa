"""Tests for dual-slot AES-256-GCM credential vault (passphrase + OS keyring)."""

from __future__ import annotations

import shutil
import stat
from pathlib import Path

import yaml
from fastapi.testclient import TestClient

from src.config import (
    EXAMPLE_CONFIG_PATH,
    check_portal_credentials_status,
    get_portal_credentials,
    load_config,
    save_portal_credentials,
)
from src.vault import (
    _SESSION_DEKS,
    VaultLockedError,
    get_vault_status,
    lock_vault,
    setup_or_rotate_vault,
    unlock_vault,
)
from src.web.app import create_app


def test_dual_slot_vault_migration_user_switch_and_rotation(tmp_path: Path, monkeypatch) -> None:
    from src import vault

    fake_kr: dict[tuple[str, str], str] = {}
    monkeypatch.setattr(vault, "_keyring_backend_ready", lambda: True)
    monkeypatch.setattr(vault.keyring, "get_password", lambda s, a: fake_kr.get((s, a)))
    monkeypatch.setattr(vault.keyring, "set_password", lambda s, a, v: fake_kr.__setitem__((s, a), v))
    monkeypatch.setattr(vault.keyring, "delete_password", lambda s, a: fake_kr.pop((s, a), None))

    cfg = load_config(EXAMPLE_CONFIG_PATH)
    cfg.storage.credentials_file = str(tmp_path / "credentials.local.yaml")
    cfg.storage.vault_file = str(tmp_path / "credentials.local.enc")
    vault_path = Path(cfg.storage.vault_file)
    legacy_path = Path(cfg.storage.credentials_file)

    # 1. Start with legacy plaintext YAML entry
    save_portal_credentials("naukri", "naukri-user@example.com", "PlainTextSecret123!", cfg)
    assert "PlainTextSecret123!" in legacy_path.read_text(encoding="utf-8")

    # 2. Initialize dual-slot vault -> auto-migrates and scrubs legacy YAML
    st = setup_or_rotate_vault(cfg, "StrongPassphrase!99", remember_in_keyring=True)
    assert st["initialized"] is True
    assert st["unlocked"] is True
    assert st["keyring_slot_present"] is True
    assert st["migrated_legacy_count"] == 1
    assert stat.S_IMODE(vault_path.stat().st_mode) == 0o600
    assert "PlainTextSecret123!" not in vault_path.read_text(encoding="utf-8")
    assert "PlainTextSecret123!" not in legacy_path.read_text(encoding="utf-8")
    assert get_portal_credentials("naukri", cfg) == ("naukri-user@example.com", "PlainTextSecret123!")

    # 3. Clear RAM session -> OS keyring slot unlocks silently
    _SESSION_DEKS.clear()
    assert get_vault_status(cfg)["unlocked"] is True
    assert get_portal_credentials("naukri", cfg) == ("naukri-user@example.com", "PlainTextSecret123!")

    # 4. Simulate moving vault file to another macOS user (no keyring entry in new user's Keychain)
    _SESSION_DEKS.clear()
    fake_kr.clear()
    locked_status = get_vault_status(cfg)
    assert locked_status["locked"] is True
    cred_status = check_portal_credentials_status(cfg)
    assert cred_status["naukri"]["email_status"] == "LOCKED"
    assert cred_status["naukri"]["password_status"] == "LOCKED"
    assert cred_status["naukri"]["source"] == "encrypted_vault_locked"

    try:
        vault.get_vault_portals(cfg)
        raise AssertionError("Expected VaultLockedError when vault is locked")
    except VaultLockedError:
        pass

    # 5. Unlock once with Master Passphrase under new user -> caches new user's keyring slot
    unlocked = unlock_vault(cfg, "StrongPassphrase!99", remember_in_keyring=True)
    assert unlocked["unlocked"] is True
    assert unlocked["keyring_slot_present"] is True
    assert get_portal_credentials("naukri", cfg) == ("naukri-user@example.com", "PlainTextSecret123!")

    # 6. Lock with clear_keyring_slot=True removes OS keyring cache
    after_lock = lock_vault(cfg, clear_keyring_slot=True)
    assert after_lock["locked"] is True
    assert after_lock["keyring_slot_present"] is False


def test_vault_web_api_setup_unlock_and_locked_guards(tmp_path: Path, monkeypatch) -> None:
    from src import vault

    fake_kr: dict[tuple[str, str], str] = {}
    monkeypatch.setattr(vault, "_keyring_backend_ready", lambda: True)
    monkeypatch.setattr(vault.keyring, "get_password", lambda s, a: fake_kr.get((s, a)))
    monkeypatch.setattr(vault.keyring, "set_password", lambda s, a, v: fake_kr.__setitem__((s, a), v))
    monkeypatch.setattr(vault.keyring, "delete_password", lambda s, a: fake_kr.pop((s, a), None))

    cfg_copy = tmp_path / "config.yaml"
    shutil.copy(EXAMPLE_CONFIG_PATH, cfg_copy)
    raw = yaml.safe_load(cfg_copy.read_text(encoding="utf-8"))
    raw["storage"]["credentials_file"] = str(tmp_path / "credentials.local.yaml")
    raw["storage"]["vault_file"] = str(tmp_path / "credentials.local.enc")
    cfg_copy.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")

    app = create_app(config_path=cfg_copy, dry_run=True, db_path_override=tmp_path / "vault_api.db")
    client = TestClient(app)

    setup_res = client.post(
        "/api/vault/setup",
        json={"passphrase": "MyPortableVault#2026", "remember_in_keyring": False},
    )
    assert setup_res.status_code == 200
    assert setup_res.json()["vault_status"]["unlocked"] is True
    assert setup_res.json()["vault_status"]["keyring_slot_present"] is False

    save_res = client.put(
        "/api/credentials",
        json={"portal": "linkedin", "email": "s@example.com", "password": "SuperSecretLinkedIn#1"},
    )
    assert save_res.status_code == 200
    assert "SuperSecretLinkedIn#1" not in save_res.text
    assert save_res.json()["portal_credentials"]["linkedin"]["source"] == "encrypted_vault"

    lock_res = client.post("/api/vault/lock", json={"clear_keyring_slot": True})
    assert lock_res.status_code == 200
    assert lock_res.json()["vault_status"]["locked"] is True

    # Saving while locked returns 423 Locked
    blocked = client.put(
        "/api/credentials",
        json={"portal": "naukri", "email": "n@example.com", "password": "pw"},
    )
    assert blocked.status_code == 423

    # Test Sign-In while locked returns clean vault_locked status
    test_locked = client.post("/api/credentials/linkedin/test")
    assert test_locked.status_code == 200
    assert test_locked.json()["status"] == "vault_locked"

    # Unlock with passphrase restores access
    bad_unlock = client.post("/api/vault/unlock", json={"passphrase": "wrong"})
    assert bad_unlock.status_code == 400
    good_unlock = client.post(
        "/api/vault/unlock",
        json={"passphrase": "MyPortableVault#2026", "remember_in_keyring": True},
    )
    assert good_unlock.status_code == 200
    assert good_unlock.json()["portal_credentials"]["linkedin"]["password_status"] == "SET"
