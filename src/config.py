"""Configuration, secret status inspection, and local-only credential helpers."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any, Literal

import httpx
import yaml
from dotenv import dotenv_values
from pydantic import BaseModel, Field, model_validator

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = REPO_ROOT / "config" / "config.yaml"
EXAMPLE_CONFIG_PATH = REPO_ROOT / "config" / "config.example.yaml"
DEFAULT_ENV_PATH = REPO_ROOT / ".env"
_CONFIG_WRITE_LOCK = threading.Lock()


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
    source_class: Literal["direct_ats", "job_board", "aggregator", "other"] = "job_board"
    credentials_env_prefix: str = ""
    ego_space: str = ""
    search_urls: list[str] = Field(default_factory=list)
    rate_limit_rpm: int = 15
    multi_req_ats_platforms: list[str] = Field(default_factory=list)
    allow_submit: bool = False


class MCPServerConfig(BaseModel):
    enabled: bool = True
    transport: Literal["stdio"] = "stdio"
    command: str = ""
    args: list[str] = Field(default_factory=list)
    cwd: str = ""
    env_refs: list[str] = Field(default_factory=list)
    allowed_roles: list[str] = Field(default_factory=list)
    allowed_phases: list[str] = Field(default_factory=lambda: ["discover"])
    allowed_tools: list[str] = Field(default_factory=list)
    timeout_seconds: float = 10.0
    max_output_bytes: int = 200000
    search_provider_order: list[str] = Field(
        default_factory=lambda: ["tavily", "firecrawl", "serpapi", "searxng"]
    )
    failover_status_codes: dict[str, list[int | str]] = Field(
        default_factory=lambda: {
            "tavily": [429, 432, 433, "5xx"],
            "firecrawl": [402, 429, "5xx"],
            "serpapi": [429, "5xx"],
            "searxng": [],
        }
    )
    failover_on_empty_results: bool = False
    firecrawl_max_limit: int = 10
    provider_monthly_search_caps: dict[str, int] = Field(
        default_factory=lambda: {
            "tavily": 1500,
            "firecrawl": 500,
            "serpapi": 50,
            "searxng": 0,
        }
    )
    searxng_url_env: str = "SEARXNG_URL"
    require_searxng_json: bool = True

    @model_validator(mode="after")
    def _validate_policy(self) -> MCPServerConfig:
        known_phases = {"discover", "generate", "review", "sync", "prefill", "escalate"}
        invalid_phases = [v for v in self.allowed_phases if v.strip() and v.strip().lower() not in known_phases]
        if invalid_phases:
            raise ValueError(f"Unknown MCP allowed_phases value(s): {', '.join(sorted(set(invalid_phases)))}.")
        if any(v.strip() == "*" for v in [*self.allowed_roles, *self.allowed_phases, *self.allowed_tools]):
            raise ValueError("Wildcard '*' is not allowed in MCP policy allowlists.")
        if not self.enabled:
            return self
        if not self.allowed_roles:
            raise ValueError("Enabled MCP server requires allowed_roles (deny-by-default).")
        if not self.allowed_phases:
            raise ValueError("Enabled MCP server requires allowed_phases (deny-by-default).")
        if not self.allowed_tools:
            raise ValueError("Enabled MCP server requires allowed_tools (deny-by-default).")
        return self


class MCPIntegrationConfig(BaseModel):
    enabled: bool = False
    mode: Literal["fail_closed", "best_effort"] = "best_effort"
    server_id: str = "briansjobsearch"
    preferred_tool: str = "find_jobs"
    allowed_portals: list[str] = Field(default_factory=lambda: ["direct_ats"])
    tier1_enabled: bool = True
    tier2_enabled: bool = True
    tier3_enabled: bool = False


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
    ats_direct_only_discovery: bool = False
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
    mcp_servers: dict[str, MCPServerConfig] = Field(default_factory=dict)
    mcp_integration: MCPIntegrationConfig = Field(default_factory=MCPIntegrationConfig)
    google_drive: GoogleDriveConfig = Field(default_factory=GoogleDriveConfig)


def load_env_dict(env_path: Path | None = None) -> dict[str, str]:
    """Load merged environment variables without mutating process env unnecessarily."""
    merged: dict[str, str] = {}
    try:
        hermes_env = Path.home() / ".hermes" / ".env"
    except OSError:
        hermes_env = None
    try:
        if hermes_env is not None and hermes_env.exists():
            for k, v in dotenv_values(hermes_env).items():
                if v is not None:
                    merged[k] = v
    except OSError:
        pass
    target_env = env_path or DEFAULT_ENV_PATH
    try:
        if target_env.exists():
            for k, v in dotenv_values(target_env).items():
                if v is not None:
                    merged[k] = v
    except OSError:
        pass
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
    if not key:
        return ""
    try:
        if not env_file.exists():
            return ""
        values = dotenv_values(env_file)
    except OSError:
        return ""
    return (values.get(key) or "").strip()


def _hermes_env_file() -> Path | None:
    try:
        return Path.home() / ".hermes" / ".env"
    except OSError:
        return None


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

    hermes_env = _hermes_env_file()
    if hermes_env is not None:
        hermes_val = _read_single_dotenv_key(hermes_env, prov.key_env)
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


def _normalize_env_key(key: str) -> str:
    clean = key.strip().upper()
    if not clean:
        raise ValueError("Environment key is required.")
    if not re.fullmatch(r"[A-Z_][A-Z0-9_]*", clean):
        raise ValueError("Environment key must match [A-Z_][A-Z0-9_]*.")
    return clean


def _mcp_env_alias(env_key: str) -> str:
    return f"mcp_env::{env_key}"


def resolve_mcp_env_key(
    env_key: str,
    cfg: AppConfig,
    env_path: Path | None = None,
) -> tuple[str, str]:
    """Resolve a generic MCP env var value from shell, encrypted vault alias, or dotenv sources."""
    from src.vault import VaultLockedError, get_vault_provider_index, get_vault_provider_key

    key = _normalize_env_key(env_key)
    shell_val = (os.environ.get(key, "") or "").strip()
    if shell_val:
        return shell_val, "shell_env"

    alias = _mcp_env_alias(key)
    try:
        vault_val = get_vault_provider_key(cfg, alias)
        if vault_val:
            return str(vault_val).strip(), "encrypted_vault"
    except VaultLockedError:
        if alias in get_vault_provider_index(cfg):
            return "", "encrypted_vault_locked"

    target_env = env_path or DEFAULT_ENV_PATH
    dotenv_val = _read_single_dotenv_key(target_env, key)
    if dotenv_val:
        return dotenv_val, "dotenv"

    hermes_env = _hermes_env_file()
    if hermes_env is not None:
        hermes_val = _read_single_dotenv_key(hermes_env, key)
        if hermes_val:
            return hermes_val, "hermes_env"
    return "", "none"


def check_mcp_env_key_health(cfg: AppConfig, env_path: Path | None = None) -> dict[str, dict[str, Any]]:
    """Return non-secret MCP env key readiness for keys referenced by configured MCP servers."""
    keys: set[str] = set()
    for server in cfg.mcp_servers.values():
        for ref in server.env_refs:
            if ref.strip():
                keys.add(_normalize_env_key(ref))
    status: dict[str, dict[str, Any]] = {}
    for key in sorted(keys):
        val, source = resolve_mcp_env_key(key, cfg, env_path=env_path)
        status[key] = {
            "key_status": (
                "LOCKED"
                if source == "encrypted_vault_locked"
                else ("SET" if bool(val) else "NOT SET")
            ),
            "key_source": source,
            "ready": bool(val) and source != "encrypted_vault_locked",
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
    _persist_config_yaml_atomic(cfg, target)
    return slug, cfg


def normalize_slug(name: str) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", name.strip().lower()).strip("_")


def _normalize_slug(name: str) -> str:
    return normalize_slug(name)


def _persist_config_yaml_atomic(cfg: AppConfig, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    rendered = yaml.safe_dump(cfg.model_dump(), sort_keys=False)
    with _CONFIG_WRITE_LOCK:
        tmp_path: Path | None = None
        try:
            with NamedTemporaryFile("w", encoding="utf-8", delete=False, dir=str(target.parent)) as tmp:
                tmp.write(rendered)
                tmp.flush()
                os.fsync(tmp.fileno())
                tmp_path = Path(tmp.name)
            os.replace(tmp_path, target)
        except OSError:
            if tmp_path is not None and tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
            raise


def _is_allowed_mcp_command(command: str) -> bool:
    base = Path(command.strip()).name.lower()
    if not base:
        return False
    if base in {"npx", "node", "uvx"}:
        return True
    return bool(re.fullmatch(r"python(\d+(\.\d+)?)?", base))


def _validate_mcp_args(command: str, args: list[str]) -> None:
    base = Path(command.strip()).name.lower()
    if any(not a.strip() for a in args):
        raise ValueError("MCP args cannot contain empty values.")
    if any(not re.fullmatch(r"[-@A-Za-z0-9_./:=]+", a) for a in args):
        raise ValueError("MCP args contain unsupported characters.")
    if base.startswith("python"):
        lowered = [a.lower().strip() for a in args]
        if any(v == "-c" or v == "--command" or v.startswith(("-c", "--command=")) for v in lowered):
            raise ValueError("Inline python command execution (-c/--command) is not allowed for MCP config.")
    if base == "node":
        lowered = [a.lower().strip() for a in args]
        if any(
            v == "-e"
            or v == "--eval"
            or v == "-p"
            or v == "--print"
            or v.startswith(("-e", "--eval=", "-p", "--print="))
            for v in lowered
        ):
            raise ValueError("Inline node evaluation flags (-e/--eval/-p/--print) are not allowed for MCP config.")


class MCPPolicyError(PermissionError):
    """Permission error carrying structured MCP policy block metadata."""

    def __init__(self, message: str, *, reason_code: str, correlation_id: str | None = None):
        super().__init__(message)
        self.reason_code = reason_code
        self.correlation_id = correlation_id


def enforce_mcp_invocation_policy(
    server_cfg: MCPServerConfig,
    *,
    role: str,
    phase: str,
    tool_name: str,
    correlation_id: str | None = None,
    on_block: Callable[[dict[str, Any]], None] | None = None,
) -> None:
    def _deny(reason_code: str, message: str) -> None:
        payload = {
            "reason_code": reason_code,
            "correlation_id": correlation_id,
            "role": role,
            "phase": phase,
            "tool_name": tool_name,
        }
        if on_block is not None:
            on_block(payload)
        raise MCPPolicyError(message, reason_code=reason_code, correlation_id=correlation_id)

    if not server_cfg.enabled:
        _deny("server_disabled", "MCP server is disabled.")
    if role.strip().lower() not in {v.strip().lower() for v in server_cfg.allowed_roles if v.strip()}:
        _deny("role_not_allowed", f"MCP invocation denied: role '{role}' is not allowed.")
    if phase.strip().lower() not in {v.strip().lower() for v in server_cfg.allowed_phases if v.strip()}:
        _deny("phase_not_allowed", f"MCP invocation denied: phase '{phase}' is not allowed.")
    if tool_name.strip() not in {v.strip() for v in server_cfg.allowed_tools if v.strip()}:
        _deny("tool_not_allowed", f"MCP invocation denied: tool '{tool_name}' is not allowlisted.")


def upsert_mcp_server_config(
    server_name: str,
    server_cfg: MCPServerConfig,
    cfg: AppConfig,
    config_path: Path | None = None,
) -> tuple[str, AppConfig]:
    """Add or update an MCP server definition in local gitignored config.yaml."""
    slug = _normalize_slug(server_name)
    if not slug:
        raise ValueError("Invalid MCP server id; use letters, digits, or underscores.")
    if server_cfg.transport != "stdio":
        raise ValueError("Only stdio MCP transport is supported in this release.")
    if not server_cfg.command.strip():
        raise ValueError("MCP stdio command is required.")
    if any(c in server_cfg.command for c in ("\n", "\r")):
        raise ValueError("MCP command must be a single line.")
    if not _is_allowed_mcp_command(server_cfg.command):
        raise ValueError("MCP command is not in the stdio allowlist (python*, node, npx, uvx).")
    if any(any(c in arg for c in ("\n", "\r")) for arg in server_cfg.args):
        raise ValueError("MCP args must be single-line values.")
    _validate_mcp_args(server_cfg.command, server_cfg.args)
    if server_cfg.timeout_seconds <= 0 or server_cfg.timeout_seconds > 120:
        raise ValueError("MCP timeout_seconds must be between 0 and 120.")
    if server_cfg.max_output_bytes < 4096 or server_cfg.max_output_bytes > 5_000_000:
        raise ValueError("MCP max_output_bytes must be between 4096 and 5000000.")
    _validate_search_provider_order(server_cfg.search_provider_order)
    _validate_provider_monthly_search_caps(server_cfg.provider_monthly_search_caps)
    if server_cfg.firecrawl_max_limit < 1 or server_cfg.firecrawl_max_limit > 10:
        raise ValueError("MCP firecrawl_max_limit must be between 1 and 10.")
    if _normalize_env_key(server_cfg.searxng_url_env) != "SEARXNG_URL":
        raise ValueError("MCP searxng_url_env must be SEARXNG_URL in this release.")
    if server_cfg.cwd.strip():
        cwd = resolve_path(server_cfg.cwd)
        if not cwd.exists() or not cwd.is_dir():
            raise ValueError(f"MCP cwd does not exist or is not a directory: '{server_cfg.cwd}'.")

    cfg.mcp_servers[slug] = server_cfg
    target = config_path or DEFAULT_CONFIG_PATH
    _persist_config_yaml_atomic(cfg, target)
    return slug, cfg


def delete_mcp_server_config(
    server_name: str,
    cfg: AppConfig,
    config_path: Path | None = None,
) -> bool:
    """Delete an MCP server definition from local config.yaml."""
    slug = _normalize_slug(server_name)
    if slug not in cfg.mcp_servers:
        return False
    del cfg.mcp_servers[slug]
    target = config_path or DEFAULT_CONFIG_PATH
    _persist_config_yaml_atomic(cfg, target)
    return True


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
    _persist_config_yaml_atomic(cfg, target)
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
    _persist_config_yaml_atomic(cfg, target)
    return cfg


def redact_config_for_ui(cfg: AppConfig, env_path: Path | None = None) -> dict[str, Any]:
    """Return config representation safe for UI/API inspection (no secret values)."""
    from src.google_oauth import get_google_oauth_status
    from src.vault import get_vault_status

    data = cfg.model_dump()
    data["provider_health"] = check_provider_health(cfg, env_path=env_path)
    data["mcp_env_health"] = check_mcp_env_key_health(cfg, env_path=env_path)
    data["portal_credentials_status"] = check_portal_credentials_status(cfg, env_path=env_path)
    data["vault_status"] = get_vault_status(cfg, env_path=env_path)
    data["google_oauth_status"] = get_google_oauth_status(cfg)
    return data


def _build_mcp_env(
    *,
    cfg: AppConfig,
    env_refs: list[str],
    env_path: Path | None = None,
) -> dict[str, str]:
    env = os.environ.copy()
    for key in env_refs:
        if not key.strip():
            continue
        value, source = resolve_mcp_env_key(key, cfg, env_path=env_path)
        if source != "encrypted_vault_locked" and value:
            env[_normalize_env_key(key)] = value
    return env


def _validate_search_provider_order(order: list[str]) -> list[str]:
    cleaned = [str(v).strip().lower() for v in order if str(v).strip()]
    if not cleaned:
        raise ValueError("MCP search provider order cannot be empty.")
    supported = {"tavily", "firecrawl", "serpapi", "searxng"}
    unknown = [v for v in cleaned if v not in supported]
    if unknown:
        raise ValueError(f"Unsupported MCP search provider(s): {', '.join(sorted(set(unknown)))}.")
    if len(set(cleaned)) != len(cleaned):
        raise ValueError("MCP search provider order cannot contain duplicates.")
    expected_prefix = ["tavily", "firecrawl", "serpapi"]
    if cleaned[:3] != expected_prefix:
        raise ValueError("MCP provider order must start with tavily -> firecrawl -> serpapi.")
    if "searxng" in cleaned and cleaned[-1] != "searxng":
        raise ValueError("When configured, searxng must be the last MCP search provider.")
    return cleaned


_MCP_SEARCH_PROVIDER_SET = {"tavily", "firecrawl", "serpapi", "searxng"}


def _validate_provider_monthly_search_caps(caps: dict[str, int]) -> dict[str, int]:
    normalized = {str(k).strip().lower(): int(v) for k, v in (caps or {}).items() if str(k).strip()}
    unknown = [k for k in normalized if k not in _MCP_SEARCH_PROVIDER_SET]
    if unknown:
        raise ValueError(f"Unsupported MCP provider cap key(s): {', '.join(sorted(set(unknown)))}.")
    for provider, cap in normalized.items():
        if cap < 0:
            raise ValueError(f"MCP provider monthly cap for '{provider}' must be >= 0.")
    return normalized


def _status_triggers_failover(status_code: int, configured: list[int | str]) -> bool:
    if status_code in [c for c in configured if isinstance(c, int)]:
        return True
    has_5xx = any(str(c).strip().lower() == "5xx" for c in configured)
    return has_5xx and 500 <= status_code <= 599


def should_mcp_search_failover(
    provider: str,
    *,
    status_code: int | None,
    network_error: bool,
    result_count: int,
    server_cfg: MCPServerConfig,
    provider_usage_this_month: int | None = None,
) -> bool:
    pname = provider.strip().lower()
    caps = _validate_provider_monthly_search_caps(server_cfg.provider_monthly_search_caps)
    cap = caps.get(pname)
    if cap is not None and cap > 0 and provider_usage_this_month is not None and provider_usage_this_month >= cap:
        return True
    if network_error:
        return True
    if status_code is not None:
        triggers = server_cfg.failover_status_codes.get(pname, [])
        if _status_triggers_failover(status_code, triggers):
            return True
    return bool(result_count <= 0 and server_cfg.failover_on_empty_results)


def clamp_mcp_search_limit(provider: str, requested_limit: int, server_cfg: MCPServerConfig) -> int:
    clean = max(1, int(requested_limit))
    if provider.strip().lower() == "firecrawl":
        return min(clean, int(server_cfg.firecrawl_max_limit))
    return clean


def normalize_mcp_search_results(provider: str, payload: dict[str, Any]) -> list[dict[str, str]]:
    pname = provider.strip().lower()
    items: list[dict[str, Any]]
    if pname == "tavily":
        items = payload.get("results", []) if isinstance(payload.get("results"), list) else []
        return [
            {"title": str(i.get("title", "")).strip(), "url": str(i.get("url", "")).strip(), "content": str(i.get("content", "")).strip()}
            for i in items
            if isinstance(i, dict)
        ]
    if pname == "firecrawl":
        data = payload.get("data")
        web = data.get("web", []) if isinstance(data, dict) else []
        items = web if isinstance(web, list) else []
        return [
            {"title": str(i.get("title", "")).strip(), "url": str(i.get("url", "")).strip(), "content": str(i.get("description", "")).strip()}
            for i in items
            if isinstance(i, dict)
        ]
    if pname == "serpapi":
        items = payload.get("organic_results", []) if isinstance(payload.get("organic_results"), list) else []
        return [
            {"title": str(i.get("title", "")).strip(), "url": str(i.get("link", "")).strip(), "content": str(i.get("snippet", "")).strip()}
            for i in items
            if isinstance(i, dict)
        ]
    if pname == "searxng":
        items = payload.get("results", []) if isinstance(payload.get("results"), list) else []
        return [
            {"title": str(i.get("title", "")).strip(), "url": str(i.get("url", "")).strip(), "content": str(i.get("content", "")).strip()}
            for i in items
            if isinstance(i, dict)
        ]
    return []


def effective_mcp_search_provider_order(
    server_cfg: MCPServerConfig,
    cfg: AppConfig,
    *,
    env_path: Path | None = None,
) -> list[str]:
    order = _validate_search_provider_order(server_cfg.search_provider_order)
    if "searxng" not in order:
        return order
    searxng_url, source = resolve_mcp_env_key(server_cfg.searxng_url_env, cfg, env_path=env_path)
    if source == "encrypted_vault_locked":
        return [p for p in order if p != "searxng"]
    if not searxng_url.strip():
        return [p for p in order if p != "searxng"]
    return order


def _probe_searxng_json(url: str, *, timeout_seconds: float) -> None:
    root = url.strip().rstrip("/")
    if not root:
        raise ValueError("SEARXNG_URL is empty.")
    probe_url = root if root.endswith("/search") else f"{root}/search"
    with httpx.Client(timeout=timeout_seconds) as client:
        resp = client.get(probe_url, params={"format": "json", "q": "health"})
    if resp.status_code != 200:
        raise ValueError(f"SearXNG JSON probe returned HTTP {resp.status_code}.")
    data = resp.json()
    if not isinstance(data, dict) or not isinstance(data.get("results"), list):
        raise TypeError("SearXNG JSON probe response missing results[].")


def save_mcp_env_key(
    env_key: str,
    env_value: str,
    cfg: AppConfig,
    passphrase: str | None = None,
    remember_in_keyring: bool = True,
    env_path: Path | None = None,
) -> tuple[str, Path]:
    """Persist a generic MCP env key in encrypted vault (preferred) or local .env fallback."""
    from src.vault import upsert_vault_provider_key

    key = _normalize_env_key(env_key)
    cleaned = env_value.strip()
    if not cleaned or any(c in cleaned for c in ("\n", "\r")):
        raise ValueError("Invalid MCP env value.")

    target_env = env_path or DEFAULT_ENV_PATH
    if _prepare_vault_for_write(
        cfg,
        passphrase=passphrase,
        remember_in_keyring=remember_in_keyring,
        env_path=target_env,
    ):
        saved_path = upsert_vault_provider_key(cfg, _mcp_env_alias(key), cleaned)
        if _read_single_dotenv_key(target_env, key):
            _update_dotenv_key(target_env, key, None)
        return key, saved_path

    _update_dotenv_key(target_env, key, cleaned)
    return key, target_env


def delete_mcp_env_key(
    env_key: str,
    cfg: AppConfig,
    env_path: Path | None = None,
) -> bool:
    """Remove a generic MCP env key from encrypted vault alias and/or local .env."""
    from src.vault import delete_vault_provider_key, load_vault_envelope

    key = _normalize_env_key(env_key)
    alias = _mcp_env_alias(key)
    removed = False
    vault_path = resolve_path(cfg.storage.vault_file)
    if load_vault_envelope(vault_path) is not None:
        removed = delete_vault_provider_key(cfg, alias) or removed

    target_env = env_path or DEFAULT_ENV_PATH
    if _read_single_dotenv_key(target_env, key):
        _update_dotenv_key(target_env, key, None)
        removed = True
    return removed


def test_mcp_env_key(
    env_key: str,
    cfg: AppConfig,
    env_path: Path | None = None,
) -> dict[str, Any]:
    """Verify one generic MCP env key is resolvable without exposing its value."""
    key = _normalize_env_key(env_key)
    value, source = resolve_mcp_env_key(key, cfg, env_path=env_path)
    if source == "encrypted_vault_locked":
        return {
            "key": key,
            "ok": False,
            "status": "vault_locked",
            "source": source,
            "message": "Encrypted credential vault is locked. Unlock with Master Passphrase first.",
        }
    if not value:
        return {
            "key": key,
            "ok": False,
            "status": "missing_key",
            "source": source,
            "message": f"{key} is NOT SET in encrypted vault, shell env, or local .env.",
        }
    return {
        "key": key,
        "ok": True,
        "status": "set",
        "source": source,
        "message": f"{key} is SET (source={source}).",
    }


def _write_mcp_message(stream: Any, payload: dict[str, Any]) -> None:
    import json

    body = json.dumps(payload, separators=(",", ":"), ensure_ascii=True)
    if "\n" in body:
        raise ValueError("MCP stdio payload contains newline; invalid NDJSON frame.")
    stream.write(body + "\n")
    stream.flush()


def _read_mcp_message(
    stream: Any,
    *,
    deadline: float,
    max_output_bytes: int,
    bytes_read: list[int],
) -> dict[str, Any]:
    import json
    import select

    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("Timed out waiting for MCP stdio response.")
        ready, _, _ = select.select([stream.fileno()], [], [], remaining)
        if not ready:
            continue
        line = stream.readline()
        if line == "":
            raise ConnectionError("MCP stdio stream closed before response.")
        bytes_read[0] += len(line.encode("utf-8", errors="replace"))
        if bytes_read[0] > max_output_bytes:
            raise ValueError(
                f"MCP stdio output exceeded max_output_bytes={max_output_bytes}."
            )
        stripped = line.strip()
        if not stripped:
            continue
        decoded = json.loads(stripped)
        if not isinstance(decoded, dict):
            raise TypeError("MCP stdio line is not a JSON object.")
        return decoded


def _read_mcp_response(
    stream: Any,
    *,
    expected_id: int,
    deadline: float,
    max_output_bytes: int,
    bytes_read: list[int],
) -> dict[str, Any]:
    """Read MCP messages until the expected JSON-RPC response id is found."""
    while True:
        msg = _read_mcp_message(
            stream,
            deadline=deadline,
            max_output_bytes=max_output_bytes,
            bytes_read=bytes_read,
        )
        if msg.get("id") == expected_id:
            return msg


class MCPStdioClient:
    """Shared MCP stdio transport helper for request/response exchanges."""

    def __init__(
        self,
        *,
        cmd: list[str],
        cwd: Path | None,
        env: dict[str, str],
        deadline: float,
        max_output_bytes: int,
        stderr_limit: int = 8192,
    ) -> None:
        self._cmd = cmd
        self._cwd = cwd
        self._env = env
        self._deadline = deadline
        self._max_output_bytes = max_output_bytes
        self._stderr_limit = stderr_limit
        self._bytes_read = [0]
        self._stderr_chunks: list[str] = []
        self._proc: subprocess.Popen[bytes] | None = None
        self._stderr_thread: threading.Thread | None = None

    def start(self) -> None:
        self._proc = subprocess.Popen(
            self._cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=str(self._cwd) if self._cwd is not None else None,
            env=self._env,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        if self._proc.stdin is None or self._proc.stdout is None:
            raise RuntimeError("Failed to open MCP stdio pipes.")
        if self._proc.stderr is not None:

            def _drain_stderr() -> None:
                total = 0
                while True:
                    line = self._proc.stderr.readline()
                    if line == "":
                        break
                    if total < self._stderr_limit:
                        chunk = line.rstrip("\n")
                        kept = chunk[: max(0, self._stderr_limit - total)]
                        self._stderr_chunks.append(kept)
                        total += len(kept)

            self._stderr_thread = threading.Thread(target=_drain_stderr, daemon=True)
            self._stderr_thread.start()

    def request(self, request_id: int, method: str, params: dict[str, Any]) -> dict[str, Any]:
        if self._proc is None or self._proc.stdin is None or self._proc.stdout is None:
            raise RuntimeError("MCP stdio process is not started.")
        _write_mcp_message(
            self._proc.stdin,
            {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params},
        )
        return _read_mcp_response(
            self._proc.stdout,
            expected_id=request_id,
            deadline=self._deadline,
            max_output_bytes=self._max_output_bytes,
            bytes_read=self._bytes_read,
        )

    def notify(self, method: str, params: dict[str, Any]) -> None:
        if self._proc is None or self._proc.stdin is None:
            raise RuntimeError("MCP stdio process is not started.")
        _write_mcp_message(
            self._proc.stdin,
            {"jsonrpc": "2.0", "method": method, "params": params},
        )

    def close(self) -> str:
        stderr_text = ""
        if self._proc is not None:
            try:
                if self._proc.poll() is None:
                    self._proc.terminate()
                    try:
                        self._proc.wait(timeout=0.5)
                    except subprocess.TimeoutExpired:
                        self._proc.kill()
                        self._proc.wait(timeout=0.5)
                if self._stderr_thread is not None:
                    self._stderr_thread.join(timeout=0.3)
                stderr_text = "\n".join(self._stderr_chunks).strip()
            except OSError:
                stderr_text = stderr_text or ""
        return stderr_text


def _classify_mcp_failure(message: str) -> str:
    low = message.lower()
    if any(token in low for token in ("401", "403", "unauthorized", "forbidden", "api key", "auth")):
        return "auth_failed"
    if "timeout" in low or "timed out" in low:
        return "timeout"
    if any(token in low for token in ("protocol", "json-rpc", "parse", "ndjson", "output exceeded")):
        return "protocol_error"
    return "connection_failed"


def _redact_with_env_refs(
    text: str,
    *,
    env_refs: list[str],
    cfg: AppConfig,
    env_path: Path | None = None,
) -> str:
    redacted = text
    for ref in env_refs:
        if not ref.strip():
            continue
        value, source = resolve_mcp_env_key(ref, cfg, env_path=env_path)
        if source != "encrypted_vault_locked" and value:
            redacted = redacted.replace(value, "[REDACTED_MCP_ENV]")
    return redacted


def test_mcp_server(
    server_name: str,
    cfg: AppConfig,
    *,
    env_path: Path | None = None,
) -> dict[str, Any]:
    """Validate MCP stdio server reachability and discover tools via initialize + tools/list handshake."""
    slug = _normalize_slug(server_name)
    if slug not in cfg.mcp_servers:
        raise ValueError(f"Unknown MCP server '{server_name}'.")
    server_cfg = cfg.mcp_servers[slug]
    if server_cfg.transport != "stdio":
        raise ValueError("Only stdio MCP transport is supported in this release.")
    if not server_cfg.command.strip():
        raise ValueError(f"MCP server '{slug}' has no command configured.")

    cmd = [server_cfg.command.strip(), *[a for a in server_cfg.args if a.strip()]]
    cwd = resolve_path(server_cfg.cwd).resolve() if server_cfg.cwd.strip() else None
    env = _build_mcp_env(cfg=cfg, env_refs=server_cfg.env_refs, env_path=env_path)
    timeout = float(server_cfg.timeout_seconds)
    max_output_bytes = int(server_cfg.max_output_bytes)
    effective_search_order = effective_mcp_search_provider_order(server_cfg, cfg, env_path=env_path)
    searxng_configured = "searxng" in effective_search_order
    deadline = time.monotonic() + timeout
    started = time.monotonic()
    stderr_text = ""
    stdio: MCPStdioClient | None = None
    status = "connection_failed"
    message = "MCP server test failed."
    tools: list[str] = []
    ok = False

    try:
        stdio = MCPStdioClient(
            cmd=cmd,
            cwd=cwd,
            env=env,
            deadline=deadline,
            max_output_bytes=max_output_bytes,
        )
        stdio.start()

        init_id = 1
        init_resp = stdio.request(
            init_id,
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "agentic-job-ops", "version": "0.1.0"},
            },
        )
        if "error" in init_resp:
            raise RuntimeError(f"MCP initialize failed: {init_resp['error']}")
        if "result" not in init_resp:
            raise ValueError("MCP initialize response missing result.")

        stdio.notify("notifications/initialized", {})

        list_id = 2
        list_resp = stdio.request(list_id, "tools/list", {})
        if "error" in list_resp:
            raise RuntimeError(f"MCP tools/list failed: {list_resp['error']}")
        result = list_resp.get("result")
        if not isinstance(result, dict):
            raise TypeError("MCP tools/list result missing or invalid.")
        raw_tools = result.get("tools", [])
        if not isinstance(raw_tools, list):
            raise TypeError("MCP tools/list tools field must be a list.")
        tools = sorted(
            {
                str(t.get("name", "")).strip()
                for t in raw_tools
                if isinstance(t, dict) and str(t.get("name", "")).strip()
            }
        )

        ok = True
        status = "ok"
        message = f"MCP handshake succeeded; discovered {len(tools)} tool(s)."
        if searxng_configured and server_cfg.require_searxng_json:
            searxng_url, searxng_source = resolve_mcp_env_key(
                server_cfg.searxng_url_env,
                cfg,
                env_path=env_path,
            )
            if searxng_source == "encrypted_vault_locked":
                raise RuntimeError("SEARXNG_URL is in locked encrypted vault; unlock vault before enabling tier 4.")
            _probe_searxng_json(searxng_url, timeout_seconds=min(3.0, timeout))
            message = f"{message} SearXNG JSON endpoint probe succeeded."
    except TimeoutError as exc:
        ok = False
        status = "timeout"
        message = str(exc)
    except httpx.TimeoutException as exc:
        ok = False
        status = "timeout"
        message = str(exc) or "Timed out while probing SearXNG JSON endpoint."
    except httpx.HTTPError as exc:
        ok = False
        status = "connection_failed"
        message = str(exc) or "HTTP error while probing SearXNG JSON endpoint."
    except (ValueError, RuntimeError, TypeError) as exc:
        ok = False
        status = "protocol_error"
        message = str(exc)
    except (FileNotFoundError, PermissionError, OSError, ConnectionError) as exc:
        ok = False
        status = "connection_failed"
        message = str(exc)
    finally:
        if stdio is not None:
            stderr_text = stdio.close()

    if not ok and stderr_text:
        stderr_text = _redact_with_env_refs(
            stderr_text,
            env_refs=server_cfg.env_refs,
            cfg=cfg,
            env_path=env_path,
        )
        status = _classify_mcp_failure(f"{message} {stderr_text}")
        if len(stderr_text) > 400:
            stderr_text = stderr_text[:397] + "..."
        message = f"{message} | stderr: {stderr_text}"

    latency_ms = int((time.monotonic() - started) * 1000)
    return {
        "server": slug,
        "ok": ok,
        "status": status,
        "latency_ms": latency_ms,
        "search_provider_order": effective_search_order,
        "search_policy": {
            "failover_status_codes": server_cfg.failover_status_codes,
            "failover_on_empty_results": server_cfg.failover_on_empty_results,
            "firecrawl_max_limit": server_cfg.firecrawl_max_limit,
            "provider_monthly_search_caps": _validate_provider_monthly_search_caps(
                server_cfg.provider_monthly_search_caps
            ),
            "searxng_optional": True,
            "searxng_json_required_when_set": server_cfg.require_searxng_json,
        },
        "tools": tools,
        "tool_count": len(tools),
        "tested_at": datetime.now(UTC).isoformat(),
        "message": message,
    }


def call_mcp_tool(
    *,
    server_name: str,
    cfg: AppConfig,
    tool_name: str,
    arguments: dict[str, Any],
    role: str = "job-discovery-triage",
    phase: str = "discover",
    correlation_id: str | None = None,
    env_path: Path | None = None,
) -> dict[str, Any]:
    """Invoke an MCP tool over stdio with policy enforcement and structured status."""
    from src.telemetry_logger import get_subtask_logger

    slug = _normalize_slug(server_name)
    if slug not in cfg.mcp_servers:
        raise ValueError(f"Unknown MCP server '{server_name}'.")
    server_cfg = cfg.mcp_servers[slug]
    if server_cfg.transport != "stdio":
        raise ValueError("Only stdio MCP transport is supported in this release.")
    if not server_cfg.command.strip():
        raise ValueError(f"MCP server '{slug}' has no command configured.")

    logger = get_subtask_logger(cfg.storage.log_file)
    corr = correlation_id or ""
    policy_event: dict[str, Any] | None = None

    def _on_block(payload: dict[str, Any]) -> None:
        nonlocal policy_event
        policy_event = payload

    try:
        enforce_mcp_invocation_policy(
            server_cfg,
            role=role,
            phase=phase,
            tool_name=tool_name,
            correlation_id=corr,
            on_block=_on_block,
        )
    except MCPPolicyError:
        if policy_event is not None:
            logger.log(
                "mcp_policy_block",
                step=phase,
                status="error",
                details={
                    "server": slug,
                    "correlation_id": corr or None,
                    "reason_code": policy_event.get("reason_code"),
                    "role": policy_event.get("role"),
                    "phase": policy_event.get("phase"),
                    "tool_name": policy_event.get("tool_name"),
                },
            )
        raise

    cmd = [server_cfg.command.strip(), *[a for a in server_cfg.args if a.strip()]]
    cwd = resolve_path(server_cfg.cwd).resolve() if server_cfg.cwd.strip() else None
    env = _build_mcp_env(cfg=cfg, env_refs=server_cfg.env_refs, env_path=env_path)
    timeout = float(server_cfg.timeout_seconds)
    max_output_bytes = int(server_cfg.max_output_bytes)
    deadline = time.monotonic() + timeout
    started = time.monotonic()
    stdio: MCPStdioClient | None = None
    stderr_text = ""
    status = "connection_failed"
    ok = False
    message = "MCP tools/call failed."
    tool_result: dict[str, Any] | None = None

    try:
        stdio = MCPStdioClient(
            cmd=cmd,
            cwd=cwd,
            env=env,
            deadline=deadline,
            max_output_bytes=max_output_bytes,
        )
        stdio.start()
        init_resp = stdio.request(
            1,
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "agentic-job-ops", "version": "0.1.0"},
            },
        )
        if "error" in init_resp:
            raise RuntimeError(f"MCP initialize failed: {init_resp['error']}")
        stdio.notify("notifications/initialized", {})

        list_resp = stdio.request(2, "tools/list", {})
        if "error" in list_resp:
            raise RuntimeError(f"MCP tools/list failed: {list_resp['error']}")
        listed = list_resp.get("result", {}).get("tools", [])
        tool_names = {
            str(t.get("name", "")).strip()
            for t in listed
            if isinstance(t, dict) and str(t.get("name", "")).strip()
        }
        if tool_name not in tool_names:
            raise ValueError(f"MCP tool '{tool_name}' not exposed by server '{slug}'.")

        call_resp = stdio.request(3, "tools/call", {"name": tool_name, "arguments": arguments})
        if "error" in call_resp:
            raise RuntimeError(f"MCP tools/call failed: {call_resp['error']}")
        result_obj = call_resp.get("result")
        if not isinstance(result_obj, dict):
            raise TypeError("MCP tools/call result missing or invalid.")
        tool_result = result_obj
        ok = True
        status = "ok"
        message = "MCP tools/call succeeded."
    except TimeoutError as exc:
        ok = False
        status = "timeout"
        message = str(exc)
    except httpx.TimeoutException as exc:
        ok = False
        status = "timeout"
        message = str(exc) or "Timed out while calling MCP tool."
    except httpx.HTTPError as exc:
        ok = False
        status = "connection_failed"
        message = str(exc) or "HTTP error while calling MCP tool."
    except (ValueError, RuntimeError, TypeError) as exc:
        ok = False
        status = "protocol_error"
        message = str(exc)
    except (FileNotFoundError, PermissionError, OSError, ConnectionError) as exc:
        ok = False
        status = "connection_failed"
        message = str(exc)
    finally:
        if stdio is not None:
            stderr_text = stdio.close()

    if not ok and stderr_text:
        stderr_text = _redact_with_env_refs(
            stderr_text,
            env_refs=server_cfg.env_refs,
            cfg=cfg,
            env_path=env_path,
        )
        status = _classify_mcp_failure(f"{message} {stderr_text}")
        if len(stderr_text) > 400:
            stderr_text = stderr_text[:397] + "..."
        message = f"{message} | stderr: {stderr_text}"

    latency_ms = int((time.monotonic() - started) * 1000)
    logger.log(
        "mcp_call",
        step=phase,
        status="ok" if ok else "error",
        details={
            "server": slug,
            "tool_name": tool_name,
            "status": status,
            "latency_ms": latency_ms,
            "correlation_id": corr or None,
        },
    )
    return {
        "ok": ok,
        "status": status,
        "message": message,
        "latency_ms": latency_ms,
        "server": slug,
        "tool_name": tool_name,
        "correlation_id": corr or None,
        "result": tool_result,
    }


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
