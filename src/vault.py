"""Dual-slot envelope-encrypted credential vault (AES-256-GCM + scrypt passphrase + OS keyring)."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import threading
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any, TypeVar

import keyring
import yaml
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from keyring.errors import KeyringError

if TYPE_CHECKING:
    from src.config import AppConfig

KEYRING_SERVICE = "hermes-job-ops-vault"
SCRYPT_N = 16384
SCRYPT_R = 8
SCRYPT_P = 1
MIN_PASSPHRASE_LEN = 8

# In-memory DEK cache keyed by resolved vault Path (never written to disk plaintext)
_SESSION_DEKS: dict[Path, bytes] = {}
# Explicit session locks survive keychain auto-unlock until an explicit unlock.
_SESSION_LOCKED: set[Path] = set()
_VAULT_IO_LOCK = threading.Lock()
_T = TypeVar("_T")


class VaultLockedError(RuntimeError):
    """Raised when an encrypted vault exists but is locked in the current session/user."""


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii")


def _b64d(text: str) -> bytes:
    return base64.urlsafe_b64decode(text.encode("ascii"))


def _derive_passphrase_kek(passphrase: str, salt: bytes, n: int = SCRYPT_N, r: int = SCRYPT_R, p: int = SCRYPT_P) -> bytes:
    return hashlib.scrypt(passphrase.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=32)


def _wrap_dek(dek: bytes, kek: bytes, aad: bytes) -> dict[str, str]:
    nonce = os.urandom(12)
    ct = AESGCM(kek).encrypt(nonce, dek, aad)
    return {"nonce_b64": _b64e(nonce), "wrapped_dek_b64": _b64e(ct)}


def _unwrap_dek(slot: dict[str, Any], kek: bytes, aad: bytes) -> bytes:
    nonce = _b64d(str(slot["nonce_b64"]))
    ct = _b64d(str(slot["wrapped_dek_b64"]))
    return AESGCM(kek).decrypt(nonce, ct, aad)


def _keyring_backend_ready() -> bool:
    try:
        kr = keyring.get_keyring()
        name = f"{type(kr).__module__}.{type(kr).__name__}".lower()
        return "fail" not in name and "null" not in name
    except (KeyringError, RuntimeError, OSError):
        return False


def _keyring_get_kek(account: str) -> bytes | None:
    if not account or not _keyring_backend_ready():
        return None
    try:
        raw = keyring.get_password(KEYRING_SERVICE, account)
        if not raw:
            return None
        kek = _b64d(raw)
        return kek if len(kek) == 32 else None
    except (KeyringError, ValueError):
        return None


def _keyring_set_kek(account: str, kek: bytes) -> bool:
    if not account or not _keyring_backend_ready():
        return False
    try:
        keyring.set_password(KEYRING_SERVICE, account, _b64e(kek))
        return True
    except KeyringError:
        return False


def _keyring_delete_kek(account: str) -> None:
    if not account or not _keyring_backend_ready():
        return
    try:
        keyring.delete_password(KEYRING_SERVICE, account)
    except KeyringError:
        pass


def _resolve_vault_path(cfg: AppConfig) -> Path:
    from src.config import resolve_path

    return resolve_path(cfg.storage.vault_file)


def _resolve_legacy_cred_path(cfg: AppConfig) -> Path:
    from src.config import resolve_path

    return resolve_path(cfg.storage.credentials_file)


def _read_legacy_yaml_portals(cred_path: Path) -> dict[str, dict[str, str]]:
    if not cred_path.exists():
        return {}
    try:
        data = yaml.safe_load(cred_path.read_text(encoding="utf-8")) or {}
        portals = data.get("portals", {})
        if isinstance(portals, dict):
            return {
                str(k): {
                    "email": str(v.get("email", "") or ""),
                    "password": str(v.get("password", "") or ""),
                }
                for k, v in portals.items()
                if isinstance(v, dict) and (v.get("email") or v.get("password"))
            }
    except (OSError, yaml.YAMLError):
        return {}
    return {}


def _scrub_legacy_yaml_passwords(cred_path: Path) -> None:
    if not cred_path.exists():
        return
    scrubbed = {
        "migrated_to_vault": True,
        "portals": {},
    }
    cred_path.write_text(yaml.safe_dump(scrubbed, sort_keys=False), encoding="utf-8")
    os.chmod(cred_path, 0o600)


def load_vault_envelope(vault_path: Path) -> dict[str, Any] | None:
    if not vault_path.exists():
        return None
    try:
        data = json.loads(vault_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) and data.get("version") == 2 else None
    except (OSError, json.JSONDecodeError):
        return None


def _write_vault_envelope(vault_path: Path, env: dict[str, Any]) -> Path:
    vault_path.parent.mkdir(parents=True, exist_ok=True)
    vault_path.write_text(json.dumps(env, indent=2), encoding="utf-8")
    os.chmod(vault_path, 0o600)
    return vault_path


def _encrypt_vault_data(dek: bytes, data: dict[str, Any]) -> dict[str, str]:
    nonce = os.urandom(12)
    clean_payload = {
        "portals": data.get("portals", {}) if isinstance(data.get("portals"), dict) else {},
        "oauth": data.get("oauth", {}) if isinstance(data.get("oauth"), dict) else {},
        "providers": data.get("providers", {}) if isinstance(data.get("providers"), dict) else {},
    }
    plaintext = json.dumps(clean_payload, sort_keys=True).encode("utf-8")
    ct = AESGCM(dek).encrypt(nonce, plaintext, b"vault-payload-v2")
    return {"nonce_b64": _b64e(nonce), "ciphertext_b64": _b64e(ct)}


def _decrypt_vault_data(dek: bytes, payload: dict[str, Any]) -> dict[str, Any]:
    nonce = _b64d(str(payload["nonce_b64"]))
    ct = _b64d(str(payload["ciphertext_b64"]))
    raw = AESGCM(dek).decrypt(nonce, ct, b"vault-payload-v2")
    data = json.loads(raw.decode("utf-8"))
    raw_portals = data.get("portals", {})
    portals = (
        {
            str(k): {
                "email": str(v.get("email", "") or ""),
                "password": str(v.get("password", "") or ""),
            }
            for k, v in raw_portals.items()
            if isinstance(v, dict)
        }
        if isinstance(raw_portals, dict)
        else {}
    )
    raw_oauth = data.get("oauth", {})
    oauth = dict(raw_oauth) if isinstance(raw_oauth, dict) else {}
    raw_providers = data.get("providers", {})
    providers = dict(raw_providers) if isinstance(raw_providers, dict) else {}
    return {"portals": portals, "oauth": oauth, "providers": providers}


def _encrypt_payload(dek: bytes, portals: dict[str, dict[str, str]]) -> dict[str, str]:
    return _encrypt_vault_data(dek, {"portals": portals, "oauth": {}})


def _decrypt_payload(dek: bytes, payload: dict[str, Any]) -> dict[str, dict[str, str]]:
    return _decrypt_vault_data(dek, payload)["portals"]


def _mask_client_id(cid: str) -> str:
    clean = (cid or "").strip()
    if len(clean) <= 12:
        return "***" if clean else ""
    return f"{clean[:6]}...{clean[-6:]}"


def _build_oauth_meta(oauth: dict[str, Any]) -> dict[str, Any]:
    g = oauth.get("google") if isinstance(oauth.get("google"), dict) else {}
    cid = str(g.get("client_id", "") or "").strip()
    csec = str(g.get("client_secret", "") or "").strip()
    rtok = str(g.get("refresh_token", "") or "").strip()
    return {
        "google": {
            "client_configured": bool(cid and csec),
            "connected": bool(cid and csec and rtok),
            "client_id_masked": _mask_client_id(cid),
            "email": str(g.get("email", "") or ""),
        }
    }


def _try_resolve_dek(vault_path: Path, envelope: dict[str, Any]) -> bytes | None:
    resolved = vault_path.resolve()
    if resolved in _SESSION_LOCKED:
        return None
    cached = _SESSION_DEKS.get(resolved)
    if cached is not None:
        return cached
    kr_slot = envelope.get("keyring_slot")
    if isinstance(kr_slot, dict) and kr_slot.get("account"):
        kek = _keyring_get_kek(str(kr_slot["account"]))
        if kek is not None:
            try:
                dek = _unwrap_dek(kr_slot, kek, b"keyring-slot")
                # Sanity verify against payload tag
                _decrypt_vault_data(dek, envelope["payload"])
                _SESSION_DEKS[resolved] = dek
                return dek
            except (InvalidTag, KeyError, ValueError):
                return None
    return None


def _read_legacy_dotenv_provider_keys(cfg: AppConfig, env_path: Path | None = None) -> dict[str, tuple[str, str]]:
    """Read configured provider API keys sitting in local gitignored .env (never ~/.hermes/.env)."""
    from src.config import DEFAULT_ENV_PATH, dotenv_values

    target_env = env_path or DEFAULT_ENV_PATH
    if not target_env.exists():
        return {}
    dotenv_map = {k: v for k, v in dotenv_values(target_env).items() if v is not None}
    found: dict[str, tuple[str, str]] = {}
    for name, prov in cfg.providers.items():
        if not prov.key_env:
            continue
        val = (dotenv_map.get(prov.key_env, "") or "").strip()
        if val:
            found[name.strip().lower()] = (prov.key_env, val)
    return found


def _scrub_legacy_dotenv_provider_keys(target_env: Path, key_envs: list[str]) -> None:
    """Remove only migrated provider key_env entries from local .env, preserving all other entries."""
    from src.config import _update_dotenv_key

    if not target_env.exists() or not key_envs:
        return
    for key_env in key_envs:
        _update_dotenv_key(target_env, key_env, None)


def _sync_envelope_meta(env: dict[str, Any], data: dict[str, Any]) -> None:
    """Keep unencrypted non-secret vault index fields synchronized with payload keys."""
    portals = data.get("portals", {})
    providers = data.get("providers", {})
    oauth = data.get("oauth", {})
    env["portal_index"] = sorted(portals.keys()) if isinstance(portals, dict) else []
    env["provider_index"] = sorted(providers.keys()) if isinstance(providers, dict) else []
    env["oauth_meta"] = _build_oauth_meta(oauth if isinstance(oauth, dict) else {})


def _read_unlocked_vault_data(
    cfg: AppConfig,
    *,
    locked_message: str = "Encrypted credential vault is locked. Unlock with Master Passphrase first.",
) -> dict[str, Any] | None:
    """Return decrypted vault data when initialized and unlocked, None when uninitialized, or raise VaultLockedError."""
    vault_path = _resolve_vault_path(cfg)
    env = load_vault_envelope(vault_path)
    if env is None:
        return None
    dek = _try_resolve_dek(vault_path, env)
    if dek is None:
        raise VaultLockedError(locked_message)
    return _decrypt_vault_data(dek, env["payload"])


def _mutate_unlocked_vault(
    cfg: AppConfig,
    mutator: Callable[[dict[str, Any]], tuple[bool, _T]],
    *,
    missing_message: str = "Encrypted vault is not initialized.",
    missing_returns: _T | None = None,
    raise_if_missing: bool = True,
) -> _T:
    """Run an atomic read-modify-write against an unlocked encrypted vault."""
    vault_path = _resolve_vault_path(cfg)
    with _VAULT_IO_LOCK:
        env = load_vault_envelope(vault_path)
        if env is None:
            if raise_if_missing:
                raise FileNotFoundError(missing_message)
            return missing_returns  # type: ignore[return-value]
        dek = _try_resolve_dek(vault_path, env)
        if dek is None:
            raise VaultLockedError("Encrypted credential vault is locked. Unlock with Master Passphrase first.")
        data = _decrypt_vault_data(dek, env["payload"])
        changed, result = mutator(data)
        if changed:
            _sync_envelope_meta(env, data)
            env["payload"] = _encrypt_vault_data(dek, data)
            _write_vault_envelope(vault_path, env)
        return result


def _collect_legacy_migrations(
    cfg: AppConfig,
    data: dict[str, Any],
    cred_path: Path,
    env_path: Path | None,
) -> tuple[int, list[str]]:
    """Merge plaintext YAML portals and .env provider keys into payload without overwriting existing vault secrets."""
    legacy_portals = _read_legacy_yaml_portals(cred_path)
    for k, v in legacy_portals.items():
        data["portals"].setdefault(k, v)

    legacy_providers = _read_legacy_dotenv_provider_keys(cfg, env_path=env_path)
    migrated_key_envs: list[str] = []
    for pname, (key_env, val) in legacy_providers.items():
        data["providers"].setdefault(pname, val)
        migrated_key_envs.append(key_env)
    return len(legacy_portals), migrated_key_envs


def _scrub_migrated_sources(
    cred_path: Path,
    migrated_portals: int,
    env_path: Path | None,
    migrated_key_envs: list[str],
) -> None:
    """Scrub plaintext secrets only after the encrypted vault envelope has been safely written."""
    from src.config import DEFAULT_ENV_PATH

    if migrated_portals:
        _scrub_legacy_yaml_passwords(cred_path)
    if migrated_key_envs:
        _scrub_legacy_dotenv_provider_keys(env_path or DEFAULT_ENV_PATH, migrated_key_envs)


def _get_vault_index(cfg: AppConfig, index_key: str, payload_key: str) -> list[str]:
    vault_path = _resolve_vault_path(cfg)
    env = load_vault_envelope(vault_path)
    if env is None:
        return []
    idx = env.get(index_key)
    if isinstance(idx, list):
        return [str(x) for x in idx if str(x).strip()]
    # Fallback for older v2 envelopes lacking provider_index when unlocked
    dek = _try_resolve_dek(vault_path, env)
    if dek is not None:
        data = _decrypt_vault_data(dek, env["payload"])
        section = data.get(payload_key, {})
        if isinstance(section, dict):
            return sorted(str(k) for k in section.keys() if str(k).strip())
    return []


def get_vault_portal_index(cfg: AppConfig) -> list[str]:
    return _get_vault_index(cfg, "portal_index", "portals")


def get_vault_provider_index(cfg: AppConfig) -> list[str]:
    return _get_vault_index(cfg, "provider_index", "providers")


def get_vault_status(cfg: AppConfig, env_path: Path | None = None) -> dict[str, Any]:
    """Return non-secret encrypted vault readiness and key-slot metadata."""
    from src.config import to_repo_relative

    vault_path = _resolve_vault_path(cfg)
    cred_path = _resolve_legacy_cred_path(cfg)
    legacy_count = len(_read_legacy_yaml_portals(cred_path))
    legacy_provider_count = len(_read_legacy_dotenv_provider_keys(cfg, env_path=env_path))
    env = load_vault_envelope(vault_path)
    if env is None:
        return {
            "initialized": False,
            "unlocked": False,
            "locked": False,
            "keyring_slot_present": False,
            "keyring_available": _keyring_backend_ready(),
            "plaintext_legacy_count": legacy_count,
            "plaintext_provider_key_count": legacy_provider_count,
            "vault_file": to_repo_relative(vault_path),
            "portal_count": 0,
            "provider_key_count": 0,
            "oauth_meta": _build_oauth_meta({}),
        }
    dek = _try_resolve_dek(vault_path, env)
    unlocked = dek is not None
    kr_slot = env.get("keyring_slot")
    oauth_meta = env.get("oauth_meta") if isinstance(env.get("oauth_meta"), dict) else _build_oauth_meta({})
    provider_index = get_vault_provider_index(cfg)
    return {
        "initialized": True,
        "unlocked": unlocked,
        "locked": not unlocked,
        "keyring_slot_present": isinstance(kr_slot, dict) and bool(kr_slot.get("account")),
        "keyring_available": _keyring_backend_ready(),
        "plaintext_legacy_count": legacy_count,
        "plaintext_provider_key_count": legacy_provider_count,
        "vault_file": to_repo_relative(vault_path),
        "portal_count": len(env.get("portal_index", []) or []),
        "provider_key_count": len(provider_index),
        "oauth_meta": oauth_meta,
    }


def setup_or_rotate_vault(
    cfg: AppConfig,
    passphrase: str,
    *,
    current_passphrase: str | None = None,
    remember_in_keyring: bool = True,
    env_path: Path | None = None,
) -> dict[str, Any]:
    """Initialize encrypted vault (auto-migrating plaintext YAML & .env keys) or rotate its Master Passphrase."""
    if len(passphrase) < MIN_PASSPHRASE_LEN:
        raise ValueError(f"Vault passphrase must be at least {MIN_PASSPHRASE_LEN} characters.")

    vault_path = _resolve_vault_path(cfg)
    resolved = vault_path.resolve()
    cred_path = _resolve_legacy_cred_path(cfg)
    with _VAULT_IO_LOCK:
        existing_env = load_vault_envelope(vault_path)
        data: dict[str, Any] = {"portals": {}, "oauth": {}, "providers": {}}
        if existing_env is not None:
            dek = _try_resolve_dek(vault_path, existing_env)
            if dek is None:
                if not current_passphrase:
                    raise VaultLockedError("Existing vault is locked. Enter the current passphrase to rotate or unlock it.")
                salt_old = _b64d(str(existing_env["salt_b64"]))
                kek_old = _derive_passphrase_kek(
                    current_passphrase,
                    salt_old,
                    n=int(existing_env.get("scrypt_n", SCRYPT_N)),
                    r=int(existing_env.get("scrypt_r", SCRYPT_R)),
                    p=int(existing_env.get("scrypt_p", SCRYPT_P)),
                )
                try:
                    dek = _unwrap_dek(existing_env["passphrase_slot"], kek_old, b"passphrase-slot")
                except InvalidTag as exc:
                    raise ValueError("Current vault passphrase is incorrect.") from exc
            data = _decrypt_vault_data(dek, existing_env["payload"])
            old_kr = existing_env.get("keyring_slot")
            if isinstance(old_kr, dict) and old_kr.get("account"):
                _keyring_delete_kek(str(old_kr["account"]))
        else:
            dek = os.urandom(32)

        migrated_portals, migrated_key_envs = _collect_legacy_migrations(cfg, data, cred_path, env_path)

        salt = os.urandom(16)
        kek_pass = _derive_passphrase_kek(passphrase, salt)
        passphrase_slot = _wrap_dek(dek, kek_pass, b"passphrase-slot")

        keyring_slot: dict[str, str] | None = None
        if remember_in_keyring:
            account_id = f"vault-{uuid.uuid4().hex[:16]}"
            kek_kr = os.urandom(32)
            if _keyring_set_kek(account_id, kek_kr):
                keyring_slot = {
                    "service": KEYRING_SERVICE,
                    "account": account_id,
                    **_wrap_dek(dek, kek_kr, b"keyring-slot"),
                }

        new_env: dict[str, Any] = {
            "version": 2,
            "kdf": "scrypt",
            "salt_b64": _b64e(salt),
            "scrypt_n": SCRYPT_N,
            "scrypt_r": SCRYPT_R,
            "scrypt_p": SCRYPT_P,
            "passphrase_slot": passphrase_slot,
            "keyring_slot": keyring_slot,
            "payload": _encrypt_vault_data(dek, data),
        }
        _sync_envelope_meta(new_env, data)
        _write_vault_envelope(vault_path, new_env)
        _SESSION_LOCKED.discard(resolved)
        _SESSION_DEKS[resolved] = dek
        _scrub_migrated_sources(cred_path, migrated_portals, env_path, migrated_key_envs)

        status = get_vault_status(cfg, env_path=env_path)
        status["migrated_legacy_count"] = migrated_portals
        status["migrated_provider_count"] = len(migrated_key_envs)
        return status


def unlock_vault(
    cfg: AppConfig,
    passphrase: str,
    *,
    remember_in_keyring: bool = True,
    env_path: Path | None = None,
) -> dict[str, Any]:
    """Unlock an existing encrypted vault with Master Passphrase (and optionally cache in current user's keyring)."""
    vault_path = _resolve_vault_path(cfg)
    resolved = vault_path.resolve()
    cred_path = _resolve_legacy_cred_path(cfg)
    with _VAULT_IO_LOCK:
        env = load_vault_envelope(vault_path)
        if env is None:
            raise FileNotFoundError("Encrypted vault is not initialized yet. Set a Master Passphrase first.")

        salt = _b64d(str(env["salt_b64"]))
        kek = _derive_passphrase_kek(
            passphrase,
            salt,
            n=int(env.get("scrypt_n", SCRYPT_N)),
            r=int(env.get("scrypt_r", SCRYPT_R)),
            p=int(env.get("scrypt_p", SCRYPT_P)),
        )
        try:
            dek = _unwrap_dek(env["passphrase_slot"], kek, b"passphrase-slot")
            data = _decrypt_vault_data(dek, env["payload"])
        except InvalidTag as exc:
            raise ValueError("Invalid vault passphrase.") from exc

        env_dirty = False
        if remember_in_keyring and _keyring_backend_ready():
            old_kr = env.get("keyring_slot")
            account_id = (
                str(old_kr["account"])
                if isinstance(old_kr, dict) and old_kr.get("account")
                else f"vault-{uuid.uuid4().hex[:16]}"
            )
            kek_kr = os.urandom(32)
            if _keyring_set_kek(account_id, kek_kr):
                env["keyring_slot"] = {
                    "service": KEYRING_SERVICE,
                    "account": account_id,
                    **_wrap_dek(dek, kek_kr, b"keyring-slot"),
                }
                env_dirty = True

        migrated_portals, migrated_key_envs = _collect_legacy_migrations(cfg, data, cred_path, env_path)
        if migrated_portals or migrated_key_envs or "provider_index" not in env:
            env["payload"] = _encrypt_vault_data(dek, data)
            _sync_envelope_meta(env, data)
            env_dirty = True

        if env_dirty:
            _write_vault_envelope(vault_path, env)

        _SESSION_LOCKED.discard(resolved)
        _SESSION_DEKS[resolved] = dek
        _scrub_migrated_sources(cred_path, migrated_portals, env_path, migrated_key_envs)

    status = get_vault_status(cfg, env_path=env_path)
    status["migrated_legacy_count"] = migrated_portals
    status["migrated_provider_count"] = len(migrated_key_envs)
    return status


def lock_vault(cfg: AppConfig, *, clear_keyring_slot: bool = False, env_path: Path | None = None) -> dict[str, Any]:
    """Lock the vault in RAM (including cached OAuth access tokens) and optionally clear OS Keyring slot."""
    from src.google_oauth import clear_google_access_token_cache

    vault_path = _resolve_vault_path(cfg)
    with _VAULT_IO_LOCK:
        _SESSION_DEKS.pop(vault_path.resolve(), None)
        _SESSION_LOCKED.add(vault_path.resolve())
        clear_google_access_token_cache(vault_path)
        if clear_keyring_slot:
            env = load_vault_envelope(vault_path)
            if env is not None:
                kr_slot = env.get("keyring_slot")
                if isinstance(kr_slot, dict) and kr_slot.get("account"):
                    _keyring_delete_kek(str(kr_slot["account"]))
                env["keyring_slot"] = None
                _write_vault_envelope(vault_path, env)
    return get_vault_status(cfg, env_path=env_path)


def get_vault_portals(cfg: AppConfig) -> dict[str, dict[str, str]]:
    """Decrypt and return portal credentials map from vault if initialized (empty dict if not initialized)."""
    data = _read_unlocked_vault_data(
        cfg,
        locked_message="Encrypted credential vault is locked. Unlock with Master Passphrase in Tab 5 or CLI.",
    )
    return data["portals"] if data is not None else {}


def upsert_vault_portal(cfg: AppConfig, slug: str, email: str, password: str) -> Path:
    """Insert or update a portal entry inside an unlocked encrypted vault."""
    vault_path = _resolve_vault_path(cfg)

    def _mutate(data: dict[str, Any]) -> tuple[bool, Path]:
        data["portals"][slug] = {"email": email.strip(), "password": password}
        return True, vault_path

    return _mutate_unlocked_vault(cfg, _mutate)


def delete_vault_portal(cfg: AppConfig, slug: str) -> bool:
    """Delete a portal entry from an unlocked encrypted vault."""

    def _mutate(data: dict[str, Any]) -> tuple[bool, bool]:
        if slug not in data["portals"]:
            return False, False
        del data["portals"][slug]
        return True, True

    return _mutate_unlocked_vault(cfg, _mutate, missing_returns=False, raise_if_missing=False)


def get_google_oauth_creds(cfg: AppConfig) -> dict[str, Any] | None:
    """Return decrypted Google OAuth credentials dict from vault, or None if not configured."""
    data = _read_unlocked_vault_data(cfg)
    if data is None:
        return None
    g = data["oauth"].get("google")
    return dict(g) if isinstance(g, dict) and g else None


def save_google_oauth_creds(cfg: AppConfig, google_creds: dict[str, Any]) -> Path:
    """Persist Google OAuth client/token payload inside an unlocked encrypted vault."""
    vault_path = _resolve_vault_path(cfg)

    def _mutate(data: dict[str, Any]) -> tuple[bool, Path]:
        data["oauth"]["google"] = dict(google_creds)
        return True, vault_path

    return _mutate_unlocked_vault(
        cfg,
        _mutate,
        missing_message="Encrypted vault is not initialized. Set a Master Passphrase first.",
    )


def clear_google_oauth_creds(cfg: AppConfig) -> bool:
    """Remove stored Google OAuth credentials from the encrypted vault."""

    def _mutate(data: dict[str, Any]) -> tuple[bool, bool]:
        if "google" not in data["oauth"]:
            return False, False
        del data["oauth"]["google"]
        return True, True

    return _mutate_unlocked_vault(cfg, _mutate, missing_returns=False, raise_if_missing=False)


def upsert_vault_provider_key(cfg: AppConfig, provider_name: str, api_key: str) -> Path:
    """Insert or update an AI provider key inside an unlocked encrypted vault."""
    cleaned = api_key.strip()
    if not cleaned or any(c in api_key for c in ("\n", "\r")):
        raise ValueError("Invalid API key.")
    vault_path = _resolve_vault_path(cfg)
    normalized_name = provider_name.strip().lower()

    def _mutate(data: dict[str, Any]) -> tuple[bool, Path]:
        data["providers"][normalized_name] = cleaned
        return True, vault_path

    return _mutate_unlocked_vault(cfg, _mutate)


def get_vault_provider_key(cfg: AppConfig, provider_name: str) -> str | None:
    """Return one decrypted provider key, or None when absent."""
    data = _read_unlocked_vault_data(cfg)
    if data is None:
        return None
    normalized_name = provider_name.strip().lower()
    return data.get("providers", {}).get(normalized_name)


def delete_vault_provider_key(cfg: AppConfig, provider_name: str) -> bool:
    """Delete one provider key from an unlocked encrypted vault."""
    normalized_name = provider_name.strip().lower()

    def _mutate(data: dict[str, Any]) -> tuple[bool, bool]:
        if normalized_name not in data.get("providers", {}):
            return False, False
        del data["providers"][normalized_name]
        return True, True

    return _mutate_unlocked_vault(cfg, _mutate, missing_returns=False, raise_if_missing=False)
