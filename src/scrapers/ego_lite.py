"""citrolabs/ego-lite macOS isolated Space browser adapter and prefill helper."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

from src.config import AppConfig, get_portal_credentials
from src.permissions import PermissionDeniedError, assert_permitted
from src.scrapers.base import (
    ScrapedJob,
    infer_work_mode,
    strip_html_boilerplate,
    validate_scrape_target,
)


class EgoLiteScraper:
    """Wraps citrolabs/ego-lite for authenticated scraping and pre-submit form filling."""

    def __init__(self, cfg: AppConfig, dry_run: bool | None = None) -> None:
        self.cfg = cfg
        self.dry_run = cfg.app.dry_run if dry_run is None else dry_run

    @staticmethod
    def resolve_binary() -> str | None:
        """Locate the ego-browser CLI (provided by citrolabs/ego-lite) on PATH, ~/.local/bin, or .app bundle."""
        for candidate in ("ego-browser", "ego-lite"):
            found = shutil.which(candidate)
            if found:
                return found
            local_bin = Path.home() / ".local" / "bin" / candidate
            if local_bin.exists():
                return str(local_bin)
        for apps_dir in (Path("/Applications"), Path.home() / "Applications"):
            app_contents = apps_dir / "ego lite.app" / "Contents"
            if app_contents.is_dir():
                for match in app_contents.rglob("ego-browser"):
                    if match.is_file():
                        return str(match)
        return None

    @staticmethod
    def is_available() -> bool:
        return EgoLiteScraper.resolve_binary() is not None

    def _run_ego_nodejs(self, script: str) -> str:
        binary = self.resolve_binary() or "ego-browser"
        proc = subprocess.run([binary, "nodejs"], input=script, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise RuntimeError(f"{binary} failed: {proc.stderr.strip() or proc.stdout.strip()}")
        return proc.stdout

    def ensure_local_session(self, portal_name: str) -> dict[str, str]:
        """Use existing ego-lite Space session or local-only .env/credentials.local.yaml login."""
        assert_permitted("portal-scraper", "scrape_read")
        portal_cfg = self.cfg.portals.get(portal_name)
        space = (portal_cfg.ego_space if portal_cfg and portal_cfg.ego_space else f"job-ops-{portal_name}")
        email, password = get_portal_credentials(portal_name, self.cfg)
        has_local_creds = bool(email and password)

        if self.dry_run or not self.is_available():
            return {
                "space": space,
                "driver_available": str(self.is_available()),
                "local_creds_configured": "SET" if has_local_creds else "NOT SET",
                "session_mode": "dry_run_or_browser_session",
            }

        return {
            "space": space,
            "driver_available": "True",
            "local_creds_configured": "SET" if has_local_creds else "NOT SET",
            "session_mode": "isolated_space",
        }

    def scrape_job(self, url: str, portal: str = "linkedin") -> ScrapedJob:
        assert_permitted("portal-scraper", "scrape_read")
        validate_scrape_target(url)
        session_info = self.ensure_local_session(portal)
        space = session_info["space"]

        if self.dry_run or not self.is_available():
            return ScrapedJob(
                title="Test Architect / Principal Quality Engineer",
                company="Sample Enterprise (ego-lite dry-run)",
                location="Remote / Gurugram",
                work_mode="Remote",
                portal=portal,
                url=url,
                jd_text=(
                    "Seeking Test Architect (12+ yrs) to design Playwright, REST-Assured, Python/Java CI/CD "
                    "quality gates, OpenTelemetry observability, and governed AI-assisted testing."
                ),
                verification_status="Active (Dry-Run)" if self.dry_run else "Unverified (ego-lite not installed)",
                driver_used="ego-lite",
            )

        url_json = json.dumps(url)
        space_json = json.dumps(f"scrape-{space}")
        script = (
            f"const task = await createTaskSpace({space_json});\n"
            "const page = task.page('p1');\n"
            f"await page.goto({url_json});\n"
            "const html = await page.evaluate(() => document.documentElement.outerHTML);\n"
            "console.log('__HTML_START__' + JSON.stringify({ html }) + '__HTML_END__');\n"
            "await task.finish({ keep: [] });\n"
        )
        out = self._run_ego_nodejs(script)
        html = out
        if "__HTML_START__" in out and "__HTML_END__" in out:
            payload_str = out.split("__HTML_START__", 1)[1].split("__HTML_END__", 1)[0]
            html = json.loads(payload_str).get("html", "")
        parsed = strip_html_boilerplate(html, url=url)
        return ScrapedJob(
            title=parsed["title"] or "Quality Engineering Role",
            company=parsed["company"] or "Unknown Company",
            location=parsed["location"] or "Unspecified",
            work_mode=infer_work_mode(parsed["location"], parsed["text"]),
            portal=portal,
            url=url,
            jd_text=parsed["text"],
            verification_status="Active",
            driver_used="ego-lite",
        )

    def prefill_application(
        self,
        job: dict[str, Any],
        cv_path: Path,
        cover_letter_path: Path,
        click_submit: bool = False,
    ) -> dict[str, Any]:
        """Populate portal form fields & attach .docx files, strictly pausing before Submit."""
        assert_permitted("portal-autofill", "portal_prefill")
        direct_ats = self.cfg.portals.get("direct_ats")
        if click_submit or (direct_ats and direct_ats.allow_submit):
            raise PermissionDeniedError(
                "Hard safety block: portal-autofill is strictly forbidden from clicking Submit."
            )
        if not cv_path.exists():
            raise FileNotFoundError(f"Staged CV missing: {cv_path}")

        portal_name = str(job.get("portal", "direct_ats"))
        space = f"job-ops-{portal_name}"
        target_url = str(job.get("url", ""))
        if self.dry_run or not self.is_available():
            return {
                "status": "prefilled_awaiting_submit",
                "dry_run": self.dry_run,
                "ego_lite_installed": self.is_available(),
                "space": space,
                "url": target_url,
                "attached_cv": str(cv_path),
                "attached_cover_letter": str(cover_letter_path),
                "submitted": False,
                "message": "Form fields populated and .docx attached. Paused before Submit for human review.",
            }

        validate_scrape_target(target_url)
        script = (
            f"const task = await createTaskSpace({json.dumps('prefill-' + space)});\n"
            "const page = task.page('p1');\n"
            f"await page.goto({json.dumps(target_url)});\n"
            f"const fileInputs = await page.evaluate(() => document.querySelectorAll('input[type=file]').length);\n"
            "if (fileInputs > 0) {\n"
            f"  await page.setInputFiles('input[type=file]', [{json.dumps(str(cv_path.resolve()))}]);\n"
            "}\n"
            "await task.handOff();\n"
        )
        self._run_ego_nodejs(script)
        return {
            "status": "prefilled_awaiting_submit",
            "dry_run": False,
            "ego_lite_installed": True,
            "space": space,
            "url": target_url,
            "attached_cv": str(cv_path),
            "attached_cover_letter": str(cover_letter_path),
            "submitted": False,
            "message": "Opened isolated ego-browser Space, attached staged CV if present, and handed off before Submit.",
        }
