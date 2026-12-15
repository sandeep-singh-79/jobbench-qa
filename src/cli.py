"""Standalone Python 3.12+ CLI for Agentic Job Ops."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer
import uvicorn
from rich.console import Console
from rich.table import Table

from src.config import (
    PortalConfig,
    auto_wire_local_config,
    check_portal_credentials_status,
    check_provider_health,
    load_config,
    save_portal_credentials,
    upsert_portal_config,
)
from src.pipeline import (
    build_runtime,
    run_daily_scan,
    run_discover,
    run_generate,
    run_prefill,
    run_pull,
    run_review,
    run_sync,
)
from src.scrapers.base import validate_scrape_target
from src.scrapers.ego_lite import EgoLiteScraper
from src.telemetry_logger import get_subtask_logger, serialize_records

app = typer.Typer(help="Agentic Job Search & Application Operations CLI")
console = Console()


@app.command()
def doctor(
    config_path: Annotated[Path | None, typer.Option("--config", help="Path to config YAML")] = None,
    auto_wire: Annotated[bool, typer.Option("--auto-wire", help="Generate gitignored config/config.yaml from active providers")] = False,
) -> None:
    """Verify providers, fallback chain, local portal credentials (SET/NOT SET), and ego-lite."""
    if auto_wire:
        out = auto_wire_local_config()
        console.print(f"[green]Auto-wired local config:[/green] {out}")

    cfg = load_config(config_path)
    health = check_provider_health(cfg)
    creds = check_portal_credentials_status(cfg)

    tbl = Table(title="AI Provider Readiness (Secrets Never Printed)")
    tbl.add_column("Provider")
    tbl.add_column("Key Env")
    tbl.add_column("Key Status")
    tbl.add_column("Reachable")
    tbl.add_column("Ready")
    for name, info in health.items():
        tbl.add_row(
            name,
            str(info["key_env"] or "-"),
            str(info["key_status"]),
            str(info["reachable"]) if info["reachable"] is not None else "-",
            "YES" if info["ready"] else "NO",
        )
    console.print(tbl)

    ctbl = Table(title="Local-Only Portal Credentials (SET / NOT SET)")
    ctbl.add_column("Portal")
    ctbl.add_column("Email")
    ctbl.add_column("Password")
    for pname, cinfo in creds.items():
        ctbl.add_row(pname, cinfo["email_status"], cinfo["password_status"])
    console.print(ctbl)

    console.print(f"Worker Primary: [cyan]{cfg.tiers['worker'].primary}[/cyan]")
    console.print(f"Worker Fallbacks: {cfg.tiers['worker'].fallback_chain}")
    console.print(f"Advisor Primary: [cyan]{cfg.tiers['advisor'].primary}[/cyan]")
    console.print(
        f"Budget Guardrail: {'ENABLED' if cfg.budget.enabled else 'DISABLED'} "
        f"(daily=${cfg.budget.daily_usd_cap:.2f}, monthly=${cfg.budget.monthly_usd_cap:.2f}, "
        f"soft_downgrade={int(cfg.budget.soft_downgrade_pct * 100)}%)"
    )
    console.print(f"ego-lite installed: {'YES' if EgoLiteScraper.is_available() else 'NO (fallback/dry-run available)'}")
    from src.google_oauth import get_google_oauth_status

    g_st = get_google_oauth_status(cfg)
    console.print(
        f"Google Backend: [cyan]{g_st['resolved_backend']}[/cyan] "
        f"(configured={g_st['configured_backend']}, cli_shims={'YES' if g_st['cli_available'] else 'NO'}, "
        f"oauth_connected={'YES' if g_st['connected'] else 'NO'})"
    )


@app.command()
def setup(
    config_path: Annotated[Path | None, typer.Option("--config", help="Path to config YAML")] = None,
) -> None:
    """Interactive local-only setup wizard for encrypted vault, providers, portals, and credentials."""
    from src.vault import get_vault_status, setup_or_rotate_vault, unlock_vault

    out = auto_wire_local_config(output_path=config_path)
    cfg = load_config(out)
    console.print(f"[green]Auto-wired local config:[/green] {out}")

    v_status = get_vault_status(cfg)
    vault_passphrase: str | None = None
    remember_keyring = True
    if not v_status["initialized"]:
        if typer.confirm(
            "Initialize AES-256-GCM encrypted credential vault with a Master Passphrase (recommended; migrates any plaintext credentials.local.yaml)?",
            default=True,
        ):
            while True:
                p1 = typer.prompt("Master Passphrase (min 8 chars)", hide_input=True)
                p2 = typer.prompt("Confirm Master Passphrase", hide_input=True)
                if p1 != p2:
                    console.print("[red]Passphrases do not match. Try again.[/red]")
                    continue
                remember_keyring = typer.confirm(
                    "Cache unlock key in OS Keychain for zero-prompt daily runs?", default=True
                )
                res = setup_or_rotate_vault(cfg, p1, remember_in_keyring=remember_keyring)
                vault_passphrase = p1
                console.print(
                    f"[green]Encrypted vault ready:[/green] {res['vault_file']} "
                    f"(migrated {res.get('migrated_legacy_count', 0)} plaintext entries)."
                )
                break
    elif v_status["locked"] and typer.confirm(
        "Encrypted credential vault is locked (e.g. new user account). Unlock it now?", default=True
    ):
        p1 = typer.prompt("Vault Master Passphrase", hide_input=True)
        remember_keyring = typer.confirm("Cache unlock key in this user's OS Keychain?", default=True)
        unlock_vault(cfg, p1, remember_in_keyring=remember_keyring)
        vault_passphrase = p1
        console.print("[green]Encrypted vault unlocked.[/green]")

    if typer.confirm("Configure local-only portal credentials (stored in encrypted vault, chmod 600)?", default=True):
        for portal_name in sorted(cfg.portals.keys()):
            if cfg.portals[portal_name].auth_mode == "public":
                continue
            if typer.confirm(f"Enter local credentials for '{portal_name}'?", default=False):
                email = typer.prompt(f"{portal_name} email/username")
                password = typer.prompt(f"{portal_name} password", hide_input=True)
                cred_file = save_portal_credentials(
                    portal_name,
                    email,
                    password,
                    cfg,
                    passphrase=vault_passphrase,
                    remember_in_keyring=remember_keyring,
                )
                console.print(f"[green]Saved '{portal_name}' credentials securely in {cred_file} (chmod 600).[/green]")

    if typer.confirm("Add a custom job portal to scrape?", default=False):
        name = typer.prompt("Portal slug (e.g. instahyre, wellfound, cutshort)")
        driver = typer.prompt("Driver (ego-lite or bs4)", default="bs4")
        auth_mode = typer.prompt("Auth mode (public, browser_session, browser_session_or_local_env)", default="public")
        url = typer.prompt("Search URL (https://...)")
        validate_scrape_target(url)
        slug, cfg = upsert_portal_config(
            name,
            PortalConfig(
                enabled=True,
                driver=driver,
                fallback_driver="ego-lite" if driver == "bs4" else "bs4",
                auth_mode=auth_mode,
                credentials_env_prefix=name.upper(),
                ego_space=f"job-ops-{name.lower()}",
                search_urls=[url],
            ),
            cfg,
            config_path=out,
        )
        console.print(f"[green]Added portal '{slug}' to {out}.[/green]")


@app.command()
def discover(
    portal: Annotated[str | None, typer.Option("--portal", help="Portal name (linkedin, naukri, hirist, direct_ats)")] = None,
    url: Annotated[str | None, typer.Option("--url", help="Direct job URL or local HTML fixture")] = None,
    jd_file: Annotated[Path | None, typer.Option("--jd-file", help="Path to local JD text/markdown file")] = None,
    title: Annotated[str | None, typer.Option("--title", help="Job title override")] = None,
    company: Annotated[str | None, typer.Option("--company", help="Company name override")] = None,
    location: Annotated[str | None, typer.Option("--location", help="Location override")] = None,
    dry_run: Annotated[bool, typer.Option("--dry-run", help="Use deterministic mock LLM and offline Drive")] = False,
    config_path: Annotated[Path | None, typer.Option("--config")] = None,
) -> None:
    """Phase A: Scrape/ingest JD, deduplicate, score fitment, and stage for approval."""
    ctx = build_runtime(config_path, dry_run)
    jd_text = jd_file.read_text(encoding="utf-8") if jd_file else None
    result = run_discover(
        cfg=ctx.cfg,
        db=ctx.db,
        router=ctx.router,
        drive=ctx.drive,
        portal=portal,
        url=url,
        jd_text=jd_text,
        title=title,
        company=company,
        location=location,
    )
    console.print_json(json.dumps(result))


@app.command("daily-scan")
def daily_scan(
    lookback_hours: Annotated[int, typer.Option("--lookback-hours", help="0 = Auto (72h Mon / 48h Tue-Fri)")] = 0,
    log_reports: Annotated[bool, typer.Option("--log-reports", help="Also log newly surfaced rows to QA Leadership Reports")] = False,
    dry_run: Annotated[bool, typer.Option("--dry-run")] = False,
    config_path: Annotated[Path | None, typer.Option("--config")] = None,
) -> None:
    """Unified multi-portal daily discovery scan (auto Monday 72h / weekday 48h lookback)."""
    ctx = build_runtime(config_path, dry_run)
    result = run_daily_scan(
        cfg=ctx.cfg,
        db=ctx.db,
        router=ctx.router,
        drive=ctx.drive,
        lookback_hours=lookback_hours if lookback_hours > 0 else None,
        log_to_reports=log_reports,
    )
    console.print_json(json.dumps(result))


@app.command()
def generate(
    job_id: Annotated[int, typer.Option("--job-id", help="SQLite job ID")],
    force: Annotated[bool, typer.Option("--force", help="Bypass approval gate for manual CLI runs")] = False,
    dry_run: Annotated[bool, typer.Option("--dry-run")] = False,
    config_path: Annotated[Path | None, typer.Option("--config")] = None,
) -> None:
    """Phase B1: Generate tailored .docx CV and Cover Letter inside staging/."""
    ctx = build_runtime(config_path, dry_run)
    result = run_generate(job_id=job_id, cfg=ctx.cfg, db=ctx.db, router=ctx.router, force=force, drive=ctx.drive)
    console.print_json(json.dumps(result))


@app.command()
def review(
    job_id: Annotated[int, typer.Option("--job-id", help="SQLite job ID")],
    no_auto_revise: Annotated[bool, typer.Option("--no-auto-revise", help="Run single review pass without Loop 2 regeneration")] = False,
    audit_only: Annotated[bool, typer.Option("--audit-only", help="Read-only audit only (auto-fetches Drive docs; never overwrites Drive/CVs)")] = False,
    dry_run: Annotated[bool, typer.Option("--dry-run")] = False,
    config_path: Annotated[Path | None, typer.Option("--config")] = None,
) -> None:
    """Phase B2: Run strictly read-only Recruiter Red-Team Gate (>= 7.0, <= 2 loops)."""
    ctx = build_runtime(config_path, dry_run)
    result = run_review(
        job_id=job_id,
        cfg=ctx.cfg,
        db=ctx.db,
        router=ctx.router,
        auto_revise=not no_auto_revise,
        drive=ctx.drive,
        audit_only=audit_only,
    )
    console.print_json(json.dumps(result))


@app.command()
def sync(
    job_id: Annotated[int, typer.Option("--job-id", help="SQLite job ID")],
    dry_run: Annotated[bool, typer.Option("--dry-run")] = False,
    config_path: Annotated[Path | None, typer.Option("--config")] = None,
) -> None:
    """Phase C1: Upload approved staging/ files to Drive and append targeted Tracker row."""
    ctx = build_runtime(config_path, dry_run)
    result = run_sync(job_id=job_id, cfg=ctx.cfg, db=ctx.db, drive=ctx.drive)
    console.print_json(json.dumps(result))


@app.command()
def prefill(
    job_id: Annotated[int, typer.Option("--job-id", help="SQLite job ID")],
    dry_run: Annotated[bool, typer.Option("--dry-run")] = False,
    config_path: Annotated[Path | None, typer.Option("--config")] = None,
) -> None:
    """Phase C2: Populate application form via ego-lite, pausing strictly before Submit."""
    ctx = build_runtime(config_path, dry_run)
    result = run_prefill(job_id=job_id, cfg=ctx.cfg, db=ctx.db, dry_run=ctx.cfg.app.dry_run)
    console.print_json(json.dumps(result))


@app.command()
def pull(
    dry_run: Annotated[bool, typer.Option("--dry-run")] = False,
    config_path: Annotated[Path | None, typer.Option("--config")] = None,
) -> None:
    """Pull historical jobs from Google Drive Tracker & QA Leadership Reports into SQLite."""
    ctx = build_runtime(config_path, dry_run)
    result = run_pull(cfg=ctx.cfg, db=ctx.db, drive=ctx.drive)
    console.print_json(json.dumps(result))


@app.command()
def telemetry(
    job_id: Annotated[int | None, typer.Option("--job-id", help="Filter by SQLite job ID")] = None,
    step: Annotated[str | None, typer.Option("--step", help="Filter by pipeline step")] = None,
    provider: Annotated[str | None, typer.Option("--provider", help="Filter by provider name")] = None,
    event: Annotated[str | None, typer.Option("--event", help="Filter JSONL sub-task event name")] = None,
    limit: Annotated[int, typer.Option("--limit", help="Max rows to show")] = 25,
    export: Annotated[Path | None, typer.Option("--export", help="Optional .csv or .jsonl export path")] = None,
    config_path: Annotated[Path | None, typer.Option("--config")] = None,
) -> None:
    """Inspect budget spend, token telemetry, and high-value JSONL sub-task logs."""
    ctx = build_runtime(config_path, dry_run=False)
    budget = ctx.db.get_budget_status(ctx.cfg.budget)
    rows = ctx.db.query_telemetry(job_id=job_id, step=step, provider=provider, limit=limit)
    events = get_subtask_logger(ctx.cfg.storage.log_file).read_events(
        job_id=job_id, step=step, event=event, limit=limit
    )

    console.print(
        f"[bold]Budget:[/bold] Today=${budget['today_usd']:.4f}/${budget['daily_usd_cap']:.2f} "
        f"({budget['daily_pct']}%) | Month=${budget['month_usd']:.4f}/${budget['monthly_usd_cap']:.2f} "
        f"({budget['monthly_pct']}%)"
    )

    tbl = Table(title=f"Recent Token Telemetry ({len(rows)} rows)")
    tbl.add_column("ID")
    tbl.add_column("Step")
    tbl.add_column("Provider / Model")
    tbl.add_column("Tokens (in/out)")
    tbl.add_column("Cost ($)")
    tbl.add_column("Status")
    for r in rows:
        tbl.add_row(
            str(r["id"]),
            f"{r['step']} ({r['tier']})",
            f"{r['provider']}/{r['model']}",
            f"{r['input_tokens']}/{r['output_tokens']}",
            f"${float(r.get('cost_usd', 0.0)):.4f}",
            str(r["status"]),
        )
    console.print(tbl)

    ev_tbl = Table(title=f"High-Value Sub-Task Events ({len(events)} events)")
    ev_tbl.add_column("Time")
    ev_tbl.add_column("Event")
    ev_tbl.add_column("Step")
    ev_tbl.add_column("Job")
    ev_tbl.add_column("Status")
    ev_tbl.add_column("Details")
    for ev in events:
        ev_tbl.add_row(
            str(ev.get("ts", ""))[:19],
            str(ev.get("event", "")),
            str(ev.get("step", "")),
            str(ev.get("job_id") or "-"),
            str(ev.get("status", "")),
            json.dumps(ev.get("details", {}))[:80],
        )
    console.print(ev_tbl)

    if export is not None:
        export.parent.mkdir(parents=True, exist_ok=True)
        fmt = "jsonl" if export.suffix.lower() == ".jsonl" else "csv"
        export.write_text(serialize_records(rows, fmt), encoding="utf-8")
        console.print(f"[green]Exported {len(rows)} telemetry rows to {export}[/green]")


@app.command()
def ui(
    host: Annotated[str, typer.Option("--host")] = "127.0.0.1",
    port: Annotated[int, typer.Option("--port")] = 8420,
    dry_run: Annotated[bool, typer.Option("--dry-run")] = False,
    config_path: Annotated[Path | None, typer.Option("--config")] = None,
) -> None:
    """Launch local FastAPI + React dashboard on http://127.0.0.1:8420."""
    from src.web.app import create_app

    fastapi_app = create_app(config_path=config_path, dry_run=dry_run)
    console.print(f"[green]Launching Agentic Job Ops Dashboard:[/green] http://{host}:{port}")
    uvicorn.run(fastapi_app, host=host, port=port, log_level="info")


@app.command()
def vault(
    action: Annotated[str, typer.Argument(help="status | setup | unlock | lock")] = "status",
    no_keyring: Annotated[bool, typer.Option("--no-keyring", help="Do not cache unlock key in OS Keychain")] = False,
    clear_keyring: Annotated[bool, typer.Option("--clear-keyring", help="With lock, also remove OS Keychain slot")] = False,
    config_path: Annotated[Path | None, typer.Option("--config")] = None,
) -> None:
    """Manage dual-slot AES-256-GCM encrypted credential vault (passphrase + OS keyring)."""
    from src.vault import get_vault_status, lock_vault, setup_or_rotate_vault, unlock_vault

    cfg = load_config(config_path)
    act = action.strip().lower()
    if act == "status":
        console.print_json(json.dumps(get_vault_status(cfg)))
    elif act == "setup":
        st = get_vault_status(cfg)
        curr = typer.prompt("Current Vault Passphrase", hide_input=True) if st["locked"] else None
        p1 = typer.prompt("New Master Passphrase (min 8 chars)", hide_input=True)
        p2 = typer.prompt("Confirm Master Passphrase", hide_input=True)
        if p1 != p2:
            raise typer.BadParameter("Passphrases do not match.")
        res = setup_or_rotate_vault(cfg, p1, current_passphrase=curr, remember_in_keyring=not no_keyring)
        console.print_json(json.dumps(res))
    elif act == "unlock":
        p1 = typer.prompt("Vault Master Passphrase", hide_input=True)
        res = unlock_vault(cfg, p1, remember_in_keyring=not no_keyring)
        console.print_json(json.dumps(res))
    elif act == "lock":
        res = lock_vault(cfg, clear_keyring_slot=clear_keyring)
        console.print_json(json.dumps(res))
    else:
        raise typer.BadParameter("Action must be one of: status, setup, unlock, lock.")


@app.command(name="google-auth")
def google_auth(
    client_secret_file: Annotated[
        Path | None,
        typer.Option("--client-secret-file", help="Path to Google Cloud OAuth Desktop client_secret_*.json"),
    ] = None,
    backend: Annotated[
        str | None,
        typer.Option("--backend", help="Set google_drive.backend: auto | cli | api"),
    ] = None,
    config_path: Annotated[Path | None, typer.Option("--config")] = None,
) -> None:
    """Connect Google Drive & Sheets via PKCE loopback OAuth and save encrypted refresh token in vault."""
    from src.config import save_google_backend
    from src.google_oauth import (
        get_google_oauth_status,
        start_google_oauth_loopback,
        wait_for_oauth_flow,
    )
    from src.vault import VaultLockedError, get_vault_status, unlock_vault

    cfg = load_config(config_path)
    if backend is not None:
        cfg = save_google_backend(backend, cfg, config_path=config_path)
        console.print(f"[green]Google backend set to:[/green] {cfg.google_drive.backend}")

    vst = get_vault_status(cfg)
    if not vst["initialized"]:
        raise typer.BadParameter("Initialize the encrypted vault first via 'job-ops vault setup' or Tab 5.")
    if vst["locked"]:
        pw = typer.prompt("Vault Master Passphrase to unlock", hide_input=True)
        unlock_vault(cfg, pw)

    raw_json = ""
    client_id = ""
    client_secret = ""
    if client_secret_file is not None:
        raw_json = client_secret_file.read_text(encoding="utf-8")
    else:
        st = get_google_oauth_status(cfg)
        if not st["client_configured"]:
            json_or_id = typer.prompt("Path to client_secret_*.json (or paste Google Client ID)").strip()
            p = Path(json_or_id).expanduser()
            if p.exists() and p.is_file():
                raw_json = p.read_text(encoding="utf-8")
            else:
                client_id = json_or_id
                client_secret = typer.prompt("Google OAuth Client Secret", hide_input=True).strip()

    try:
        started = start_google_oauth_loopback(cfg, raw_json=raw_json, client_id=client_id, client_secret=client_secret)
    except VaultLockedError as exc:
        raise typer.BadParameter(str(exc)) from exc

    auth_url = started["auth_url"]
    console.print(f"\n[cyan]Opening Google consent screen in browser:[/cyan]\n{auth_url}\n")
    typer.launch(auth_url)
    res = wait_for_oauth_flow(timeout_seconds=240)
    if res.get("error"):
        raise typer.Exit(code=1)
    console.print("[green]Google Drive & Sheets connected and encrypted in vault.[/green]")
    console.print_json(json.dumps(get_google_oauth_status(cfg)))


if __name__ == "__main__":
    app()
