"""Google OAuth Desktop (PKCE loopback) and encrypted refresh-token manager."""

from __future__ import annotations

import base64
import hashlib
import html
import json
import secrets
import shutil
import threading
import time
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse

import httpx

from src.config import AppConfig, resolve_google_backend, resolve_path
from src.vault import (
    clear_google_oauth_creds,
    get_google_oauth_creds,
    get_vault_status,
    save_google_oauth_creds,
)

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_ABOUT_URL = "https://www.googleapis.com/drive/v3/about?fields=user(emailAddress)"
GOOGLE_OAUTH_SCOPES = [
    "https://www.googleapis.com/auth/drive",
    "https://www.googleapis.com/auth/spreadsheets",
]

# In-memory short-lived access tokens keyed by resolved vault path: (access_token, expires_at_epoch)
_ACCESS_TOKEN_CACHE: dict[Path, tuple[str, float]] = {}
_FLOW_LOCK = threading.Lock()
_ACTIVE_FLOW: dict[str, Any] | None = None


def _pkce_pair() -> tuple[str, str]:
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode("ascii")
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def parse_google_client_config(
    raw_json: str = "",
    client_id: str = "",
    client_secret: str = "",
) -> tuple[str, str]:
    """Extract (client_id, client_secret) from Google Cloud Desktop OAuth JSON or direct fields."""
    if raw_json.strip():
        try:
            data = json.loads(raw_json)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid Google OAuth client JSON: {exc}") from exc
        if isinstance(data, dict):
            node = data.get("installed") or data.get("web") or data
            if isinstance(node, dict):
                cid = str(node.get("client_id", "") or "").strip()
                csec = str(node.get("client_secret", "") or "").strip()
                if cid and csec:
                    return cid, csec
        raise ValueError("Google OAuth JSON must contain client_id and client_secret (Desktop app JSON).")

    cid = client_id.strip()
    csec = client_secret.strip()
    if not cid or not csec:
        raise ValueError("Provide either Google Cloud OAuth Desktop JSON or both Client ID and Client Secret.")
    return cid, csec


def get_google_oauth_status(cfg: AppConfig) -> dict[str, Any]:
    """Return non-secret Google backend and OAuth connection readiness."""
    vstatus = get_vault_status(cfg)
    g_meta = (vstatus.get("oauth_meta") or {}).get("google") or {}
    cli_available = bool(shutil.which("gdrive") and shutil.which("gsheets"))
    with _FLOW_LOCK:
        flow_pending = bool(_ACTIVE_FLOW and not _ACTIVE_FLOW.get("done"))
        flow_error = str(_ACTIVE_FLOW.get("error", "")) if _ACTIVE_FLOW else ""

    return {
        "configured_backend": cfg.google_drive.backend,
        "resolved_backend": resolve_google_backend(cfg),
        "cli_available": cli_available,
        "vault_initialized": bool(vstatus.get("initialized")),
        "vault_locked": bool(vstatus.get("locked")),
        "client_configured": bool(g_meta.get("client_configured")),
        "connected": bool(g_meta.get("connected")),
        "client_id_masked": str(g_meta.get("client_id_masked", "")),
        "email": str(g_meta.get("email", "")),
        "flow_pending": flow_pending,
        "flow_error": flow_error,
    }


def save_google_oauth_client(
    cfg: AppConfig,
    *,
    raw_json: str = "",
    client_id: str = "",
    client_secret: str = "",
) -> dict[str, Any]:
    """Store Google OAuth Client ID + Secret in the encrypted vault without logging secrets."""
    cid, csec = parse_google_client_config(raw_json=raw_json, client_id=client_id, client_secret=client_secret)
    existing = get_google_oauth_creds(cfg) or {}
    payload: dict[str, Any] = {
        "client_id": cid,
        "client_secret": csec,
        "scopes": list(GOOGLE_OAUTH_SCOPES),
    }
    if existing.get("client_id") == cid and existing.get("refresh_token"):
        payload["refresh_token"] = existing["refresh_token"]
        if existing.get("email"):
            payload["email"] = existing["email"]
        if existing.get("connected_at"):
            payload["connected_at"] = existing["connected_at"]
    save_google_oauth_creds(cfg, payload)
    _ACCESS_TOKEN_CACHE.pop(resolve_path(cfg.storage.vault_file).resolve(), None)
    return get_google_oauth_status(cfg)


def clear_google_access_token_cache(vault_path: Path | None = None) -> None:
    """Evict cached in-memory Google access tokens (all vaults or a specific resolved vault)."""
    if vault_path is None:
        _ACCESS_TOKEN_CACHE.clear()
    else:
        _ACCESS_TOKEN_CACHE.pop(vault_path.resolve(), None)


def _extract_oauth_error(resp: httpx.Response) -> str:
    try:
        err_json = resp.json()
        if isinstance(err_json, dict):
            code = str(err_json.get("error", "") or "").strip()
            desc = str(err_json.get("error_description", "") or "").strip()
            if code and desc:
                return f"{code}: {desc}"[:180]
            if code or desc:
                return (code or desc)[:180]
    except ValueError:
        pass
    return f"HTTP {resp.status_code}"


def disconnect_google_oauth(cfg: AppConfig) -> dict[str, Any]:
    """Clear stored Google OAuth credentials, RAM token cache, and any active loopback flow."""
    global _ACTIVE_FLOW

    clear_google_access_token_cache(resolve_path(cfg.storage.vault_file))
    with _FLOW_LOCK:
        old = _ACTIVE_FLOW
        if old and isinstance(old.get("server"), HTTPServer):
            try:
                old["server"].shutdown()
                old["server"].server_close()
            except OSError:
                pass
        _ACTIVE_FLOW = None
    clear_google_oauth_creds(cfg)
    return get_google_oauth_status(cfg)


def build_google_auth_url(client_id: str, redirect_uri: str, state: str, code_challenge: str) -> str:
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(GOOGLE_OAUTH_SCOPES),
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    return f"{GOOGLE_AUTH_URL}?{urlencode(params)}"


def exchange_code_for_tokens(
    *,
    client_id: str,
    client_secret: str,
    code: str,
    redirect_uri: str,
    code_verifier: str,
    timeout: float = 20.0,
) -> dict[str, Any]:
    """Exchange OAuth authorization code + PKCE verifier for access and refresh tokens."""
    with httpx.Client(timeout=timeout) as client:
        resp = client.post(
            GOOGLE_TOKEN_URL,
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "code": code,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
                "code_verifier": code_verifier,
            },
        )
        if resp.status_code != 200:
            raise RuntimeError(f"Google token exchange failed ({_extract_oauth_error(resp)}).")
        tok = resp.json()
        access_token = str(tok.get("access_token", "")).strip()
        refresh_token = str(tok.get("refresh_token", "")).strip()
        if not access_token:
            raise RuntimeError("Google token exchange did not return an access_token.")
        email = ""
        try:
            about = client.get(GOOGLE_ABOUT_URL, headers={"Authorization": f"Bearer {access_token}"})
            if about.status_code == 200:
                email = str((about.json().get("user") or {}).get("emailAddress", "") or "")
        except httpx.HTTPError:
            pass
        return {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "expires_in": int(tok.get("expires_in", 3600) or 3600),
            "email": email,
        }


def get_google_access_token(cfg: AppConfig, *, force_refresh: bool = False, timeout: float = 20.0) -> str:
    """Return a valid in-memory Google access token, refreshing via encrypted vault refresh_token."""
    vault_key = resolve_path(cfg.storage.vault_file).resolve()
    if not force_refresh:
        cached = _ACCESS_TOKEN_CACHE.get(vault_key)
        if cached and cached[1] > time.time() + 60.0:
            return cached[0]

    creds = get_google_oauth_creds(cfg)
    if not creds or not creds.get("refresh_token"):
        raise RuntimeError(
            "Google OAuth is not connected yet. Connect it in Tab 5 (Config) or run 'job-ops google-auth'."
        )
    client_id = str(creds.get("client_id", "")).strip()
    client_secret = str(creds.get("client_secret", "")).strip()
    refresh_token = str(creds.get("refresh_token", "")).strip()
    if not (client_id and client_secret and refresh_token):
        raise RuntimeError("Stored Google OAuth credentials are incomplete; reconnect in Tab 5 or 'job-ops google-auth'.")

    with httpx.Client(timeout=timeout) as client:
        resp = client.post(
            GOOGLE_TOKEN_URL,
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            },
        )
        if resp.status_code != 200:
            raise RuntimeError(f"Google OAuth token refresh failed ({_extract_oauth_error(resp)}).")
        data = resp.json()
    access_token = str(data.get("access_token", "")).strip()
    if not access_token:
        raise RuntimeError("Google OAuth refresh response missing access_token.")
    ttl = max(120, int(data.get("expires_in", 3600) or 3600))
    _ACCESS_TOKEN_CACHE[vault_key] = (access_token, time.time() + ttl)
    return access_token


def start_google_oauth_loopback(
    cfg: AppConfig,
    *,
    raw_json: str = "",
    client_id: str = "",
    client_secret: str = "",
    timeout_seconds: int = 240,
) -> dict[str, Any]:
    """Start local PKCE loopback server on 127.0.0.1 and return Google consent auth_url."""
    global _ACTIVE_FLOW

    if raw_json.strip() or (client_id.strip() and client_secret.strip()):
        save_google_oauth_client(cfg, raw_json=raw_json, client_id=client_id, client_secret=client_secret)

    stored = get_google_oauth_creds(cfg) or {}
    cid = str(stored.get("client_id", "")).strip()
    csec = str(stored.get("client_secret", "")).strip()
    if not (cid and csec):
        raise ValueError("Google OAuth Client ID & Secret must be saved first (or included in this request).")

    verifier, challenge = _pkce_pair()
    state = secrets.token_urlsafe(24)
    vault_key = resolve_path(cfg.storage.vault_file).resolve()
    done_event = threading.Event()
    cb_lock = threading.Lock()
    flow_state: dict[str, Any] = {"done": False, "error": "", "event": done_event}

    with _FLOW_LOCK:
        old = _ACTIVE_FLOW
        if old and isinstance(old.get("server"), HTTPServer):
            try:
                old["server"].shutdown()
                old["server"].server_close()
            except OSError:
                pass
        _ACTIVE_FLOW = flow_state

    def _process_callback(recv_state: str, code: str, err_param: str) -> tuple[int, str]:
        with cb_lock:
            if flow_state["done"]:
                return 409, "<h3>OAuth Callback Already Processed</h3><p>You may close this tab.</p>"
            if err_param:
                flow_state["error"] = f"Google OAuth declined: {err_param}"
                flow_state["done"] = True
                done_event.set()
                return 400, f"<h3>Google OAuth Error</h3><p>{html.escape(err_param)}</p>"
            if not code or not secrets.compare_digest(recv_state, state):
                flow_state["error"] = "Invalid or missing OAuth state/code in callback."
                return 400, "<h3>Invalid OAuth Callback</h3><p>State mismatch or missing code.</p>"
            try:
                tok = exchange_code_for_tokens(
                    client_id=cid,
                    client_secret=csec,
                    code=code,
                    redirect_uri=redirect_uri,
                    code_verifier=verifier,
                )
                existing = get_google_oauth_creds(cfg) or {}
                refresh_token = tok["refresh_token"] or str(existing.get("refresh_token", "") or "")
                if not refresh_token:
                    raise RuntimeError(
                        "Google did not return a refresh_token. Revoke prior app consent at myaccount.google.com/permissions and retry."
                    )
                save_google_oauth_creds(
                    cfg,
                    {
                        "client_id": cid,
                        "client_secret": csec,
                        "refresh_token": refresh_token,
                        "scopes": list(GOOGLE_OAUTH_SCOPES),
                        "email": tok.get("email") or str(existing.get("email", "") or ""),
                        "connected_at": datetime.now(UTC).isoformat(),
                    },
                )
                ttl = max(120, int(tok.get("expires_in", 3600) or 3600))
                _ACCESS_TOKEN_CACHE[vault_key] = (tok["access_token"], time.time() + ttl)
                flow_state["error"] = ""
                flow_state["done"] = True
                done_event.set()
                who = html.escape(tok.get("email") or "Google account")
                return (
                    200,
                    (
                        f"<h3>Connected {who}</h3>"
                        "<p>Google Drive &amp; Sheets OAuth token saved encrypted in your vault. You may close this tab.</p>"
                    ),
                )
            except Exception as exc:  # noqa: BLE001
                flow_state["error"] = str(exc)
                flow_state["done"] = True
                done_event.set()
                return 500, f"<h3>OAuth Connection Failed</h3><p>{html.escape(str(exc))}</p>"

    flow_state["process_callback"] = _process_callback

    class _CallbackHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path != "/callback":
                self.send_response(404)
                self.end_headers()
                return
            qs = parse_qs(parsed.query)
            status_code, body = _process_callback(
                (qs.get("state") or [""])[0],
                (qs.get("code") or [""])[0],
                (qs.get("error") or [""])[0],
            )
            self._write_html(status_code, body)
            if flow_state["done"]:
                done_event.set()
                threading.Thread(target=self.server.shutdown, daemon=True).start()

        def _write_html(self, status_code: int, inner_html: str) -> None:
            payload = (
                "<!doctype html><html><body style='font-family:system-ui;padding:24px'>"
                f"{inner_html}</body></html>"
            ).encode()
            self.send_response(status_code)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    server = HTTPServer(("127.0.0.1", 0), _CallbackHandler)
    port = server.server_address[1]
    redirect_uri = f"http://127.0.0.1:{port}/callback"
    flow_state["server"] = server
    auth_url = build_google_auth_url(cid, redirect_uri, state, challenge)

    def _serve() -> None:
        try:
            server.serve_forever(poll_interval=0.2)
        finally:
            try:
                server.server_close()
            except OSError:
                pass
            flow_state["done"] = True
            done_event.set()

    def _watchdog() -> None:
        if not done_event.wait(timeout=timeout_seconds):
            if not flow_state["done"]:
                flow_state["error"] = "Timed out waiting for Google OAuth browser callback."
                flow_state["done"] = True
            try:
                server.shutdown()
            except OSError:
                pass

    threading.Thread(target=_serve, daemon=True).start()
    threading.Thread(target=_watchdog, daemon=True).start()

    return {
        "auth_url": auth_url,
        "redirect_uri": redirect_uri,
        "status": get_google_oauth_status(cfg),
    }


def wait_for_oauth_flow(timeout_seconds: int = 240) -> dict[str, Any]:
    """Block CLI caller until the active loopback OAuth flow completes or times out."""
    with _FLOW_LOCK:
        flow = _ACTIVE_FLOW
    if not flow:
        return {"done": True, "error": "No OAuth flow active."}
    evt: threading.Event = flow["event"]
    evt.wait(timeout=timeout_seconds)
    return {"done": bool(flow.get("done")), "error": str(flow.get("error", ""))}
