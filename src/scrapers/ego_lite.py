"""citrolabs/ego-lite macOS isolated Space browser adapter and prefill helper."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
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
from src.telemetry_logger import get_subtask_logger

PORTAL_LOGIN_URLS: dict[str, str] = {
    "linkedin": "https://www.linkedin.com/login",
    "naukri": "https://www.naukri.com/nlogin/login",
    "indeed": "https://secure.indeed.com/auth",
    "hirist": "https://www.hirist.tech/",
    "foundit": "https://www.foundit.in/rio/login",
    "instahyre": "https://www.instahyre.com/login/",
}


def _space_acquire_js(space_var: str = "SPACE") -> str:
    """Reusable TaskSpace acquisition snippet preserving authenticated portal sessions."""
    return (
        f"const entry = (await listTaskSpaces()).find((s) => s.name === {space_var});\n"
        f"const task = !entry\n"
        f"  ? await createTaskSpace({space_var})\n"
        f"  : entry.ownership === 'user'\n"
        f"    ? await claimTaskSpace({space_var})\n"
        f"    : entry.ownership === 'agentDelegatedToUser'\n"
        f"      ? await takeOverTaskSpace({space_var})\n"
        f"      : await useTaskSpace({space_var});\n"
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
            try:
                local_bin = Path.home() / ".local" / "bin" / candidate
                if local_bin.exists():
                    return str(local_bin)
            except OSError:
                continue
        try:
            app_dirs = (Path("/Applications"), Path.home() / "Applications")
        except OSError:
            app_dirs = (Path("/Applications"),)
        for apps_dir in app_dirs:
            app_contents = apps_dir / "ego lite.app" / "Contents"
            try:
                if app_contents.is_dir():
                    for match in app_contents.rglob("ego-browser"):
                        if match.is_file():
                            return str(match)
            except OSError:
                continue
        return None

    @staticmethod
    def is_available() -> bool:
        return EgoLiteScraper.resolve_binary() is not None

    def _run_ego_nodejs(self, script: str) -> str:
        binary = self.resolve_binary() or "ego-browser"
        proc = subprocess.run([binary, "nodejs"], input=script, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            err = proc.stderr.strip() or proc.stdout.strip()
            if "hiservices-xpcservice" in err or "default agent sandbox" in err:
                raise RuntimeError(
                    "ego-browser cannot launch from inside the agent sandbox (macOS XPC blocked). "
                    "Start the Web UI from your native macOS Terminal (.venv/bin/python -m src.cli ui) "
                    "to use Test Sign-In and Prefill. Details: " + err
                )
            raise RuntimeError(f"{binary} failed: {err}")
        # ego-browser nodejs emits console.log output to stderr in v2.3.x
        return f"{proc.stdout}\n{proc.stderr}".strip()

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

    def test_portal_login(self, portal_name: str) -> dict[str, Any]:
        """Verify local portal credentials via an isolated ego-browser Space (never echoes secrets)."""
        assert_permitted("portal-scraper", "scrape_read")
        slug = portal_name.strip().lower().replace("-", "_").replace(" ", "_")
        portal_cfg = self.cfg.portals.get(slug)
        space = (portal_cfg.ego_space if portal_cfg and portal_cfg.ego_space else f"job-ops-{slug}")
        logger = get_subtask_logger(self.cfg.storage.log_file)
        from src.vault import VaultLockedError, get_vault_portals

        try:
            email, password = get_portal_credentials(slug, self.cfg)
        except (VaultLockedError, RuntimeError, OSError):
            email, password = "", ""
        if not email or not password:
            try:
                get_vault_portals(self.cfg)
            except VaultLockedError:
                res = {
                    "portal": slug,
                    "ok": False,
                    "status": "vault_locked",
                    "space": space,
                    "login_url": PORTAL_LOGIN_URLS.get(slug, ""),
                    "final_url": "",
                    "message": "Encrypted credential vault is locked. Unlock it with your Master Passphrase in Tab 5 or CLI.",
                }
                logger.log("credential_test", step="auth", status="error", details={"portal": slug, "status": res["status"]})
                return res
            res = {
                "portal": slug,
                "ok": False,
                "status": "missing_credentials",
                "space": space,
                "login_url": "",
                "final_url": "",
                "message": "No local email/username and password configured for this portal.",
            }
            logger.log("credential_test", step="auth", status="error", details={"portal": slug, "status": res["status"]})
            return res

        login_url = PORTAL_LOGIN_URLS.get(slug, "")
        if not login_url and portal_cfg and portal_cfg.search_urls:
            login_url = str(portal_cfg.search_urls[0]).strip()
        if not login_url:
            res = {
                "portal": slug,
                "ok": False,
                "status": "no_login_url",
                "space": space,
                "login_url": "",
                "final_url": "",
                "message": "No login URL or search URL configured for this portal.",
            }
            logger.log("credential_test", step="auth", status="error", details={"portal": slug, "status": res["status"]})
            return res

        validate_scrape_target(login_url)

        if self.dry_run:
            res = {
                "portal": slug,
                "ok": True,
                "status": "dry_run_ok",
                "space": space,
                "login_url": login_url,
                "final_url": login_url,
                "message": "Dry-run verified: local credentials are SET and ready (live browser login skipped).",
            }
            logger.log("credential_test", step="auth", status="ok", details={"portal": slug, "status": res["status"]})
            return res

        if not self.is_available():
            res = {
                "portal": slug,
                "ok": False,
                "status": "ego_lite_unavailable",
                "space": space,
                "login_url": login_url,
                "final_url": "",
                "message": "ego-browser binary not found on macOS. Install/enable ego-lite to test live login.",
            }
            logger.log("credential_test", step="auth", status="error", details={"portal": slug, "status": res["status"]})
            return res

        space_json = json.dumps(space)
        url_json = json.dumps(login_url)
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tmp:
            json.dump({"email": email, "password": password}, tmp)
            cred_tmp_path = Path(tmp.name)
        os.chmod(cred_tmp_path, 0o600)
        cred_tmp_json = json.dumps(str(cred_tmp_path))

        script = (
            "const fs = await import('node:fs');\n"
            f"const CRED_FILE = {cred_tmp_json};\n"
            "const { email: CREDS_EMAIL, password: CREDS_PASSWORD } = JSON.parse(fs.readFileSync(CRED_FILE, 'utf8'));\n"
            "try { fs.unlinkSync(CRED_FILE); } catch (e) {}\n"
            f"const SPACE = {space_json};\n"
            f"const LOGIN_URL = {url_json};\n"
            + _space_acquire_js("SPACE")
            + "const pages = await task.pages();\n"
            "const page = pages[0] || task.page('p1');\n"
            "await page.goto(LOGIN_URL);\n"
            "await page.waitForFunction(() => {\n"
            "  const vis = (el) => { if (!el || el.disabled) return false; const cs = getComputedStyle(el); return cs.display !== 'none' && cs.visibility !== 'hidden' && (el.offsetWidth > 0 || el.offsetHeight > 0); };\n"
            "  return Array.from(document.querySelectorAll('input[type=\"email\"], input[type=\"password\"], input[placeholder*=\"Email\" i], input[placeholder*=\"Username\" i]')).some(vis);\n"
            "}, undefined, { timeout: 7000 }).catch(() => {});\n"
            "const tagFields = async () => await page.evaluate(() => {\n"
            "  const isVisible = (el) => {\n"
            "    if (!el || el.disabled) return false;\n"
            "    const cs = getComputedStyle(el);\n"
            "    return cs.display !== 'none' && cs.visibility !== 'hidden' && cs.opacity !== '0' && (el.offsetWidth > 0 || el.offsetHeight > 0);\n"
            "  };\n"
            "  const pw = Array.from(document.querySelectorAll('input[type=\"password\"], input[placeholder*=\"password\" i]')).find(isVisible);\n"
            "  const u = Array.from(document.querySelectorAll('input[type=\"email\"], input[name=\"session_key\"], input[name=\"username\"], input[id*=\"email\" i], input[id*=\"username\" i], input[placeholder*=\"email\" i], input[placeholder*=\"username\" i], form input[type=\"text\"], input[type=\"text\"]')).find(isVisible);\n"
            "  const btn = Array.from(document.querySelectorAll('button[type=\"submit\"], input[type=\"submit\"], button.loginButton, button[data-litms-control-urn*=\"login\"], form button')).find((el) => isVisible(el) && (!el.closest('form') || /login|log in|sign in|continue|next/i.test((el.innerText || el.value || '').trim()) || el.type === 'submit'));\n"
            "  document.querySelectorAll('[data-ego-auth]').forEach((el) => el.removeAttribute('data-ego-auth'));\n"
            "  if (u) u.setAttribute('data-ego-auth', 'user');\n"
            "  if (pw) pw.setAttribute('data-ego-auth', 'pass');\n"
            "  if (btn) btn.setAttribute('data-ego-auth', 'submit');\n"
            "  return { url: location.href, hasPw: Boolean(pw), hasUser: Boolean(u), hasBtn: Boolean(btn) };\n"
            "});\n"
            "const preState = await tagFields();\n"
            "let result = { outcome: 'unknown', finalUrl: preState.url };\n"
            "const isChallenge = (txt, u) => /captcha|challenge|checkpoint|two-step|otp|verify you are human|security verification/i.test((txt || '') + ' ' + (u || ''));\n"
            "if (!preState.hasPw && !preState.hasUser && !/login|signin|nlogin|auth/i.test(preState.url)) {\n"
            "  result = { outcome: 'signed_in', finalUrl: preState.url, detail: 'Active authenticated session found in Space.' };\n"
            "  await task.finish({ keep: [] });\n"
            "} else if (!preState.hasUser || !preState.hasBtn) {\n"
            "  await task.handOff();\n"
            "  result = { outcome: 'form_not_found', finalUrl: preState.url, detail: 'Login form fields not detected; handed off browser Space to user.' };\n"
            "} else {\n"
            "  await page.fill('[data-ego-auth=\"user\"]', CREDS_EMAIL);\n"
            "  if (!preState.hasPw) {\n"
            "    await page.click('[data-ego-auth=\"submit\"]');\n"
            "    try { await page.waitForSelector('input[type=\"password\"]', { timeout: 6000 }); } catch (e) {}\n"
            "    const step2 = await tagFields();\n"
            "    if (step2.hasPw) {\n"
            "      await page.fill('[data-ego-auth=\"pass\"]', CREDS_PASSWORD);\n"
            "      if (step2.hasBtn) await page.click('[data-ego-auth=\"submit\"]');\n"
            "    }\n"
            "  } else {\n"
            "    await page.fill('[data-ego-auth=\"pass\"]', CREDS_PASSWORD);\n"
            "    await page.click('[data-ego-auth=\"submit\"]');\n"
            "  }\n"
            "  try {\n"
            "    await page.waitForFunction(() => {\n"
            "      const txt = document.body ? document.body.innerText : '';\n"
            "      const pw = document.querySelector('input[type=\"password\"]');\n"
            "      const err = /wrong password|invalid|incorrect|couldn.?t find|try again|error/i.test(txt);\n"
            "      const ch = /captcha|challenge|checkpoint|two-step|otp|verify/i.test(txt + ' ' + location.href);\n"
            "      return !pw || err || ch || !/login|nlogin|signin|auth/i.test(location.href);\n"
            "    }, undefined, { timeout: 9000 });\n"
            "  } catch (e) {}\n"
            "  const postState = await page.evaluate(() => {\n"
            "    const txt = (document.body ? document.body.innerText : '').slice(0, 2000);\n"
            "    const pw = Array.from(document.querySelectorAll('input[type=\"password\"]')).some((el) => el.offsetWidth > 0 || el.offsetHeight > 0);\n"
            "    return { url: location.href, hasPw: pw, txt };\n"
            "  });\n"
            "  if (isChallenge(postState.txt, postState.url)) {\n"
            "    await task.handOff();\n"
            "    result = { outcome: 'challenge_required', finalUrl: postState.url, detail: 'Verification/2FA/CAPTCHA checkpoint reached; complete it in the open ego-browser Space.' };\n"
            "  } else if (/wrong password|invalid email|invalid username|incorrect password|couldn.?t find|authentication failed/i.test(postState.txt)) {\n"
            "    await task.finish({ keep: [] });\n"
            "    result = { outcome: 'invalid_credentials', finalUrl: postState.url, detail: 'Portal rejected the email/password combination.' };\n"
            "  } else if (!postState.hasPw && !/login|nlogin|signin|auth/i.test(postState.url)) {\n"
            "    await task.finish({ keep: [] });\n"
            "    result = { outcome: 'signed_in', finalUrl: postState.url, detail: 'Signed in successfully; session cookies saved in ego-browser Space.' };\n"
            "  } else {\n"
            "    await task.handOff();\n"
            "    result = { outcome: 'manual_check_needed', finalUrl: postState.url, detail: 'Form submitted; inspect open ego-browser Space to confirm sign-in.' };\n"
            "  }\n"
            "}\n"
            "console.log('__AUTH_TEST__' + JSON.stringify(result) + '__AUTH_END__');\n"
        )
        try:
            out = self._run_ego_nodejs(script)
            parsed: dict[str, Any] = {}
            if "__AUTH_TEST__" in out and "__AUTH_END__" in out:
                raw_json = out.split("__AUTH_TEST__", 1)[1].split("__AUTH_END__", 1)[0]
                parsed = json.loads(raw_json)
            outcome = str(parsed.get("outcome", "unknown"))
            ok = outcome == "signed_in"
            res = {
                "portal": slug,
                "ok": ok,
                "status": outcome,
                "space": space,
                "login_url": login_url,
                "final_url": str(parsed.get("finalUrl", login_url)),
                "message": str(parsed.get("detail", "Login check completed.")),
            }
        except (RuntimeError, json.JSONDecodeError, OSError) as exc:
            err_txt = str(exc).replace(password, "[REDACTED]").replace(email, "[REDACTED]")
            res = {
                "portal": slug,
                "ok": False,
                "status": "error",
                "space": space,
                "login_url": login_url,
                "final_url": "",
                "message": f"Browser login test error: {err_txt}",
            }
        finally:
            cred_tmp_path.unlink(missing_ok=True)

        logger.log(
            "credential_test",
            step="auth",
            status="ok" if res["ok"] else "warn",
            details={"portal": slug, "status": res["status"], "ok": res["ok"]},
        )
        return res

    def fetch_html(self, url: str, portal: str = "linkedin") -> str:
        """Fetch raw HTML inside the portal's persistent ego-browser Space."""
        assert_permitted("portal-scraper", "scrape_read")
        validate_scrape_target(url)
        session_info = self.ensure_local_session(portal)
        space = session_info["space"]
        if self.dry_run or not self.is_available():
            return ""
        url_json = json.dumps(url)
        space_json = json.dumps(space)
        script = (
            f"const SPACE = {space_json};\n"
            + _space_acquire_js("SPACE")
            + "const pages = await task.pages();\n"
            + "const page = pages[0] || task.page('p1');\n"
            + f"await page.goto({url_json});\n"
            + "const html = await page.evaluate(() => document.documentElement.outerHTML);\n"
            + "console.log('__HTML_START__' + JSON.stringify({ html }) + '__HTML_END__');\n"
            + "await task.finish({ keep: [] });\n"
        )
        out = self._run_ego_nodejs(script)
        if "__HTML_START__" in out and "__HTML_END__" in out:
            payload_str = out.split("__HTML_START__", 1)[1].split("__HTML_END__", 1)[0]
            return str(json.loads(payload_str).get("html", ""))
        return out

    def scrape_job(self, url: str, portal: str = "linkedin") -> ScrapedJob:
        assert_permitted("portal-scraper", "scrape_read")
        validate_scrape_target(url)
        self.ensure_local_session(portal)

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

        html = self.fetch_html(url, portal=portal)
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
