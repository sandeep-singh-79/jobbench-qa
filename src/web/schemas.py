"""Pydantic schemas for the FastAPI local dashboard API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class DiscoverRequest(BaseModel):
    portal: str | None = None
    url: str | None = None
    jd_text: str | None = None
    title: str | None = None
    company: str | None = None
    location: str | None = None


class BatchDiscoverRequest(BaseModel):
    raw_findings: str = Field(min_length=1, max_length=64000)
    log_to_reports: bool = False


class LogReportsRequest(BaseModel):
    job_ids: list[int] | None = None
    limit: int = Field(default=25, ge=1, le=100)


class DailyScanRequest(BaseModel):
    lookback_hours: int | None = Field(default=None, ge=1, le=240)
    portals: list[str] | None = None
    log_to_reports: bool = False
    max_per_portal: int = Field(default=4, ge=1, le=15)


class DecisionRequest(BaseModel):
    action: Literal["approve", "hold", "discard", "mark_applied"]


class GenerateRequest(BaseModel):
    archetype: str | None = None


class ReviewRequest(BaseModel):
    auto_revise: bool = True
    audit_only: bool = False


class BulkPhaseBRequest(BaseModel):
    job_ids: list[int] = Field(min_length=1, max_length=10)
    stages: Literal["generate_and_review", "generate_only", "review_only"] = "generate_and_review"
    auto_revise: bool = True
    audit_only: bool = False
    auto_sync: bool = True
    archetype_overrides: dict[int, str] = Field(default_factory=dict)
    force_regenerate: bool = False


class ConfigUpdateRequest(BaseModel):
    dry_run: bool | None = None
    ats_direct_only_discovery: bool | None = None
    review_threshold: float | None = Field(default=None, ge=1.0, le=10.0)
    max_review_loops: int | None = Field(default=None, ge=1, le=5)
    ats_multi_req_collision: bool | None = None
    borderline_fit_min: float | None = Field(default=None, ge=0.0, le=10.0)
    borderline_fit_max: float | None = Field(default=None, ge=0.0, le=10.0)
    review_score_below: float | None = Field(default=None, ge=0.0, le=10.0)
    budget_enabled: bool | None = None
    daily_usd_cap: float | None = Field(default=None, ge=0.0, le=10000.0)
    monthly_usd_cap: float | None = Field(default=None, ge=0.0, le=100000.0)
    max_tokens_per_job: int | None = Field(default=None, ge=1000, le=1000000)
    soft_downgrade_pct: float | None = Field(default=None, ge=0.1, le=1.0)
    hard_stop_at_cap: bool | None = None


class PortalCredentialsRequest(BaseModel):
    portal: str = Field(min_length=1, max_length=64)
    email: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=512)
    passphrase: str | None = Field(default=None, max_length=256)
    remember_in_keyring: bool = True


class VaultSetupRequest(BaseModel):
    passphrase: str = Field(min_length=8, max_length=256)
    current_passphrase: str | None = Field(default=None, max_length=256)
    remember_in_keyring: bool = True


class VaultUnlockRequest(BaseModel):
    passphrase: str = Field(min_length=1, max_length=256)
    remember_in_keyring: bool = True


class VaultLockRequest(BaseModel):
    clear_keyring_slot: bool = False


class ProviderKeyRequest(BaseModel):
    provider: str = Field(min_length=1, max_length=64)
    api_key: str = Field(min_length=1, max_length=512)
    passphrase: str | None = Field(default=None, max_length=256)
    remember_in_keyring: bool = True


class PortalUpsertRequest(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    driver: Literal["ego-lite", "bs4"] = "bs4"
    fallback_driver: Literal["ego-lite", "bs4"] = "ego-lite"
    auth_mode: Literal["public", "browser_session", "browser_session_or_local_env"] = "public"
    source_class: Literal["direct_ats", "job_board", "aggregator", "other"] = "job_board"
    search_urls: list[str] = Field(default_factory=list)
    rate_limit_rpm: int = Field(default=12, ge=1, le=120)
    enabled: bool = True


class MCPServerUpsertRequest(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    transport: Literal["stdio"] = "stdio"
    command: str = Field(min_length=1, max_length=512)
    args: list[str] = Field(default_factory=list, max_length=32)
    cwd: str = Field(default="", max_length=512)
    env_refs: list[str] = Field(default_factory=list, max_length=32)
    allowed_roles: list[str] = Field(default_factory=list, max_length=32)
    allowed_phases: list[str] = Field(default_factory=lambda: ["discover"], max_length=16)
    allowed_tools: list[str] = Field(default_factory=list, max_length=128)
    timeout_seconds: float = Field(default=10.0, gt=0.1, le=120.0)
    max_output_bytes: int = Field(default=200000, ge=4096, le=5000000)
    search_provider_order: list[str] = Field(
        default_factory=lambda: ["tavily", "firecrawl", "serpapi", "searxng"],
        max_length=8,
    )
    failover_on_empty_results: bool = False
    firecrawl_max_limit: int = Field(default=10, ge=1, le=10)
    provider_monthly_search_caps: dict[str, int] = Field(
        default_factory=lambda: {
            "tavily": 1500,
            "firecrawl": 500,
            "serpapi": 50,
            "searxng": 0,
        }
    )
    require_searxng_json: bool = True
    replace_existing: bool = False
    enabled: bool = True


class MCPEnvKeyRequest(BaseModel):
    key: str = Field(min_length=1, max_length=128)
    value: str = Field(min_length=1, max_length=4096)
    passphrase: str | None = Field(default=None, max_length=256)
    remember_in_keyring: bool = True


class GoogleBackendRequest(BaseModel):
    backend: Literal["auto", "cli", "api"]


class GoogleOAuthStartRequest(BaseModel):
    raw_json: str = Field(default="", max_length=16000)
    client_id: str = Field(default="", max_length=512)
    client_secret: str = Field(default="", max_length=512)
