"""Tests for Google OAuth PKCE loopback, encrypted vault OAuth storage, and Drive v3 / Sheets v4 REST backend."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Self
from urllib.parse import parse_qs, urlparse

import httpx
from fastapi.testclient import TestClient

from src.config import EXAMPLE_CONFIG_PATH, AppConfig, load_config, resolve_google_backend
from src.gdrive_client import GoogleDriveClient
from src.google_oauth import (
    _ACCESS_TOKEN_CACHE,
    _ACTIVE_FLOW,
    disconnect_google_oauth,
    get_google_access_token,
    get_google_oauth_status,
    parse_google_client_config,
    save_google_oauth_client,
    start_google_oauth_loopback,
)
from src.vault import (
    VaultLockedError,
    clear_google_oauth_creds,
    get_google_oauth_creds,
    get_vault_portals,
    lock_vault,
    save_google_oauth_creds,
    setup_or_rotate_vault,
    upsert_vault_portal,
)
from src.web.app import create_app


def _vault_cfg(tmp_path: Path) -> AppConfig:
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    cfg.storage.vault_file = str(tmp_path / "vault.enc")
    cfg.storage.credentials_file = str(tmp_path / "creds.local.yaml")
    cfg.storage.db_path = str(tmp_path / "state.db")
    cfg.storage.staging_dir = str(tmp_path / "staging")
    cfg.storage.log_file = str(tmp_path / "logs" / "events.jsonl")
    cfg.google_drive.drive_cache_dir = str(tmp_path / "drive_cache")
    cfg.app.dry_run = False
    cfg.google_drive.backend = "api"
    return cfg


def test_resolve_google_backend_auto_vs_explicit(monkeypatch) -> None:
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    cfg.google_drive.backend = "auto"

    monkeypatch.setattr("src.config.shutil.which", lambda name: f"/usr/bin/{name}")
    assert resolve_google_backend(cfg) == "cli"

    monkeypatch.setattr("src.config.shutil.which", lambda name: None)
    assert resolve_google_backend(cfg) == "api"

    cfg.google_drive.backend = "api"
    monkeypatch.setattr("src.config.shutil.which", lambda name: f"/usr/bin/{name}")
    assert resolve_google_backend(cfg) == "api"


def test_parse_google_client_config_and_vault_preservation(tmp_path: Path) -> None:
    cid, csec = parse_google_client_config(
        raw_json=json.dumps({"installed": {"client_id": "cid-123.apps", "client_secret": "sec-abc"}})
    )
    assert cid == "cid-123.apps"
    assert csec == "sec-abc"

    cfg = _vault_cfg(tmp_path)
    setup_or_rotate_vault(cfg, "StrongPass#2026", remember_in_keyring=False)
    upsert_vault_portal(cfg, "linkedin", "user@example.com", "pw-123")
    save_google_oauth_creds(
        cfg,
        {"client_id": cid, "client_secret": csec, "refresh_token": "rtok-xyz", "email": "me@gmail.com"},
    )

    # Updating portal must preserve OAuth creds and vice versa
    upsert_vault_portal(cfg, "naukri", "n@example.com", "pw-456")
    oauth = get_google_oauth_creds(cfg)
    assert oauth is not None and oauth["refresh_token"] == "rtok-xyz"
    assert clear_google_oauth_creds(cfg) is True
    assert get_google_oauth_creds(cfg) is None
    assert get_vault_portals(cfg)["naukri"]["email"] == "n@example.com"


def test_loopback_oauth_flow_and_token_refresh(tmp_path: Path, monkeypatch) -> None:
    _ACCESS_TOKEN_CACHE.clear()
    cfg = _vault_cfg(tmp_path)
    setup_or_rotate_vault(cfg, "StrongPass#2026", remember_in_keyring=False)

    def fake_exchange(**kwargs: Any) -> dict[str, Any]:
        return {
            "access_token": "acc-initial",
            "refresh_token": "rtok-1",
            "expires_in": 3600,
            "email": "sandeep@example.com",
        }

    monkeypatch.setattr("src.google_oauth.exchange_code_for_tokens", fake_exchange)

    started = start_google_oauth_loopback(
        cfg,
        raw_json=json.dumps({"installed": {"client_id": "cid-loopback-999", "client_secret": "sec-loopback"}}),
    )
    auth_url = started["auth_url"]
    assert "code_challenge_method=S256" in auth_url
    from src import google_oauth

    state = parse_qs(urlparse(auth_url).query)["state"][0]
    assert started["redirect_uri"].startswith("http://127.0.0.1:")
    flow = google_oauth._ACTIVE_FLOW
    assert flow is not None
    bad_code, _ = flow["process_callback"]("wrong-state", "authcode-1", "")
    assert bad_code == 400
    ok_code, _ = flow["process_callback"](state, "authcode-1", "")
    assert ok_code == 200
    # Duplicate callback must be rejected idempotently without re-exchanging auth code
    dup_code, _ = flow["process_callback"](state, "authcode-1", "")
    assert dup_code == 409
    flow["server"].shutdown()
    assert _ACTIVE_FLOW is not None or google_oauth._ACTIVE_FLOW is not None

    st = get_google_oauth_status(cfg)
    assert st["connected"] is True
    assert st["email"] == "sandeep@example.com"
    assert get_google_access_token(cfg) == "acc-initial"

    # Force refresh hits token endpoint cleanly
    refresh_calls: list[dict[str, Any]] = []

    class _FakeResp:
        status_code = 200
        text = "{}"

        def json(self) -> dict[str, Any]:
            return {"access_token": "acc-refreshed", "expires_in": 3600}

    class _FakeClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def __enter__(self) -> Self:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def post(self, url: str, data: dict[str, Any] | None = None) -> _FakeResp:
            refresh_calls.append({"url": url, "data": data})
            return _FakeResp()

    monkeypatch.setattr("src.google_oauth.httpx.Client", _FakeClient)
    assert get_google_access_token(cfg, force_refresh=True) == "acc-refreshed"
    assert len(refresh_calls) == 1
    assert refresh_calls[0]["data"]["refresh_token"] == "rtok-1"

    # Locking vault must immediately clear cached RAM Google access tokens
    import pytest

    lock_vault(cfg, clear_keyring_slot=True)
    with pytest.raises(VaultLockedError):
        get_google_access_token(cfg)

    # Disconnect clears any active flow error cleanly
    from src.vault import unlock_vault

    unlock_vault(cfg, "StrongPass#2026", remember_in_keyring=False)
    started2 = start_google_oauth_loopback(cfg)
    google_oauth._ACTIVE_FLOW["process_callback"]("bad-state", "c", "")
    assert get_google_oauth_status(cfg)["flow_error"] != ""
    st_after = disconnect_google_oauth(cfg)
    assert st_after["flow_error"] == ""
    assert started2["auth_url"].startswith("https://")


def test_drive_and_sheets_rest_api_backend_parity(tmp_path: Path, monkeypatch) -> None:
    _ACCESS_TOKEN_CACHE.clear()
    cfg = _vault_cfg(tmp_path)
    setup_or_rotate_vault(cfg, "StrongPass#2026", remember_in_keyring=False)
    save_google_oauth_creds(
        cfg,
        {"client_id": "cid-rest", "client_secret": "sec-rest", "refresh_token": "rtok-rest"},
    )
    env_path = tmp_path / ".env"
    env_path.write_text("", encoding="utf-8")
    for k in ("GDRIVE_APPLICATIONS_FOLDER_ID", "GSHEET_TRACKER_ID", "GSHEET_REPORTS_ID"):
        monkeypatch.delenv(k, raising=False)
    token_state = {"tok": "tok-live"}

    def _fake_tok(c: Any, force_refresh: bool = False) -> str:
        if force_refresh:
            token_state["tok"] = "tok-forced"
        return token_state["tok"]

    monkeypatch.setattr("src.gdrive_client.get_google_access_token", _fake_tok)

    staging_root = tmp_path / "staging"
    job_dir = staging_root / "2026-12-15" / "Skeps"
    job_dir.mkdir(parents=True)
    cv_path = job_dir / "CV_Skeps.docx"
    cl_path = job_dir / "CL_Skeps.docx"
    cv_path.write_bytes(b"new-cv-bytes")
    cl_path.write_bytes(b"cl-bytes")

    requests_seen: list[tuple[str, str, dict[str, Any] | None, Any]] = []
    first_401 = {"used": False}
    sheets_state = {"has_daily": False}

    class _FakeHttpxResp:
        def __init__(self, status_code: int, payload: Any = None, content: bytes = b"") -> None:
            self.status_code = status_code
            self._payload = payload
            self.content = content
            self.text = json.dumps(payload) if payload is not None else ""

        def json(self) -> Any:
            return self._payload

    class _FakeHttpxClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def __enter__(self) -> Self:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def request(
            self,
            method: str,
            url: str,
            *,
            params: dict[str, Any] | None = None,
            json: Any | None = None,
            content: bytes | None = None,
            headers: dict[str, str] | None = None,
        ) -> _FakeHttpxResp:
            requests_seen.append((method, url, params, json))
            if not first_401["used"]:
                first_401["used"] = True
                return _FakeHttpxResp(401, {"error": "expired"})
            assert headers and headers["Authorization"] == "Bearer tok-forced"

            if url.endswith("/drive/v3/files") and method == "GET":
                q = (params or {}).get("q", "")
                if "job_applications" in q:
                    return _FakeHttpxResp(200, {"files": [{"id": "apps-root", "name": "job_applications"}]})
                if "Job Application Tracker - 2026" in q:
                    return _FakeHttpxResp(200, {"files": [{"id": "tracker-id", "name": "Job Application Tracker - 2026"}]})
                if "QA Leadership Job Reports - 2026" in q:
                    return _FakeHttpxResp(200, {"files": [{"id": "reports-id", "name": "QA Leadership Job Reports - 2026"}]})
                if "'apps-root' in parents" in q:
                    return _FakeHttpxResp(200, {"files": [{"id": "date-id", "name": "2026-12-15", "mimeType": "application/vnd.google-apps.folder"}]})
                if "'date-id' in parents" in q:
                    return _FakeHttpxResp(200, {"files": [{"id": "comp-id", "name": "Skeps", "mimeType": "application/vnd.google-apps.folder"}]})
                if "'comp-id' in parents" in q:
                    return _FakeHttpxResp(
                        200,
                        {
                            "files": [
                                {
                                    "id": "old-cv-id",
                                    "name": "CV_Skeps.docx",
                                    "size": "3",
                                    "mimeType": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                                    "webViewLink": "https://drive.google.com/file/d/old-cv-id/view",
                                }
                            ]
                        },
                    )
            if url.endswith("/upload/drive/v3/files/old-cv-id") and method == "PATCH":
                return _FakeHttpxResp(200, {"id": "old-cv-id", "webViewLink": "https://drive.google.com/file/d/old-cv-id/view"})
            if url.endswith("/upload/drive/v3/files") and method == "POST":
                assert content and b"multipart/related" not in content and b"CL_Skeps.docx" in content
                return _FakeHttpxResp(200, {"id": "new-cl-id", "webViewLink": "https://drive.google.com/file/d/new-cl-id/view"})
            if url.endswith("/spreadsheets/tracker-id/values/" + httpx.URL("x").raw_path.decode() if False else "") or "tracker-id/values/" in url:
                if method == "GET":
                    return _FakeHttpxResp(200, {"values": [["Job Title", "Company"]]})
                return _FakeHttpxResp(200, {"updates": {"updatedRows": 1}})
            if url.endswith("/spreadsheets/reports-id") and method == "GET":
                sheets = [{"properties": {"sheetId": 1, "title": "Tracker Sync"}}]
                if sheets_state["has_daily"]:
                    sheets.append({"properties": {"sheetId": 2, "title": "Daily"}})
                return _FakeHttpxResp(200, {"sheets": sheets})
            if url.endswith("/spreadsheets/reports-id:batchUpdate") and method == "POST":
                sheets_state["has_daily"] = True
                return _FakeHttpxResp(200, {"replies": [{}]})
            if "reports-id/values" in url:
                if method == "GET":
                    return _FakeHttpxResp(200, {"values": [["Company", "Title"]]})
                return _FakeHttpxResp(200, {"totalUpdatedRows": 1})
            return _FakeHttpxResp(200, {})

    monkeypatch.setattr("src.gdrive_client.httpx.Client", _FakeHttpxClient)
    drive = GoogleDriveClient(cfg, dry_run=False, env_path=env_path)

    up = drive.upload_application_artifacts("Skeps", cv_path, cl_path, date_str="2026-12-15")
    assert up["cv_url"] == "https://drive.google.com/file/d/old-cv-id/view"
    assert up["cover_letter_url"] == "https://drive.google.com/file/d/new-cl-id/view"

    job = {
        "title": "Quality Assurance Architect",
        "company": "Skeps",
        "location": "Gurugram",
        "work_mode": "Hybrid",
        "portal": "hirist",
        "url": "https://www.hirist.tech/j/1661755",
        "status": "applied",
        "fit_score": 8.5,
    }
    tr = drive.sync_tracker_row(job, "job_applications/2026-12-15/Skeps/")
    assert tr["synced"] is True
    rp = drive.sync_reports_workbook(job, "job_applications/2026-12-15/Skeps/")
    assert rp["synced"] is True
    assert any(":batchUpdate" in u for _, u, _, _ in requests_seen)


def test_web_api_google_oauth_endpoints_and_lock_guard(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.yaml"
    base_cfg = _vault_cfg(tmp_path)
    import yaml

    cfg_path.write_text(yaml.safe_dump(base_cfg.model_dump(), sort_keys=False), encoding="utf-8")
    env_path = tmp_path / ".env"
    env_path.write_text("", encoding="utf-8")

    app = create_app(config_path=cfg_path, env_path_override=env_path, dry_run=True)
    client = TestClient(app)

    setup_res = client.post("/api/vault/setup", json={"passphrase": "StrongPassword#1", "remember_in_keyring": False})
    assert setup_res.status_code == 200

    r_start = client.post(
        "/api/google-oauth/start",
        json={"raw_json": json.dumps({"installed": {"client_id": "cid-api-test-1234", "client_secret": "super-secret-xyz"}})},
    )
    assert r_start.status_code == 200
    body = r_start.json()
    assert "super-secret-xyz" not in json.dumps(body)
    assert body["status"]["client_configured"] is True

    r_backend = client.put("/api/google-oauth/backend", json={"backend": "api"})
    assert r_backend.status_code == 200
    assert r_backend.json()["google_oauth_status"]["configured_backend"] == "api"

    # TrustedHostMiddleware blocks DNS rebinding Host headers
    evil = client.get("/api/health", headers={"Host": "evil.example.com"})
    assert evil.status_code == 400

    # Lock vault -> modifying Google OAuth returns HTTP 423
    client.post("/api/vault/lock", json={"clear_keyring_slot": True})
    assert client.post("/api/google-oauth/disconnect").status_code == 423
    assert client.post("/api/google-oauth/start", json={"client_id": "a", "client_secret": "b"}).status_code == 423

    # Unlock vault -> disconnect succeeds
    assert client.post("/api/vault/unlock", json={"passphrase": "StrongPassword#1"}).status_code == 200
    r_disc = client.post("/api/google-oauth/disconnect")
    assert r_disc.status_code == 200
    assert r_disc.json()["google_oauth_status"]["client_configured"] is False
    lock_vault(base_cfg, clear_keyring_slot=True)
    assert callable(save_google_oauth_client)
