"""Configuration, secret status inspection, and local-only credential helpers."""

from __future__ import annotations

import os
import re
import shutil
from pathlib import Path
from typing import Any, Literal

import httpx
import yaml
from dotenv import dotenv_values
from pydantic import BaseModel, Field

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = REPO_ROOT / "config" / "config.yaml"
EXAMPLE_CONFIG_PATH = REPO_ROOT / "config" / "config.example.yaml"
DEFAULT_ENV_PATH = REPO_ROOT / ".env"


class ProviderConfig(BaseModel):
    label: str
    transport: str = "openai_compatible"
    base_url: str = ""
    key_env: str = ""
    allow_empty_key: bool = False
    timeout_seconds: int = 60
    models: list[str] = Field(default_factory=list)


class TierConfig(BaseModel):
    primary: str
    fallback_chain: list[str] = Field(default_factory=list)
    max_tokens: int = 4096
    temperature: float = 0.2


class StepOverrideConfig(BaseModel):
    tier: str = "worker"
    primary: str | None = None
    fallback_chain: list[str] = Field(default_factory=list)
    max_tokens: int | None = None


class EscalationConfig(BaseModel):
    ats_multi_req_collision: bool = True
    borderline_fit_min: float = 6.0
    borderline_fit_max: float = 7.5
    review_score_below: float = 7.0


class ModelPrice(BaseModel):
    input: float = 1.0
    output: float = 3.0


class BudgetConfig(BaseModel):
    enabled: bool = True
    daily_usd_cap: float = 5.0
    monthly_usd_cap: float = 50.0
    max_tokens_per_job: int = 40000
    soft_downgrade_pct: float = 0.80
    downgrade_model: str = "9router/ag/gemini-3.8-flash"
    downgrade_fallback_chain: list[str] = Field(
        default_factory=lambda: ["gemini/gemini-2.5-flash", "openai/gpt-4.1-mini"]
    )
    hard_stop_at_cap: bool = True
    pricing_per_1m_usd: dict[str, ModelPrice] = Field(
        default_factory=lambda: {
            "ag/gemini-3.8-flash": ModelPrice(input=0.15, output=0.60),
            "gemini-2.5-flash": ModelPrice(input=0.15, output=0.60),
            "gpt-4.1-mini": ModelPrice(input=0.40, output=1.60),
            "ag/claude-sonnet-4-6": ModelPrice(input=3.00, output=15.00),
            "claude-sonnet-4-6": ModelPrice(input=3.00, output=15.00),
            "ag/claude-opus-4-6-thinking": ModelPrice(input=15.00, output=75.00),
            "claude-opus-4-6": ModelPrice(input=15.00, output=75.00),
            "gemini-2.5-pro": ModelPrice(input=1.25, output=10.00),
            "o3": ModelPrice(input=10.00, output=40.00),
            "oc/deepseek-v4.1-flash-free": ModelPrice(input=0.0, output=0.0),
            "oc/mimo-v2.6-flash-free": ModelPrice(input=0.0, output=0.0),
            "oc/nemotron-3.5-super-vl-free": ModelPrice(input=0.0, output=0.0),
            "oc/nemotron-3.5-lightning-free": ModelPrice(input=0.0, output=0.0),
            "oc/hy4-flash-free": ModelPrice(input=0.0, output=0.0),
            "oc/big-pickle": ModelPrice(input=0.0, output=0.0),
            "oc/iceman-free": ModelPrice(input=0.0, output=0.0),
            "mmf/mimo-auto": ModelPrice(input=0.0, output=0.0),
            "mock-worker": ModelPrice(input=0.0, output=0.0),
            "mock-advisor": ModelPrice(input=0.0, output=0.0),
        }
    )


class ReviewGateConfig(BaseModel):
    review_threshold: float = 7.0
    max_review_loops: int = 2
    banned_phrases: list[str] = Field(
        default_factory=lambda: [
            "results-driven",
            "dynamic",
            "passionate about",
            "tapestry",
            "testament to",
            "synergy",
            "delve",
        ]
    )


class LocationRule(BaseModel):
    mode: str
    keywords: list[str] = Field(default_factory=list)
    priority_rank: int = 1
    weight_bonus: float = 0.0


class CandidateConfig(BaseModel):
    master_cv_local_fallback: str = "examples/sample_master_cv.docx"
    target_roles: list[str] = Field(default_factory=list)
    archetypes: list[str] = Field(default_factory=list)
    min_years_experience: int = 8
    availability_note: str = "Available from configured notice end date"
    location_hierarchy: list[LocationRule] = Field(default_factory=list)
    downrank_5day_onsite: bool = True


class PortalConfig(BaseModel):
    enabled: bool = True
    driver: str = "bs4"
    fallback_driver: str = "ego-lite"
    auth_mode: str = "public"
    credentials_env_prefix: str = ""
    ego_space: str = ""
    search_urls: list[str] = Field(default_factory=list)
    rate_limit_rpm: int = 15
    multi_req_ats_platforms: list[str] = Field(default_factory=list)
    allow_submit: bool = False


class GoogleDriveConfig(BaseModel):
    master_prompt_title: str = "Daily_Job_Application_Master_Prompt.md"
    master_prompt_id_env: str = "GDRIVE_MASTER_PROMPT_ID"
    master_cv_title: str = "Master_CV_Template.docx"
    master_cv_id_env: str = "GDRIVE_MASTER_CV_ID"
    applications_folder_title: str = "job_applications"
    applications_folder_id_env: str = "GDRIVE_APPLICATIONS_FOLDER_ID"
    tracker_sheet_title: str = "Job Application Tracker - 2026"
    tracker_sheet_id_env: str = "GSHEET_TRACKER_ID"
    tracker_tab: str = "Job Applications"
    tracker_append_range: str = "Job Applications!B22:I200"
    reports_sheet_title: str = "QA Leadership Job Reports - 2026"
    reports_sheet_id_env: str = "GSHEET_REPORTS_ID"
    reports_sync_tab: str = "Tracker Sync"
    reports_template_tab: str = "Report Template"
    reports_dashboard_tab: str = "Dashboard"
    preserve_dashboard_charts: bool = True
    drive_native: bool = True
    auto_sync_on_pass: bool = True
    cleanup_local_after_sync: bool = False
    sync_reports_workbook: bool = True
    drive_cache_dir: str = "data/.drive_cache"
    backend: Literal["auto", "cli", "api"] = "auto"


class AppSection(BaseModel):
    name: str = "Agentic Job Ops"
    dry_run: bool = False
    timezone: str = "Asia/Kolkata"
    candidate_slug: str = "Candidate_Name"


class WebUISection(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8420


class StorageSection(BaseModel):
    db_path: str = "data/state.db"
    staging_dir: str = "staging"
    log_file: str = "data/logs/events.jsonl"
    credentials_file: str = "config/credentials.local.yaml"
    vault_file: str = "config/credentials.local.enc"
    memory_file: str = "MEMORY.md"
    user_file: str = "USER.md"


class AppConfig(BaseModel):
    app: AppSection = Field(default_factory=AppSection)
    web_ui: WebUISection = Field(default_factory=WebUISection)
    storage: StorageSection = Field(default_factory=StorageSection)
    providers: dict[str, ProviderConfig] = Field(default_factory=dict)
    tiers: dict[str, TierConfig] = Field(default_factory=dict)
    steps: dict[str, StepOverrideConfig] = Field(default_factory=dict)
    budget: BudgetConfig = Field(default_factory=BudgetConfig)
    escalation: EscalationConfig = Field(default_factory=EscalationConfig)
    review_gate: ReviewGateConfig = Field(default_factory=ReviewGateConfig)
    candidate: CandidateConfig = Field(default_factory=CandidateConfig)
    portals: dict[str, PortalConfig] = Field(default_factory=dict)
    google_drive: GoogleDriveConfig = Field(default_factory=GoogleDriveConfig)


def load_env_dict(env_path: Path | None = None) -> dict[str, str]:
    """Load merged environment variables without mutating process env unnecessarily."""
    merged: dict[str, str] = {}
    hermes_env = Path.home() / ".hermes" / ".env"
    if hermes_env.exists():
        for k, v in dotenv_values(hermes_env).items():
            if v is not None:
                merged[k] = v
    target_env = env_path or DEFAULT_ENV_PATH
    if target_env.exists():
        for k, v in dotenv_values(target_env).items():
            if v is not None:
                merged[k] = v
    for k, v in os.environ.items():
        merged[k] = v
    return merged


def resolve_config_path(config_path: Path | None = None) -> Path:
    if config_path is not None:
        return config_path
    if DEFAULT_CONFIG_PATH.exists():
        return DEFAULT_CONFIG_PATH
    return EXAMPLE_CONFIG_PATH


def load_config(config_path: Path | None = None, env_path: Path | None = None) -> AppConfig:
    """Load and validate config YAML, applying safe env overrides (no secret storage)."""
    path = resolve_config_path(config_path)
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    cfg = AppConfig.model_validate(raw)
    env = load_env_dict(env_path)
    if env.get("CANDIDATE_SLUG"):
        cfg.app.candidate_slug = env["CANDIDATE_SLUG"]
    return cfg


def resolve_path(rel_or_abs: str, root: Path = REPO_ROOT) -> Path:
    p = Path(rel_or_abs)
    return p if p.is_absolute() else (root / p)


def to_repo_relative(path: Path, root: Path = REPO_ROOT) -> str:
    """Store paths relative to REPO_ROOT when possible for portability."""
    resolved = path.resolve()
    root_resolved = root.resolve()
    if root_resolved in resolved.parents:
        return str(resolved.relative_to(root_resolved))
    return str(path)


def ensure_within_dir(target: Path, allowed_root: Path) -> Path:
    """Prevent path traversal outside an allowed directory."""
    resolved_target = target.resolve()
    resolved_root = allowed_root.resolve()
    if resolved_target != resolved_root and resolved_root not in resolved_target.parents:
        raise PermissionError(f"Path '{resolved_target}' escapes allowed directory '{resolved_root}'.")
    return resolved_target


def probe_9router(base_url: str = "http://localhost:20128/v1", timeout: float = 1.5) -> tuple[bool, list[str]]:
    """Check whether local 9Router gateway is reachable and return advertised model IDs."""
    url = base_url.rstrip("/") + "/models"
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.get(url)
            if resp.status_code == 200:
                data = resp.json()
                models = [m["id"] for m in data.get("data", []) if isinstance(m, dict) and "id" in m]
                return True, models
    except (httpx.HTTPError, ValueError) as exc:
        _ = exc
    return False, []


def _read_single_dotenv_key(env_file: Path, key: str) -> str:
    if not key or not env_file.exists():
        return ""
    values = dotenv_values(env_file)
    return (values.get(key) or "").strip()


def resolve_provider_api_key(
    provider_name: str,
    cfg: AppConfig,
    env_path: Path | None = None,
) -> tuple[str, str]:
    """Resolve (api_key, source) lazily at use time without caching or logging secrets.

    Precedence: shell_env > encrypted_vault > local .env (dotenv) > ~/.hermes/.env (hermes_env).
    """
    from src.vault import VaultLockedError, get_vault_provider_index, get_vault_provider_key

    pname = provider_name.strip().lower()
    prov = cfg.providers.get(pname)
    if prov is None or not prov.key_env:
        return "", "none"

    shell_val = (os.environ.get(prov.key_env, "") or "").strip()
    if shell_val:
        return shell_val, "shell_env"

    try:
        vault_val = get_vault_provider_key(cfg, pname)
        if vault_val:
            return vault_val.strip(), "encrypted_vault"
    except VaultLockedError:
        if pname in get_vault_provider_index(cfg):
            return "", "encrypted_vault_locked"

    target_env = env_path or DEFAULT_ENV_PATH
    dotenv_val = _read_single_dotenv_key(target_env, prov.key_env)
    if dotenv_val:
        return dotenv_val, "dotenv"

    hermes_val = _read_single_dotenv_key(Path.home() / ".hermes" / ".env", prov.key_env)
    if hermes_val:
        return hermes_val, "hermes_env"

    return "", "none"


def check_provider_health(cfg: AppConfig, env_path: Path | None = None) -> dict[str, dict[str, Any]]:
    """Return non-secret provider readiness (SET / NOT SET / LOCKED / REACHABLE)."""
    status: dict[str, dict[str, Any]] = {}
    for name, prov in cfg.providers.items():
        api_key, key_source = resolve_provider_api_key(name, cfg, env_path=env_path)
        key_set = bool(api_key)
        is_locked = key_source == "encrypted_vault_locked"

        reachable: bool | None = None
        live_models: list[str] = []
        if name == "9router" or "localhost" in prov.base_url or "127.0.0.1" in prov.base_url:
            reachable, live_models = probe_9router(prov.base_url)
        key_ok = key_set or prov.allow_empty_key
        ready = (
            False
            if is_locked
            else (
                prov.transport == "mock"
                or (reachable is True and key_ok)
                or (key_set and (reachable is not False))
            )
        )
        status[name] = {
            "label": prov.label,
            "transport": prov.transport,
            "base_url": prov.base_url,
            "key_env": prov.key_env or None,
            "key_status": (
                "LOCKED"
                if is_locked
                else ("SET" if key_set else ("NOT_REQUIRED" if prov.allow_empty_key else "NOT SET"))
            ),
            "key_source": key_source,
            "reachable": reachable,
            "ready": ready,
            "models": live_models if live_models else prov.models,
        }
    return status


def _load_local_credentials_file(cfg: AppConfig) -> dict[str, dict[str, str]]:
    cred_path = resolve_path(cfg.storage.credentials_file)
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
                if isinstance(v, dict)
            }
    except (OSError, yaml.YAMLError):
        return {}
    return {}


def get_portal_credentials(
    portal_name: str,
    cfg: AppConfig,
    env_path: Path | None = None,
) -> tuple[str, str]:
    """Read local-only portal credentials from env, encrypted vault, or legacy YAML. NEVER pass to LLMs or logs."""
    from src.vault import VaultLockedError, get_vault_portals

    env = load_env_dict(env_path)
    prefix = (cfg.portals.get(portal_name).credentials_env_prefix if portal_name in cfg.portals else "") or portal_name.upper()
    email = env.get(f"{prefix}_EMAIL", "").strip()
    password = env.get(f"{prefix}_PASSWORD", "").strip()
    if email and password:
        return email, password

    vault_creds: dict[str, str] = {}
    try:
        vault_creds = get_vault_portals(cfg).get(portal_name, {})
    except VaultLockedError:
        vault_creds = {}
    if vault_creds.get("email") and vault_creds.get("password"):
        return (
            email or str(vault_creds.get("email", "")).strip(),
            password or str(vault_creds.get("password", "")).strip(),
        )

    file_creds = _load_local_credentials_file(cfg).get(portal_name, {})
    return (
        email or file_creds.get("email", "").strip(),
        password or file_creds.get("password", "").strip(),
    )


def check_portal_credentials_status(cfg: AppConfig, env_path: Path | None = None) -> dict[str, dict[str, str]]:
    """Return ONLY SET / NOT SET / LOCKED status for portal credentials — never return secrets."""
    from src.vault import VaultLockedError, get_vault_portal_index, get_vault_portals

    env = load_env_dict(env_path)
    file_creds = _load_local_credentials_file(cfg)
    vault_locked = False
    vault_portals: dict[str, dict[str, str]] = {}
    vault_index = set(get_vault_portal_index(cfg))
    try:
        vault_portals = get_vault_portals(cfg)
        vault_index |= set(vault_portals.keys())
    except VaultLockedError:
        vault_locked = True

    file_portals = set(file_creds.keys()) | vault_index
    configured_portals = {
        name for name, p in cfg.portals.items() if p.auth_mode != "public" or name in file_portals
    }
    all_names = sorted(configured_portals | file_portals | {"linkedin", "naukri", "indeed"})
    result: dict[str, dict[str, str]] = {}
    for portal_name in all_names:
        prefix = (cfg.portals.get(portal_name).credentials_env_prefix if portal_name in cfg.portals else "") or portal_name.upper()
        e_env = env.get(f"{prefix}_EMAIL", "").strip()
        p_env = env.get(f"{prefix}_PASSWORD", "").strip()
        if e_env and p_env:
            result[portal_name] = {"email_status": "SET", "password_status": "SET", "source": "env"}
            continue
        if portal_name in vault_portals and vault_portals[portal_name].get("password"):
            result[portal_name] = {
                "email_status": "SET" if vault_portals[portal_name].get("email") else "NOT SET",
                "password_status": "SET",
                "source": "encrypted_vault",
            }
            continue
        if vault_locked and portal_name in vault_index:
            result[portal_name] = {
                "email_status": "LOCKED",
                "password_status": "LOCKED",
                "source": "encrypted_vault_locked",
            }
            continue
        leg = file_creds.get(portal_name, {})
        email = e_env or leg.get("email", "").strip()
        password = p_env or leg.get("password", "").strip()
        result[portal_name] = {
            "email_status": "SET" if email else "NOT SET",
            "password_status": "SET" if password else "NOT SET",
            "source": "local_yaml_plaintext" if (email and password) else "none",
        }
    return result


def _prepare_vault_for_write(
    cfg: AppConfig,
    *,
    passphrase: str | None,
    remember_in_keyring: bool,
    env_path: Path | None = None,
) -> bool:
    """Ensure vault is initialized/unlocked when passphrase is supplied; return whether vault envelope exists."""
    from src.vault import load_vault_envelope, setup_or_rotate_vault, unlock_vault

    vault_path = resolve_path(cfg.storage.vault_file)
    exists = load_vault_envelope(vault_path) is not None
    if passphrase:
        if not exists:
            setup_or_rotate_vault(cfg, passphrase, remember_in_keyring=remember_in_keyring, env_path=env_path)
        else:
            unlock_vault(cfg, passphrase, remember_in_keyring=remember_in_keyring, env_path=env_path)
        return True
    return exists


def save_portal_credentials(
    portal_name: str,
    email: str,
    password: str,
    cfg: AppConfig,
    *,
    passphrase: str | None = None,
    remember_in_keyring: bool = True,
) -> Path:
    """Persist portal credentials in encrypted vault (when initialized/passphrase given) or local YAML fallback (0600)."""
    from src.vault import upsert_vault_portal

    slug = re.sub(r"[^a-z0-9_]+", "_", portal_name.strip().lower()).strip("_")
    if not slug:
        raise ValueError("Invalid portal name.")
    if not email.strip() or not password:
        raise ValueError("Both email/username and password are required.")

    if _prepare_vault_for_write(cfg, passphrase=passphrase, remember_in_keyring=remember_in_keyring):
        return upsert_vault_portal(cfg, slug, email.strip(), password)

    cred_path = resolve_path(cfg.storage.credentials_file)
    cred_path.parent.mkdir(parents=True, exist_ok=True)
    existing: dict[str, Any] = {}
    if cred_path.exists():
        try:
            existing = yaml.safe_load(cred_path.read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError):
            existing = {}

    portals_block = existing.get("portals")
    if not isinstance(portals_block, dict):
        portals_block = {}
    portals_block[slug] = {
        "email": email.strip(),
        "password": password,
    }
    existing["portals"] = portals_block
    cred_path.write_text(yaml.safe_dump(existing, sort_keys=False), encoding="utf-8")
    os.chmod(cred_path, 0o600)
    return cred_path


def delete_portal_credentials(portal_name: str, cfg: AppConfig) -> bool:
    """Remove locally stored credentials from encrypted vault and/or legacy credentials.local.yaml."""
    from src.vault import delete_vault_portal, load_vault_envelope

    slug = re.sub(r"[^a-z0-9_]+", "_", portal_name.strip().lower()).strip("_")
    removed = False
    vault_path = resolve_path(cfg.storage.vault_file)
    if load_vault_envelope(vault_path) is not None:
        removed = delete_vault_portal(cfg, slug) or removed

    cred_path = resolve_path(cfg.storage.credentials_file)
    if cred_path.exists():
        existing = yaml.safe_load(cred_path.read_text(encoding="utf-8")) or {}
        portals_block = existing.get("portals")
        if isinstance(portals_block, dict) and slug in portals_block:
            del portals_block[slug]
            existing["portals"] = portals_block
            cred_path.write_text(yaml.safe_dump(existing, sort_keys=False), encoding="utf-8")
            os.chmod(cred_path, 0o600)
            removed = True
    return removed


def upsert_portal_config(
    portal_name: str,
    portal_cfg: PortalConfig,
    cfg: AppConfig,
    config_path: Path | None = None,
) -> tuple[str, AppConfig]:
    """Add or update a scrape portal in local gitignored config.yaml."""
    slug = re.sub(r"[^a-z0-9_]+", "_", portal_name.strip().lower()).strip("_")
    if not slug:
        raise ValueError("Invalid portal name; use letters, digits, or underscores.")
    if portal_cfg.driver not in ("ego-lite", "bs4"):
        raise ValueError("Portal driver must be 'ego-lite' or 'bs4'.")
    if portal_cfg.fallback_driver not in ("ego-lite", "bs4"):
        raise ValueError("Fallback driver must be 'ego-lite' or 'bs4'.")

    cfg.portals[slug] = portal_cfg
    target = config_path or DEFAULT_CONFIG_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(yaml.safe_dump(cfg.model_dump(), sort_keys=False), encoding="utf-8")
    return slug, cfg


def delete_portal_config(
    portal_name: str,
    cfg: AppConfig,
    config_path: Path | None = None,
) -> bool:
    """Delete a custom portal from local config.yaml."""
    slug = re.sub(r"[^a-z0-9_]+", "_", portal_name.strip().lower()).strip("_")
    if slug not in cfg.portals:
        return False
    del cfg.portals[slug]
    target = config_path or DEFAULT_CONFIG_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(yaml.safe_dump(cfg.model_dump(), sort_keys=False), encoding="utf-8")
    return True


def resolve_google_backend(cfg: AppConfig) -> Literal["cli", "api"]:
    """Choose Google Drive/Sheets transport: 'cli' (Antigravity shims) or 'api' (direct OAuth REST)."""
    configured = cfg.google_drive.backend
    if configured == "cli":
        return "cli"
    if configured == "api":
        return "api"
    return "cli" if (shutil.which("gdrive") and shutil.which("gsheets")) else "api"


def save_google_backend(
    backend: str,
    cfg: AppConfig,
    config_path: Path | None = None,
) -> AppConfig:
    """Persist google_drive.backend ('auto' | 'cli' | 'api') to local config.yaml."""
    clean = backend.strip().lower()
    if clean not in ("auto", "cli", "api"):
        raise ValueError("Google backend must be 'auto', 'cli', or 'api'.")
    cfg.google_drive.backend = clean  # type: ignore[assignment]
    target = config_path or DEFAULT_CONFIG_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(yaml.safe_dump(cfg.model_dump(), sort_keys=False), encoding="utf-8")
    return cfg


def redact_config_for_ui(cfg: AppConfig, env_path: Path | None = None) -> dict[str, Any]:
    """Return config representation safe for UI/API inspection (no secret values)."""
    from src.google_oauth import get_google_oauth_status
    from src.vault import get_vault_status

    data = cfg.model_dump()
    data["provider_health"] = check_provider_health(cfg, env_path=env_path)
    data["portal_credentials_status"] = check_portal_credentials_status(cfg, env_path=env_path)
    data["vault_status"] = get_vault_status(cfg, env_path=env_path)
    data["google_oauth_status"] = get_google_oauth_status(cfg)
    return data


def _update_dotenv_key(target_env: Path, key: str, value: str | None) -> None:
    """Safely update or delete a single KEY=value entry in local gitignored .env (chmod 600)."""
    target_env.parent.mkdir(parents=True, exist_ok=True)
    lines = target_env.read_text(encoding="utf-8").splitlines() if target_env.exists() else []
    new_lines: list[str] = []
    replaced = False
    prefix = f"{key}="
    for line in lines:
        stripped = line.lstrip()
        if stripped.startswith(prefix):
            replaced = True
            if value is not None:
                new_lines.append(f"{key}={value}")
        else:
            new_lines.append(line)
    if not replaced and value is not None:
        new_lines.append(f"{key}={value}")
    target_env.write_text("\n".join(new_lines) + ("\n" if new_lines else ""), encoding="utf-8")
    os.chmod(target_env, 0o600)


def save_provider_api_key(
    provider_name: str,
    api_key: str,
    cfg: AppConfig,
    passphrase: str | None = None,
    remember_in_keyring: bool = True,
    env_path: Path | None = None,
) -> tuple[str, Path]:
    """Persist an AI provider API key in encrypted vault (when initialized/passphrase given) or .env fallback (0600)."""
    from src.vault import upsert_vault_provider_key

    pname = provider_name.strip().lower()
    if pname not in cfg.providers:
        raise ValueError(f"Unknown provider '{provider_name}'.")
    prov = cfg.providers[pname]
    if not prov.key_env:
        raise ValueError(f"Provider '{pname}' does not use an API key environment variable.")
    cleaned = api_key.strip()
    if not cleaned or any(c in cleaned for c in ("\n", "\r")):
        raise ValueError("Invalid API key.")

    target_env = env_path or DEFAULT_ENV_PATH
    if _prepare_vault_for_write(
        cfg,
        passphrase=passphrase,
        remember_in_keyring=remember_in_keyring,
        env_path=target_env,
    ):
        # Propagate VaultLockedError when initialized & locked — never silently fall back to plaintext .env
        saved_path = upsert_vault_provider_key(cfg, pname, cleaned)
        if _read_single_dotenv_key(target_env, prov.key_env):
            _update_dotenv_key(target_env, prov.key_env, None)
        return prov.key_env, saved_path

    # Uninitialized vault fallback mirrors save_portal_credentials (chmod 600)
    _update_dotenv_key(target_env, prov.key_env, cleaned)
    return prov.key_env, target_env


def delete_provider_api_key(
    provider_name: str,
    cfg: AppConfig,
    env_path: Path | None = None,
) -> bool:
    """Remove an AI provider API key from encrypted vault and/or local .env."""
    from src.vault import delete_vault_provider_key, load_vault_envelope

    pname = provider_name.strip().lower()
    if pname not in cfg.providers or not cfg.providers[pname].key_env:
        return False

    vault_path = resolve_path(cfg.storage.vault_file)
    removed = False

    if load_vault_envelope(vault_path) is not None:
        # Propagate VaultLockedError when locked so API returns 423
        removed = delete_vault_provider_key(cfg, pname) or removed

    target_env = env_path or DEFAULT_ENV_PATH
    if _read_single_dotenv_key(target_env, cfg.providers[pname].key_env):
        _update_dotenv_key(target_env, cfg.providers[pname].key_env, None)
        removed = True

    return removed


def _extract_http_error_detail(resp: httpx.Response) -> str:
    """Extract a short non-secret error message from an HTTP error response."""
    try:
        payload = resp.json()
        if isinstance(payload, dict):
            err = payload.get("error")
            if isinstance(err, dict) and err.get("message"):
                return str(err["message"])[:120]
            if payload.get("message"):
                return str(payload["message"])[:120]
    except ValueError:
        pass
    return ""


def _select_9router_probe_model(live_models: list[str], configured_models: list[str]) -> str:
    """Pick a fast live model for 9Router auth probing, preferring configured flash/free models."""
    live_set = set(live_models)
    configured_live = [m for m in configured_models if not live_set or m in live_set]
    for predicate in (
        lambda m: "flash" in m and m.endswith("-free"),
        lambda m: m.endswith("-free"),
    ):
        match = next((m for m in configured_live if predicate(m)), None)
        if match:
            return match
    if configured_live:
        return configured_live[0]
    for predicate in (
        lambda m: "flash" in m and m.endswith("-free"),
        lambda m: m.endswith("-free"),
        lambda m: m.startswith("oc/"),
    ):
        match = next((m for m in live_models if predicate(m)), None)
        if match:
            return match
    return live_models[0] if live_models else "oc/deepseek-v4.1-flash-free"


def test_provider_key(
    provider_name: str,
    cfg: AppConfig,
    env_path: Path | None = None,
    timeout: float = 5.0,
) -> dict[str, Any]:
    """Verify configured provider readiness/auth via a read-only /models probe (no tokens billed)."""
    pname = provider_name.strip().lower()
    if pname not in cfg.providers:
        raise ValueError(f"Unknown provider '{provider_name}'.")
    prov = cfg.providers[pname]
    if prov.transport == "mock":
        return {"provider": pname, "ok": True, "status": "mock_ready", "message": "Deterministic dry-run mock provider is ready."}

    api_key, key_source = resolve_provider_api_key(pname, cfg, env_path=env_path)
    if key_source == "encrypted_vault_locked":
        return {
            "provider": pname,
            "ok": False,
            "status": "vault_locked",
            "message": "Encrypted credential vault is locked. Unlock with Master Passphrase first.",
        }

    if pname == "9router" or "localhost" in prov.base_url or "127.0.0.1" in prov.base_url:
        if cfg.app.dry_run:
            return {
                "provider": pname,
                "ok": bool(api_key or prov.allow_empty_key),
                "status": "dry_run_ok" if (api_key or prov.allow_empty_key) else "missing_key",
                "message": (
                    f"Dry-run check: {prov.key_env} is {'SET' if api_key else 'NOT SET'}."
                ),
            }
        ok, models = probe_9router(prov.base_url, timeout=timeout)
        if not ok:
            return {
                "provider": pname,
                "ok": False,
                "status": "unreachable",
                "model_count": 0,
                "message": f"9Router not reachable at {prov.base_url}. Ensure 9router is running and accessible outside sandbox.",
            }
        if not api_key and not prov.allow_empty_key:
            return {
                "provider": pname,
                "ok": False,
                "status": "missing_key",
                "model_count": len(models),
                "message": f"9Router is reachable ({len(models)} models), but {prov.key_env} is NOT SET. Create/copy an API key at http://localhost:20128 and save it here.",
            }
        probe_model = _select_9router_probe_model(models, prov.models)
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        chat_timeout = max(timeout, min(float(prov.timeout_seconds), 20.0))
        try:
            with httpx.Client(timeout=chat_timeout) as client:
                chat_resp = client.post(
                    prov.base_url.rstrip("/") + "/chat/completions",
                    headers=headers,
                    json={
                        "model": probe_model,
                        "messages": [{"role": "user", "content": "Reply with OK"}],
                        "max_tokens": 1,
                    },
                )
                if chat_resp.status_code in (401, 403):
                    detail = _extract_http_error_detail(chat_resp)
                    detail_suffix = f": {detail}" if detail else ""
                    return {
                        "provider": pname,
                        "ok": False,
                        "status": "missing_key" if not api_key else "invalid_key",
                        "key_source": key_source,
                        "model_count": len(models),
                        "message": (
                            f"9Router rejected API key (source={key_source}) on /chat/completions "
                            f"(HTTP {chat_resp.status_code}{detail_suffix}). Check NINE_ROUTER_API_KEY from http://localhost:20128."
                        ),
                    }
        except httpx.HTTPError as exc:
            return {
                "provider": pname,
                "ok": False,
                "status": "network_error",
                "model_count": len(models),
                "message": f"9Router chat probe error: {exc}",
            }
        return {
            "provider": pname,
            "ok": True,
            "status": "verified",
            "model_count": len(models),
            "message": f"9Router authenticated cleanly ({len(models)} models; probed {probe_model}).",
        }

    if not api_key and not prov.allow_empty_key:
        return {
            "provider": pname,
            "ok": False,
            "status": "missing_key",
            "message": f"{prov.key_env} is NOT SET in encrypted vault or local .env.",
        }

    if cfg.app.dry_run:
        return {
            "provider": pname,
            "ok": True,
            "status": "dry_run_ok",
            "message": f"Dry-run check: {prov.key_env} is SET (live network probe skipped).",
        }

    models_url = prov.base_url.rstrip("/") + "/models"
    headers: dict[str, str] = {}
    if prov.transport == "anthropic":
        headers = {"x-api-key": api_key, "anthropic-version": "2023-06-01"}
    elif prov.transport == "gemini" and "generativelanguage.googleapis.com" in prov.base_url:
        headers = {"Authorization": f"Bearer {api_key}", "x-goog-api-key": api_key}
    else:
        headers = {"Authorization": f"Bearer {api_key}"}

    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.get(models_url, headers=headers)
            if resp.status_code == 200:
                data = resp.json() if "json" in resp.headers.get("content-type", "").lower() else {}
                count = len(data.get("data", [])) if isinstance(data, dict) and isinstance(data.get("data"), list) else 0
                return {
                    "provider": pname,
                    "ok": True,
                    "status": "verified",
                    "model_count": count,
                    "message": f"{prov.label} authenticated cleanly (HTTP 200).",
                }
            if resp.status_code in (401, 403):
                detail = _extract_http_error_detail(resp)
                detail_suffix = f": {detail}" if detail else ""
                return {
                    "provider": pname,
                    "ok": False,
                    "status": "invalid_key",
                    "key_source": key_source,
                    "message": f"{prov.label} rejected API key (source={key_source}, HTTP {resp.status_code}{detail_suffix}).",
                }
            return {
                "provider": pname,
                "ok": False,
                "status": f"http_{resp.status_code}",
                "message": f"{prov.label} returned HTTP {resp.status_code}.",
            }
    except httpx.HTTPError as exc:
        return {
            "provider": pname,
            "ok": False,
            "status": "network_error",
            "message": f"Network error reaching {prov.label}: {exc}",
        }


def auto_wire_local_config(
    output_path: Path | None = None,
    env_path: Path | None = None,
) -> Path:
    """Generate gitignored config/config.yaml wired to active local providers and fallbacks."""
    target = output_path or DEFAULT_CONFIG_PATH
    base_cfg = load_config(EXAMPLE_CONFIG_PATH, env_path=env_path)
    health = check_provider_health(base_cfg, env_path=env_path)

    worker_candidates: list[str] = []
    advisor_candidates: list[str] = []

    if health.get("9router", {}).get("ready"):
        live = set(health["9router"].get("models", []))
        worker_model = "ag/claude-sonnet-4-6" if (not live or "ag/claude-sonnet-4-6" in live) else next(iter(live))
        advisor_model = (
            "ag/claude-opus-4-6-thinking"
            if (not live or "ag/claude-opus-4-6-thinking" in live)
            else ("ag/claude-opus-5-5" if "ag/claude-opus-5-5" in live else worker_model)
        )
        worker_candidates.append(f"9router/{worker_model}")
        advisor_candidates.append(f"9router/{advisor_model}")
        if not live or "ag/gemini-3.8-flash" in live:
            worker_candidates.append("9router/ag/gemini-3.8-flash")
        if not live or "ag/gemini-3.1-pro-high" in live:
            advisor_candidates.append("9router/ag/gemini-3.1-pro-high")

    external_map = [
        ("anthropic", "anthropic/claude-sonnet-4-6", "anthropic/claude-opus-4-6"),
        ("gemini", "gemini/gemini-2.5-flash", "gemini/gemini-2.5-pro"),
        ("openai", "openai/gpt-4.1-mini", "openai/o3"),
        ("openrouter", "openrouter/anthropic/claude-sonnet-4-6", "openrouter/anthropic/claude-opus-4-6"),
    ]
    for pname, w_ref, a_ref in external_map:
        if health.get(pname, {}).get("ready"):
            worker_candidates.append(w_ref)
            advisor_candidates.append(a_ref)

    # Always keep configured external slots in fallback chain after active ones
    for _, w_ref, a_ref in external_map:
        if w_ref not in worker_candidates:
            worker_candidates.append(w_ref)
        if a_ref not in advisor_candidates:
            advisor_candidates.append(a_ref)

    if not any(health.get(p, {}).get("ready") for p in ("9router", "anthropic", "gemini", "openai", "openrouter")):
        base_cfg.app.dry_run = True
        worker_candidates.insert(0, "mock/mock-worker")
        advisor_candidates.insert(0, "mock/mock-advisor")

    base_cfg.tiers["worker"].primary = worker_candidates[0]
    base_cfg.tiers["worker"].fallback_chain = worker_candidates[1:]
    base_cfg.tiers["advisor"].primary = advisor_candidates[0]
    base_cfg.tiers["advisor"].fallback_chain = advisor_candidates[1:]

    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(yaml.safe_dump(base_cfg.model_dump(), sort_keys=False), encoding="utf-8")
    return target
