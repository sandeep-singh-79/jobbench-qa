"""FastAPI application backing the local tabbed Web UI and stage triggers."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from src.config import (
    DEFAULT_CONFIG_PATH,
    REPO_ROOT,
    MCPServerConfig,
    PortalConfig,
    check_mcp_env_key_health,
    check_portal_credentials_status,
    check_provider_health,
    delete_mcp_env_key,
    delete_mcp_server_config,
    delete_portal_config,
    delete_portal_credentials,
    delete_provider_api_key,
    ensure_within_dir,
    normalize_slug,
    redact_config_for_ui,
    resolve_path,
    save_google_backend,
    save_mcp_env_key,
    save_portal_credentials,
    save_provider_api_key,
    test_mcp_env_key,
    test_mcp_server,
    test_provider_key,
    upsert_mcp_server_config,
    upsert_portal_config,
)
from src.docx_engine import (
    extract_master_cv_facts,
    lint_document,
    read_docx_text,
    resolve_master_cv_path,
)
from src.google_oauth import (
    disconnect_google_oauth,
    get_google_oauth_status,
    start_google_oauth_loopback,
)
from src.llm_router import BudgetExceededError
from src.permissions import PermissionDeniedError, get_permission_matrix
from src.pipeline import (
    RuntimeContext,
    build_runtime,
    compute_daily_lookback_hours,
    execute_phase_b_for_job,
    run_bulk_phase_b,
    run_daily_scan,
    run_discover,
    run_discover_batch,
    run_fetch_drive_docs,
    run_fetch_job_details,
    run_generate,
    run_log_surfaced_to_reports,
    run_prefill,
    run_pull,
    run_review,
    run_sync,
)
from src.scrapers.base import validate_scrape_target
from src.scrapers.ego_lite import EgoLiteScraper
from src.state_db import utc_now_iso
from src.telemetry_logger import get_subtask_logger, serialize_records
from src.vault import (
    VaultLockedError,
    get_vault_status,
    lock_vault,
    setup_or_rotate_vault,
    unlock_vault,
)
from src.web.schemas import (
    BatchDiscoverRequest,
    BulkPhaseBRequest,
    ConfigUpdateRequest,
    DailyScanRequest,
    DecisionRequest,
    DiscoverRequest,
    GenerateRequest,
    GoogleBackendRequest,
    GoogleOAuthStartRequest,
    LogReportsRequest,
    MCPEnvKeyRequest,
    MCPServerUpsertRequest,
    PortalCredentialsRequest,
    PortalUpsertRequest,
    ProviderKeyRequest,
    ReviewRequest,
    VaultLockRequest,
    VaultSetupRequest,
    VaultUnlockRequest,
)


def create_app(
    config_path: Path | None = None,
    dry_run: bool = False,
    db_path_override: Path | None = None,
    env_path_override: Path | None = None,
) -> FastAPI:
    app = FastAPI(title="Jobboard QA Dashboard", version="0.1.0")
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=["127.0.0.1", "localhost", "testserver"],
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://127.0.0.1:5173", "http://localhost:5173", "http://127.0.0.1:8420"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def get_ctx() -> RuntimeContext:
        return build_runtime(
            config_path=config_path,
            dry_run=dry_run,
            db_path_override=db_path_override,
            env_path_override=env_path_override,
        )

    mcp_test_cache: dict[str, dict[str, Any]] = {}

    def _redacted_config(cfg: Any) -> dict[str, Any]:
        data = redact_config_for_ui(cfg, env_path=env_path_override)
        data["mcp_test_cache"] = mcp_test_cache
        return data

    @app.get("/api/health")
    def api_health() -> dict[str, Any]:
        ctx = get_ctx()
        return {
            "status": "ok",
            "dry_run": ctx.cfg.app.dry_run,
            "ego_lite_available": EgoLiteScraper.is_available(),
            "providers": check_provider_health(ctx.cfg, env_path=env_path_override),
            "portal_credentials": check_portal_credentials_status(ctx.cfg, env_path=env_path_override),
        }

    @app.get("/api/dashboard")
    def api_dashboard() -> dict[str, Any]:
        ctx = get_ctx()
        providers = check_provider_health(ctx.cfg, env_path=env_path_override)
        creds = check_portal_credentials_status(ctx.cfg, env_path=env_path_override)
        master_cv_exists = resolve_master_cv_path(ctx.cfg).exists()
        missing_creds = [
            name
            for name, st in creds.items()
            if (name in ctx.cfg.portals and ctx.cfg.portals[name].auth_mode != "public")
            and "NOT SET" in (st["email_status"], st["password_status"])
        ]
        lookback_hours, window_label = compute_daily_lookback_hours(ctx.cfg.app.timezone)
        return {
            "today": ctx.db.get_today_snapshot(),
            "funnel": ctx.db.get_funnel_metrics(),
            "telemetry": ctx.db.get_telemetry_summary(),
            "budget": ctx.db.get_budget_status(ctx.cfg.budget),
            "providers": providers,
            "portal_credentials": creds,
            "dry_run": ctx.cfg.app.dry_run,
            "daily_schedule": {
                "lookback_hours": lookback_hours,
                "window_label": window_label,
            },
            "setup_checklist": {
                "providers_ready": any(p.get("ready") for k, p in providers.items() if k != "mock"),
                "master_cv_ready": master_cv_exists,
                "ego_lite_ready": EgoLiteScraper.is_available(),
                "portals_count": len(ctx.cfg.portals),
                "credentials_set_count": sum(
                    1
                    for st in creds.values()
                    if (st["email_status"], st["password_status"])
                    in (("SET", "SET"), ("LOCKED", "LOCKED"))
                ),
                "missing_auth_portals": missing_creds,
            },
        }

    @app.get("/api/jobs")
    def api_list_jobs(status: str | None = None, limit: int = 500) -> dict[str, Any]:
        ctx = get_ctx()
        safe_limit = max(1, min(limit, 2000))
        return {"jobs": ctx.db.list_jobs(status=status, limit=safe_limit)}

    @app.get("/api/activity")
    def api_activity(limit: int = 12) -> dict[str, Any]:
        ctx = get_ctx()
        safe_limit = max(1, min(limit, 50))
        return {"step_runs": ctx.db.get_recent_step_runs(limit=safe_limit)}

    @app.get("/api/budget")
    def api_budget(job_id: int | None = None) -> dict[str, Any]:
        ctx = get_ctx()
        payload = ctx.db.get_budget_status(ctx.cfg.budget)
        if job_id is not None:
            payload["job_usage"] = ctx.db.get_job_token_usage(job_id)
        return payload

    @app.get("/api/telemetry")
    def api_telemetry(
        job_id: int | None = None,
        step: str | None = None,
        provider: str | None = None,
        tier: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        event: str | None = None,
        limit: int = 100,
    ) -> dict[str, Any]:
        ctx = get_ctx()
        safe_limit = max(1, min(limit, 500))
        rows = ctx.db.query_telemetry(
            job_id=job_id,
            step=step or None,
            provider=provider or None,
            tier=tier or None,
            date_from=date_from or None,
            date_to=date_to or None,
            limit=safe_limit,
        )
        events = get_subtask_logger(ctx.cfg.storage.log_file).read_events(
            job_id=job_id,
            step=step or None,
            event=event or None,
            date_from=date_from or None,
            date_to=date_to or None,
            limit=safe_limit,
        )
        return {
            "summary": ctx.db.get_telemetry_summary(),
            "budget": ctx.db.get_budget_status(ctx.cfg.budget),
            "rows": rows,
            "events": events,
        }

    @app.get("/api/telemetry/export")
    def api_telemetry_export(
        format: Literal["csv", "jsonl"] = "csv",
        source: Literal["telemetry", "events"] = "telemetry",
        job_id: int | None = None,
        step: str | None = None,
        provider: str | None = None,
        tier: str | None = None,
        event: str | None = None,
        limit: int = 500,
    ) -> Response:
        ctx = get_ctx()
        safe_limit = max(1, min(limit, 1000))
        if source == "events":
            records = get_subtask_logger(ctx.cfg.storage.log_file).read_events(
                job_id=job_id, step=step or None, event=event or None, limit=safe_limit
            )
            filename_base = "subtask_events"
        else:
            records = ctx.db.query_telemetry(
                job_id=job_id,
                step=step or None,
                provider=provider or None,
                tier=tier or None,
                limit=safe_limit,
            )
            filename_base = "token_telemetry"

        content = serialize_records(records, format)
        media_type = "application/x-ndjson" if format == "jsonl" else "text/csv"
        return Response(
            content=content,
            media_type=media_type,
            headers={"Content-Disposition": f'attachment; filename="{filename_base}.{format}"'},
        )

    @app.get("/api/jobs/{job_id}")
    def api_get_job(job_id: int) -> dict[str, Any]:
        ctx = get_ctx()
        job = ctx.db.get_job(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Job not found")
        loops = ctx.db.get_review_loops(job_id)
        staging_root = resolve_path(ctx.cfg.storage.staging_dir)
        cv_text = ""
        cl_text = ""
        lint_info = None
        if job.get("cv_path"):
            p = ensure_within_dir(resolve_path(str(job["cv_path"])), staging_root)
            if p.exists():
                cv_text = read_docx_text(p)
        if job.get("cover_letter_path"):
            p = ensure_within_dir(resolve_path(str(job["cover_letter_path"])), staging_root)
            if p.exists():
                cl_text = read_docx_text(p)
        if cv_text or cl_text:
            lint_info = lint_document(cv_text + "\n" + cl_text, ctx.cfg.review_gate.banned_phrases)
        master_path = resolve_master_cv_path(ctx.cfg)
        master_facts = extract_master_cv_facts(master_path) if master_path.exists() else {"sections": {}}
        return {
            "job": job,
            "review_loops": loops,
            "cv_preview": cv_text,
            "cover_letter_preview": cl_text,
            "lint": lint_info,
            "master_cv_sections": master_facts.get("sections", {}),
        }

    @app.delete("/api/jobs/{job_id}")
    def api_delete_job(job_id: int) -> dict[str, Any]:
        ctx = get_ctx()
        deleted = ctx.db.delete_job(job_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Job not found")
        return {"deleted": True, "job_id": job_id}

    @app.post("/api/jobs/discover")
    def api_discover(req: DiscoverRequest) -> dict[str, Any]:
        ctx = get_ctx()
        try:
            return run_discover(
                cfg=ctx.cfg,
                db=ctx.db,
                router=ctx.router,
                drive=ctx.drive,
                portal=req.portal,
                url=req.url,
                jd_text=req.jd_text,
                title=req.title,
                company=req.company,
                location=req.location,
            )
        except BudgetExceededError as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/jobs/discover-batch")
    def api_discover_batch(req: BatchDiscoverRequest) -> dict[str, Any]:
        ctx = get_ctx()
        try:
            return run_discover_batch(
                raw_findings=req.raw_findings,
                cfg=ctx.cfg,
                db=ctx.db,
                router=ctx.router,
                drive=ctx.drive,
                log_to_reports=req.log_to_reports,
            )
        except BudgetExceededError as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/jobs/log-reports")
    def api_log_surfaced_reports(req: LogReportsRequest | None = None) -> dict[str, Any]:
        ctx = get_ctx()
        body = req or LogReportsRequest()
        try:
            return run_log_surfaced_to_reports(
                cfg=ctx.cfg,
                db=ctx.db,
                drive=ctx.drive,
                job_ids=body.job_ids,
                limit=body.limit,
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/pipeline/daily-scan")
    def api_daily_scan(req: DailyScanRequest | None = None) -> dict[str, Any]:
        ctx = get_ctx()
        body = req or DailyScanRequest()
        try:
            return run_daily_scan(
                cfg=ctx.cfg,
                db=ctx.db,
                router=ctx.router,
                drive=ctx.drive,
                lookback_hours=body.lookback_hours,
                portal_names=body.portals,
                log_to_reports=body.log_to_reports,
                max_per_portal=body.max_per_portal,
            )
        except BudgetExceededError as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/jobs/{job_id}/fetch-jd")
    def api_fetch_job_jd(job_id: int) -> dict[str, Any]:
        ctx = get_ctx()
        try:
            return run_fetch_job_details(
                job_id=job_id,
                cfg=ctx.cfg,
                db=ctx.db,
                dry_run=ctx.cfg.app.dry_run,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except PermissionDeniedError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

    @app.post("/api/jobs/{job_id}/decision")
    def api_decision(job_id: int, req: DecisionRequest) -> dict[str, Any]:
        ctx = get_ctx()
        job = ctx.db.get_job(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Job not found")
        mapping = {
            "approve": "approved",
            "hold": "hold",
            "discard": "discarded",
            "mark_applied": "applied",
        }
        new_status = mapping[req.action]
        ctx.db.update_job_fields(job_id, status=new_status, local_decision_at=utc_now_iso())
        ctx.db.log_step_run("decision", "ok", f"Human action: {req.action} -> {new_status}", job_id=job_id)
        sync_res = None
        if req.action == "mark_applied" and job.get("cv_path") and job.get("cover_letter_path"):
            try:
                sync_res = run_sync(job_id=job_id, cfg=ctx.cfg, db=ctx.db, drive=ctx.drive)
            except Exception as exc:
                ctx.db.log_step_run("sync", "error", f"Mark Applied sync failed: {exc}", job_id=job_id)
                status_code = 503 if "rateLimitExceeded" in str(exc) or "RATE_LIMIT_EXCEEDED" in str(exc) else 400
                raise HTTPException(status_code=status_code, detail=str(exc)) from exc
        return {"job_id": job_id, "status": new_status, "sync": sync_res}

    @app.post("/api/jobs/{job_id}/generate")
    def api_generate(job_id: int, req: GenerateRequest | None = None) -> dict[str, Any]:
        ctx = get_ctx()
        if req and req.archetype:
            ctx.db.update_job_fields(job_id, archetype=req.archetype)
        try:
            return run_generate(job_id=job_id, cfg=ctx.cfg, db=ctx.db, router=ctx.router, drive=ctx.drive)
        except BudgetExceededError as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/jobs/{job_id}/fetch-drive-docs")
    def api_fetch_drive_docs(job_id: int) -> dict[str, Any]:
        ctx = get_ctx()
        try:
            return run_fetch_drive_docs(job_id=job_id, cfg=ctx.cfg, db=ctx.db, drive=ctx.drive)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (ValueError, RuntimeError) as exc:
            status_code = 503 if "rateLimitExceeded" in str(exc) or "RATE_LIMIT_EXCEEDED" in str(exc) else 400
            raise HTTPException(status_code=status_code, detail=str(exc)) from exc

    @app.post("/api/jobs/{job_id}/review")
    def api_review(job_id: int, req: ReviewRequest | None = None) -> dict[str, Any]:
        ctx = get_ctx()
        try:
            return run_review(
                job_id=job_id,
                cfg=ctx.cfg,
                db=ctx.db,
                router=ctx.router,
                auto_revise=req.auto_revise if req else True,
                drive=ctx.drive,
                audit_only=req.audit_only if req else False,
            )
        except BudgetExceededError as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/jobs/{job_id}/sync")
    def api_sync(job_id: int) -> dict[str, Any]:
        ctx = get_ctx()
        try:
            return run_sync(job_id=job_id, cfg=ctx.cfg, db=ctx.db, drive=ctx.drive)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/sync/pull")
    def api_pull_from_drive() -> dict[str, Any]:
        ctx = get_ctx()
        try:
            return run_pull(cfg=ctx.cfg, db=ctx.db, drive=ctx.drive)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/jobs/{job_id}/prefill")
    def api_prefill(job_id: int) -> dict[str, Any]:
        ctx = get_ctx()
        try:
            return run_prefill(job_id=job_id, cfg=ctx.cfg, db=ctx.db, dry_run=ctx.cfg.app.dry_run)
        except PermissionDeniedError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/pipeline/run-full")
    def api_run_full(req: DiscoverRequest) -> dict[str, Any]:
        ctx = get_ctx()
        if not ctx.cfg.app.dry_run:
            raise HTTPException(status_code=403, detail="run-full auto-approves jobs and is allowed only in dry-run mode.")
        try:
            disc = run_discover(
                cfg=ctx.cfg,
                db=ctx.db,
                router=ctx.router,
                drive=ctx.drive,
                portal=req.portal,
                url=req.url,
                jd_text=req.jd_text,
                title=req.title,
                company=req.company,
                location=req.location,
            )
            jid = int(disc["job_id"])
            ctx.db.update_job_fields(jid, status="approved")
            phase_b = execute_phase_b_for_job(
                job_id=jid,
                cfg=ctx.cfg,
                db=ctx.db,
                router=ctx.router,
                drive=ctx.drive,
                stages="generate_and_review",
                auto_revise=True,
                audit_only=False,
                auto_sync=True,
                force_regenerate=True,
            )
            return {
                "discover": disc,
                "generate": phase_b["generate"],
                "review": phase_b["review"],
                "sync": phase_b["sync"],
            }
        except BudgetExceededError as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/pipeline/bulk-phase-b", status_code=202)
    def api_start_bulk_phase_b(req: BulkPhaseBRequest) -> dict[str, Any]:
        ctx = get_ctx()
        try:
            return run_bulk_phase_b(
                job_ids=req.job_ids,
                cfg=ctx.cfg,
                db_path=db_path_override or ctx.db.db_path,
                config_path=config_path,
                env_path=env_path_override,
                stages=req.stages,
                auto_revise=req.auto_revise,
                audit_only=req.audit_only,
                auto_sync=req.auto_sync,
                archetype_overrides=req.archetype_overrides,
                force_regenerate=req.force_regenerate,
                dry_run=dry_run or ctx.cfg.app.dry_run,
            )
        except BudgetExceededError as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/pipeline/bulk-phase-b/latest")
    def api_get_latest_bulk_phase_b() -> dict[str, Any]:
        ctx = get_ctx()
        batch = ctx.db.get_latest_batch_run()
        return batch if batch is not None else {"id": None, "status": "idle", "items": []}

    @app.get("/api/pipeline/bulk-phase-b/{batch_id}")
    def api_get_bulk_phase_b(batch_id: int) -> dict[str, Any]:
        ctx = get_ctx()
        batch = ctx.db.get_batch_run(batch_id)
        if not batch:
            raise HTTPException(status_code=404, detail=f"Batch run {batch_id} not found.")
        return batch

    @app.post("/api/pipeline/bulk-phase-b/{batch_id}/cancel")
    def api_cancel_bulk_phase_b(batch_id: int) -> dict[str, Any]:
        ctx = get_ctx()
        batch = ctx.db.request_batch_cancel(batch_id)
        if not batch:
            raise HTTPException(status_code=404, detail=f"Batch run {batch_id} not found.")
        return batch

    @app.get("/api/config")
    def api_get_config() -> dict[str, Any]:
        ctx = get_ctx()
        return _redacted_config(ctx.cfg)

    @app.put("/api/config/thresholds")
    def api_update_thresholds(req: ConfigUpdateRequest) -> dict[str, Any]:
        ctx = get_ctx()
        cfg = ctx.cfg
        if req.dry_run is not None:
            cfg.app.dry_run = req.dry_run
        if req.ats_direct_only_discovery is not None:
            cfg.app.ats_direct_only_discovery = req.ats_direct_only_discovery
        if req.review_threshold is not None:
            cfg.review_gate.review_threshold = req.review_threshold
        if req.max_review_loops is not None:
            cfg.review_gate.max_review_loops = req.max_review_loops
        if req.ats_multi_req_collision is not None:
            cfg.escalation.ats_multi_req_collision = req.ats_multi_req_collision
        if req.borderline_fit_min is not None:
            cfg.escalation.borderline_fit_min = req.borderline_fit_min
        if req.borderline_fit_max is not None:
            cfg.escalation.borderline_fit_max = req.borderline_fit_max
        if req.review_score_below is not None:
            cfg.escalation.review_score_below = req.review_score_below
        if req.budget_enabled is not None:
            cfg.budget.enabled = req.budget_enabled
        if req.daily_usd_cap is not None:
            cfg.budget.daily_usd_cap = req.daily_usd_cap
        if req.monthly_usd_cap is not None:
            cfg.budget.monthly_usd_cap = req.monthly_usd_cap
        if req.max_tokens_per_job is not None:
            cfg.budget.max_tokens_per_job = req.max_tokens_per_job
        if req.soft_downgrade_pct is not None:
            cfg.budget.soft_downgrade_pct = req.soft_downgrade_pct
        if req.hard_stop_at_cap is not None:
            cfg.budget.hard_stop_at_cap = req.hard_stop_at_cap

        target = config_path or DEFAULT_CONFIG_PATH
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(yaml.safe_dump(cfg.model_dump(), sort_keys=False), encoding="utf-8")
        return _redacted_config(cfg)

    def _vault_payload(cfg: Any, vault_status: dict[str, Any] | None = None) -> dict[str, Any]:
        return {
            "vault_status": vault_status if vault_status is not None else get_vault_status(cfg, env_path=env_path_override),
            "portal_credentials": check_portal_credentials_status(cfg, env_path=env_path_override),
            "provider_health": check_provider_health(cfg, env_path=env_path_override),
            "mcp_env_health": check_mcp_env_key_health(cfg, env_path=env_path_override),
            "mcp_test_cache": mcp_test_cache,
        }

    @app.get("/api/vault/status")
    def api_vault_status() -> dict[str, Any]:
        ctx = get_ctx()
        return _vault_payload(ctx.cfg)

    @app.post("/api/vault/setup")
    def api_vault_setup(req: VaultSetupRequest) -> dict[str, Any]:
        ctx = get_ctx()
        try:
            status = setup_or_rotate_vault(
                ctx.cfg,
                req.passphrase,
                current_passphrase=req.current_passphrase,
                remember_in_keyring=req.remember_in_keyring,
                env_path=env_path_override,
            )
        except VaultLockedError as exc:
            raise HTTPException(status_code=423, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return _vault_payload(ctx.cfg, vault_status=status)

    @app.post("/api/vault/unlock")
    def api_vault_unlock(req: VaultUnlockRequest) -> dict[str, Any]:
        ctx = get_ctx()
        try:
            status = unlock_vault(
                ctx.cfg,
                req.passphrase,
                remember_in_keyring=req.remember_in_keyring,
                env_path=env_path_override,
            )
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return _vault_payload(ctx.cfg, vault_status=status)

    @app.post("/api/vault/lock")
    def api_vault_lock(req: VaultLockRequest | None = None) -> dict[str, Any]:
        ctx = get_ctx()
        status = lock_vault(
            ctx.cfg,
            clear_keyring_slot=bool(req.clear_keyring_slot) if req else False,
            env_path=env_path_override,
        )
        return _vault_payload(ctx.cfg, vault_status=status)

    @app.put("/api/credentials")
    def api_save_credentials(req: PortalCredentialsRequest) -> dict[str, Any]:
        ctx = get_ctx()
        try:
            cred_path = save_portal_credentials(
                req.portal,
                req.email,
                req.password,
                ctx.cfg,
                passphrase=req.passphrase,
                remember_in_keyring=req.remember_in_keyring,
            )
        except VaultLockedError as exc:
            raise HTTPException(status_code=423, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        # Never echo email, password, or passphrase back in HTTP response
        return {
            "status": "saved",
            "portal": req.portal.strip().lower(),
            "stored_in": cred_path.name,
            **_vault_payload(ctx.cfg),
        }

    @app.delete("/api/credentials/{portal_name}")
    def api_delete_credentials(portal_name: str) -> dict[str, Any]:
        ctx = get_ctx()
        try:
            deleted = delete_portal_credentials(portal_name, ctx.cfg)
        except VaultLockedError as exc:
            raise HTTPException(status_code=423, detail=str(exc)) from exc
        return {
            "deleted": deleted,
            "portal": portal_name,
            **_vault_payload(ctx.cfg),
        }

    @app.post("/api/credentials/{portal_name}/test")
    def api_test_credentials(portal_name: str) -> dict[str, Any]:
        ctx = get_ctx()
        try:
            scraper = EgoLiteScraper(ctx.cfg, dry_run=ctx.cfg.app.dry_run)
            return scraper.test_portal_login(portal_name)
        except PermissionDeniedError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/portals")
    def api_upsert_portal(req: PortalUpsertRequest) -> dict[str, Any]:
        ctx = get_ctx()
        cleaned_urls: list[str] = []
        for u in req.search_urls:
            u_stripped = u.strip()
            if not u_stripped:
                continue
            try:
                kind, _ = validate_scrape_target(u_stripped)
                if kind != "http":
                    raise ValueError("Portal search URLs must use public http:// or https://.")
            except (ValueError, FileNotFoundError, PermissionError) as exc:
                raise HTTPException(status_code=400, detail=f"Invalid search URL '{u_stripped}': {exc}") from exc
            cleaned_urls.append(u_stripped)

        portal_slug = req.name.strip().lower().replace("-", "_").replace(" ", "_")
        p_cfg = PortalConfig(
            enabled=req.enabled,
            driver=req.driver,
            fallback_driver=req.fallback_driver,
            auth_mode=req.auth_mode,
            source_class=req.source_class,
            credentials_env_prefix=portal_slug.upper(),
            ego_space=f"job-ops-{portal_slug}",
            search_urls=cleaned_urls,
            rate_limit_rpm=req.rate_limit_rpm,
        )
        try:
            slug, updated_cfg = upsert_portal_config(portal_slug, p_cfg, ctx.cfg, config_path=config_path)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {
            "status": "saved",
            "portal": slug,
            "config": _redacted_config(updated_cfg),
        }

    @app.delete("/api/portals/{portal_name}")
    def api_delete_portal(portal_name: str) -> dict[str, Any]:
        ctx = get_ctx()
        if portal_name == "direct_ats":
            raise HTTPException(status_code=400, detail="Cannot delete core 'direct_ats' portal.")
        deleted = delete_portal_config(portal_name, ctx.cfg, config_path=config_path)
        if not deleted:
            raise HTTPException(status_code=404, detail=f"Portal '{portal_name}' not found.")
        return {
            "deleted": True,
            "portal": portal_name,
            "config": _redacted_config(ctx.cfg),
        }

    @app.post("/api/mcp-servers")
    def api_upsert_mcp_server(req: MCPServerUpsertRequest) -> dict[str, Any]:
        ctx = get_ctx()
        slug = normalize_slug(req.id)
        exists = slug in ctx.cfg.mcp_servers
        if exists and not req.replace_existing:
            raise HTTPException(
                status_code=409,
                detail=f"MCP server '{req.id}' already exists. Use edit flow to replace existing config.",
            )
        env_refs = [v.strip() for v in req.env_refs if v.strip()]
        allowed_roles = [v.strip().lower() for v in req.allowed_roles if v.strip()]
        allowed_phases = [v.strip().lower() for v in req.allowed_phases if v.strip()]
        allowed_tools = [v.strip() for v in req.allowed_tools if v.strip()]
        try:
            mcp_cfg = MCPServerConfig(
                enabled=req.enabled,
                transport=req.transport,
                command=req.command.strip(),
                args=[v.strip() for v in req.args if v.strip()],
                cwd=req.cwd.strip(),
                env_refs=env_refs,
                allowed_roles=allowed_roles,
                allowed_phases=allowed_phases or ["discover"],
                allowed_tools=allowed_tools,
                timeout_seconds=req.timeout_seconds,
                max_output_bytes=req.max_output_bytes,
                search_provider_order=[v.strip().lower() for v in req.search_provider_order if v.strip()],
                failover_on_empty_results=req.failover_on_empty_results,
                firecrawl_max_limit=req.firecrawl_max_limit,
                provider_monthly_search_caps=req.provider_monthly_search_caps,
                require_searxng_json=req.require_searxng_json,
            )
            slug, updated_cfg = upsert_mcp_server_config(req.id, mcp_cfg, ctx.cfg, config_path=config_path)
        except (ValueError, ValidationError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        mcp_test_cache.pop(slug, None)
        return {
            "status": "saved",
            "mode": "updated" if exists else "created",
            "mcp_server": slug,
            "config": _redacted_config(updated_cfg),
        }

    @app.delete("/api/mcp-servers/{server_id}")
    def api_delete_mcp_server(server_id: str) -> dict[str, Any]:
        ctx = get_ctx()
        deleted = delete_mcp_server_config(server_id, ctx.cfg, config_path=config_path)
        if not deleted:
            raise HTTPException(status_code=404, detail=f"MCP server '{server_id}' not found.")
        for key in list(mcp_test_cache.keys()):
            if key not in ctx.cfg.mcp_servers:
                mcp_test_cache.pop(key, None)
        return {
            "deleted": True,
            "mcp_server": server_id,
            "config": _redacted_config(ctx.cfg),
        }

    @app.post("/api/mcp-servers/{server_id}/test")
    def api_test_mcp_server(server_id: str) -> dict[str, Any]:
        ctx = get_ctx()
        slug = normalize_slug(server_id)
        if slug not in ctx.cfg.mcp_servers:
            raise HTTPException(status_code=404, detail=f"MCP server '{server_id}' not found.")
        try:
            result = test_mcp_server(server_id, ctx.cfg, env_path=env_path_override)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        mcp_test_cache[result["server"]] = result
        ctx.db.log_step_run(
            "mcp_server_test",
            "ok" if result.get("ok") else "error",
            f"{result.get('server')} [{result.get('status')}] {result.get('message')}",
        )
        get_subtask_logger(ctx.cfg.storage.log_file).log(
            "mcp_server_test",
            step="config",
            status="ok" if result.get("ok") else "error",
            details={
                "server": result.get("server"),
                "status": result.get("status"),
                "tool_count": result.get("tool_count", 0),
            },
        )
        return result

    @app.put("/api/mcp-env-keys")
    def api_save_mcp_env_key(req: MCPEnvKeyRequest) -> dict[str, Any]:
        ctx = get_ctx()
        try:
            key, stored_in = save_mcp_env_key(
                req.key,
                req.value,
                ctx.cfg,
                passphrase=req.passphrase,
                remember_in_keyring=req.remember_in_keyring,
                env_path=env_path_override,
            )
        except VaultLockedError as exc:
            raise HTTPException(status_code=423, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {
            "status": "saved",
            "key": key,
            "stored_in": stored_in.name,
            **_vault_payload(ctx.cfg),
        }

    @app.delete("/api/mcp-env-keys/{env_key}")
    def api_delete_mcp_env_key(env_key: str) -> dict[str, Any]:
        ctx = get_ctx()
        try:
            deleted = delete_mcp_env_key(env_key, ctx.cfg, env_path=env_path_override)
        except VaultLockedError as exc:
            raise HTTPException(status_code=423, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {
            "deleted": deleted,
            "key": env_key.strip().upper(),
            **_vault_payload(ctx.cfg),
        }

    @app.post("/api/mcp-env-keys/{env_key}/test")
    def api_test_mcp_env_key(env_key: str) -> dict[str, Any]:
        ctx = get_ctx()
        try:
            return test_mcp_env_key(env_key, ctx.cfg, env_path=env_path_override)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.put("/api/providers/keys")
    def api_save_provider_key(req: ProviderKeyRequest) -> dict[str, Any]:
        ctx = get_ctx()
        try:
            key_env, env_file = save_provider_api_key(
                req.provider,
                req.api_key,
                ctx.cfg,
                passphrase=req.passphrase,
                remember_in_keyring=req.remember_in_keyring,
                env_path=env_path_override,
            )
        except VaultLockedError as exc:
            raise HTTPException(status_code=423, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        # Never echo API key or passphrase back in HTTP response
        return {
            "status": "saved",
            "provider": req.provider.strip().lower(),
            "key_env": key_env,
            "stored_in": env_file.name,
            **_vault_payload(ctx.cfg),
        }

    @app.delete("/api/providers/keys/{provider_name}")
    def api_delete_provider_key(provider_name: str) -> dict[str, Any]:
        ctx = get_ctx()
        try:
            deleted = delete_provider_api_key(provider_name, ctx.cfg, env_path=env_path_override)
        except VaultLockedError as exc:
            raise HTTPException(status_code=423, detail=str(exc)) from exc
        return {
            "deleted": deleted,
            "provider": provider_name,
            **_vault_payload(ctx.cfg),
        }

    @app.post("/api/providers/{provider_name}/test")
    def api_test_provider_key(provider_name: str) -> dict[str, Any]:
        ctx = get_ctx()
        try:
            return test_provider_key(provider_name, ctx.cfg, env_path=env_path_override)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/google-oauth/status")
    def api_google_oauth_status() -> dict[str, Any]:
        ctx = get_ctx()
        return {"google_oauth_status": get_google_oauth_status(ctx.cfg)}

    @app.put("/api/google-oauth/backend")
    def api_set_google_backend(req: GoogleBackendRequest) -> dict[str, Any]:
        ctx = get_ctx()
        try:
            updated = save_google_backend(req.backend, ctx.cfg, config_path=config_path)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {
            "status": "saved",
            "google_oauth_status": get_google_oauth_status(updated),
            "config": _redacted_config(updated),
        }

    @app.post("/api/google-oauth/start")
    def api_google_oauth_start(req: GoogleOAuthStartRequest | None = None) -> dict[str, Any]:
        ctx = get_ctx()
        try:
            res = start_google_oauth_loopback(
                ctx.cfg,
                raw_json=req.raw_json if req else "",
                client_id=req.client_id if req else "",
                client_secret=req.client_secret if req else "",
            )
            return res
        except VaultLockedError as exc:
            raise HTTPException(status_code=423, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/google-oauth/disconnect")
    def api_google_oauth_disconnect() -> dict[str, Any]:
        ctx = get_ctx()
        try:
            st = disconnect_google_oauth(ctx.cfg)
        except VaultLockedError as exc:
            raise HTTPException(status_code=423, detail=str(exc)) from exc
        return {
            "status": "disconnected",
            "google_oauth_status": st,
            "config": _redacted_config(ctx.cfg),
        }

    @app.get("/api/permissions")
    def api_permissions() -> dict[str, Any]:
        return {"matrix": get_permission_matrix()}

    ui_dist = REPO_ROOT / "ui" / "dist"
    if ui_dist.exists() and (ui_dist / "index.html").exists():
        assets_dir = ui_dist / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}")
        def serve_spa(full_path: str) -> Any:
            if full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="Not found")
            return FileResponse(str(ui_dist / "index.html"))
    else:
        @app.get("/")
        def fallback_root() -> HTMLResponse:
            return HTMLResponse(
                "<html><body><h2>Jobboard QA API Running</h2>"
                "<p>Build the frontend with <code>cd ui && npm install && npm run build</code>.</p>"
                "</body></html>"
            )

    return app
