"""Tests for FastAPI stage endpoints and dashboard telemetry APIs."""

from __future__ import annotations

import stat
import sqlite3
import sys
import time
from pathlib import Path

import yaml
from fastapi.testclient import TestClient

from src.config import EXAMPLE_CONFIG_PATH, MCPServerConfig, load_config
from src.web.app import create_app


def test_web_api_full_stage_flow(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    cfg_copy = tmp_path / "config.yaml"
    raw = EXAMPLE_CONFIG_PATH.read_text(encoding="utf-8").replace(
        'staging_dir: "staging"',
        f'staging_dir: "{tmp_path / "staging"}"',
    )
    cfg_copy.write_text(raw, encoding="utf-8")
    app = create_app(
        config_path=cfg_copy,
        dry_run=True,
        db_path_override=tmp_path / "web_test.db",
    )
    client = TestClient(app)

    assert client.get("/api/health").status_code == 200
    assert client.get("/api/permissions").json()["matrix"]

    disc = client.post(
        "/api/jobs/discover",
        json={
            "company": "WebTest Corp",
            "title": "Principal Test Architect",
            "location": "Remote",
            "jd_text": "Playwright, REST-Assured, CI/CD, OpenTelemetry quality engineering.",
        },
    )
    assert disc.status_code == 200
    jid = disc.json()["job_id"]

    dec = client.post(f"/api/jobs/{jid}/decision", json={"action": "approve"})
    assert dec.status_code == 200
    assert dec.json()["status"] == "approved"

    gen = client.post(f"/api/jobs/{jid}/generate", json={})
    assert gen.status_code == 200
    assert gen.json()["lint"]["passed"] is True

    rev = client.post(f"/api/jobs/{jid}/review", json={"auto_revise": True})
    assert rev.status_code == 200
    assert rev.json()["passed"] is True

    sync_res = client.post(f"/api/jobs/{jid}/sync")
    assert sync_res.status_code == 200
    assert sync_res.json()["tracker"]["synced"] is True

    prefill = client.post(f"/api/jobs/{jid}/prefill")
    assert prefill.status_code == 200
    assert prefill.json()["submitted"] is False
    assert prefill.json()["status"] == "prefilled_awaiting_submit"

    dash = client.get("/api/dashboard").json()
    assert dash["funnel"]["total_surfaced"] == 1
    assert "setup_checklist" in dash

    act = client.get("/api/activity").json()
    assert len(act["step_runs"]) >= 1


def test_in_app_credentials_and_dynamic_portals(tmp_path: Path):
    cfg_copy = tmp_path / "config.yaml"
    cred_path = tmp_path / "credentials.local.yaml"
    vault_path = tmp_path / "credentials.local.enc"
    raw = (
        EXAMPLE_CONFIG_PATH.read_text(encoding="utf-8")
        .replace('credentials_file: "config/credentials.local.yaml"', f'credentials_file: "{cred_path}"')
        .replace('vault_file: "config/credentials.local.enc"', f'vault_file: "{vault_path}"')
    )
    cfg_copy.write_text(raw, encoding="utf-8")

    app = create_app(
        config_path=cfg_copy,
        dry_run=True,
        db_path_override=tmp_path / "portal_test.db",
    )
    client = TestClient(app)

    # 1. Add custom portal
    add_res = client.post(
        "/api/portals",
        json={
            "name": "instahyre",
            "driver": "bs4",
            "fallback_driver": "ego-lite",
            "auth_mode": "browser_session_or_local_env",
            "source_class": "aggregator",
            "search_urls": ["https://www.instahyre.com/search-jobs/"],
            "rate_limit_rpm": 10,
        },
    )
    assert add_res.status_code == 200
    assert "instahyre" in add_res.json()["config"]["portals"]
    assert add_res.json()["config"]["portals"]["instahyre"]["source_class"] == "aggregator"

    # Reject SSRF / non-http URLs when adding portals
    bad_portal = client.post(
        "/api/portals",
        json={
            "name": "badportal",
            "driver": "bs4",
            "search_urls": ["http://127.0.0.1:8420/api/config"],
        },
    )
    assert bad_portal.status_code == 400

    # 2. Save credentials for custom portal locally (chmod 600, zero secret echo)
    cred_res = client.put(
        "/api/credentials",
        json={
            "portal": "instahyre",
            "email": "testuser@example.com",
            "password": "my-local-only-password",
        },
    )
    assert cred_res.status_code == 200
    body_text = cred_res.text
    assert "my-local-only-password" not in body_text
    assert "testuser@example.com" not in body_text
    assert cred_res.json()["portal_credentials"]["instahyre"]["email_status"] == "SET"
    assert cred_res.json()["portal_credentials"]["instahyre"]["password_status"] == "SET"
    assert stat.S_IMODE(cred_path.stat().st_mode) == 0o600

    # Test Sign-In endpoint (dry-run mode) returns ok without leaking secrets
    test_res = client.post("/api/credentials/instahyre/test")
    assert test_res.status_code == 200
    assert "my-local-only-password" not in test_res.text
    assert "testuser@example.com" not in test_res.text
    assert test_res.json()["ok"] is True
    assert test_res.json()["status"] == "dry_run_ok"

    # 3. Clear credentials and test missing_credentials status, then delete custom portal
    del_cred = client.delete("/api/credentials/instahyre")
    assert del_cred.status_code == 200
    assert del_cred.json()["portal_credentials"]["instahyre"]["password_status"] == "NOT SET"

    missing_res = client.post("/api/credentials/instahyre/test")
    assert missing_res.status_code == 200
    assert missing_res.json()["ok"] is False
    assert missing_res.json()["status"] == "missing_credentials"

    del_portal = client.delete("/api/portals/instahyre")
    assert del_portal.status_code == 200
    assert "instahyre" not in del_portal.json()["config"]["portals"]


def test_provider_api_keys_vault_crud(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    cfg_copy = tmp_path / "config.yaml"
    vault_path = tmp_path / "credentials.local.enc"
    env_file = tmp_path / ".env"
    env_file.write_text("GSHEET_TRACKER_ID=keep-me\n", encoding="utf-8")
    raw = (
        EXAMPLE_CONFIG_PATH.read_text(encoding="utf-8")
        .replace('vault_file: "config/credentials.local.enc"', f'vault_file: "{vault_path}"')
    )
    cfg_copy.write_text(raw, encoding="utf-8")

    app = create_app(
        config_path=cfg_copy,
        dry_run=True,
        db_path_override=tmp_path / "prov_test.db",
        env_path_override=env_file,
    )
    client = TestClient(app)

    # Uninitialized vault falls back to .env (matching credentials vault)
    save_res = client.put(
        "/api/providers/keys",
        json={"provider": "anthropic", "api_key": "sk-ant-secret-value-123"},
    )
    assert save_res.status_code == 200
    assert "sk-ant-secret-value-123" not in save_res.text
    assert save_res.json()["stored_in"] == ".env"
    assert save_res.json()["provider_health"]["anthropic"]["key_status"] == "SET"
    assert save_res.json()["provider_health"]["anthropic"]["key_source"] == "dotenv"
    assert save_res.json()["provider_health"]["anthropic"]["ready"] is True
    assert stat.S_IMODE(env_file.stat().st_mode) == 0o600
    env_text = env_file.read_text(encoding="utf-8")
    assert "GSHEET_TRACKER_ID=keep-me" in env_text
    assert "ANTHROPIC_API_KEY=sk-ant-secret-value-123" in env_text

    # Dry-run test succeeds without leaking key
    verify_res = client.post("/api/providers/anthropic/test")
    assert verify_res.status_code == 200
    assert "sk-ant-secret-value-123" not in verify_res.text
    assert verify_res.json()["ok"] is True
    assert verify_res.json()["status"] == "dry_run_ok"

    # Deleting removes only that key and keeps GSHEET_TRACKER_ID
    del_res = client.delete("/api/providers/keys/anthropic")
    assert del_res.status_code == 200
    assert "GSHEET_TRACKER_ID=keep-me" in env_file.read_text(encoding="utf-8")
    assert "ANTHROPIC_API_KEY" not in env_file.read_text(encoding="utf-8")


def test_provider_api_keys_encrypted_vault_lifecycle_and_423_locked(tmp_path: Path, monkeypatch):
    from src import vault

    fake_kr: dict[tuple[str, str], str] = {}
    monkeypatch.setattr(vault, "_keyring_backend_ready", lambda: True)
    monkeypatch.setattr(vault.keyring, "get_password", lambda s, a: fake_kr.get((s, a)))
    monkeypatch.setattr(vault.keyring, "set_password", lambda s, a, v: fake_kr.__setitem__((s, a), v))
    monkeypatch.setattr(vault.keyring, "delete_password", lambda s, a: fake_kr.pop((s, a), None))
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    for env_name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY", "NINE_ROUTER_API_KEY"):
        monkeypatch.delenv(env_name, raising=False)

    cfg_copy = tmp_path / "config.yaml"
    vault_path = tmp_path / "credentials.local.enc"
    cred_path = tmp_path / "credentials.local.yaml"
    env_file = tmp_path / ".env"
    env_file.write_text("GSHEET_TRACKER_ID=keep-me\nANTHROPIC_API_KEY=sk-ant-legacy-000\n", encoding="utf-8")
    raw = (
        EXAMPLE_CONFIG_PATH.read_text(encoding="utf-8")
        .replace('credentials_file: "config/credentials.local.yaml"', f'credentials_file: "{cred_path}"')
        .replace('vault_file: "config/credentials.local.enc"', f'vault_file: "{vault_path}"')
    )
    cfg_copy.write_text(raw, encoding="utf-8")

    app = create_app(
        config_path=cfg_copy,
        dry_run=True,
        db_path_override=tmp_path / "prov_vault_api.db",
        env_path_override=env_file,
    )
    client = TestClient(app)

    # 1. Setup vault auto-migrates plaintext provider key out of .env
    setup_res = client.post(
        "/api/vault/setup",
        json={"passphrase": "StrongVaultPass!2026", "remember_in_keyring": False},
    )
    assert setup_res.status_code == 200
    assert setup_res.json()["vault_status"]["provider_key_count"] == 1
    assert setup_res.json()["vault_status"]["migrated_provider_count"] == 1
    assert setup_res.json()["provider_health"]["anthropic"]["key_source"] == "encrypted_vault"
    assert "ANTHROPIC_API_KEY" not in env_file.read_text(encoding="utf-8")
    assert "GSHEET_TRACKER_ID=keep-me" in env_file.read_text(encoding="utf-8")

    # 2. Save new provider key into unlocked encrypted vault (never touches .env)
    save_res = client.put(
        "/api/providers/keys",
        json={"provider": "openai", "api_key": "sk-openai-vault-999"},
    )
    assert save_res.status_code == 200
    assert "sk-openai-vault-999" not in save_res.text
    assert save_res.json()["stored_in"] == "credentials.local.enc"
    assert save_res.json()["vault_status"]["provider_key_count"] == 2
    assert save_res.json()["provider_health"]["openai"]["key_status"] == "SET"
    assert save_res.json()["provider_health"]["openai"]["key_source"] == "encrypted_vault"
    assert "sk-openai-vault-999" not in env_file.read_text(encoding="utf-8")
    assert "sk-openai-vault-999" not in vault_path.read_text(encoding="utf-8")

    # 3. Lock vault -> status shows LOCKED for vault keys, 423 on write/delete, vault_locked on test
    lock_res = client.post("/api/vault/lock", json={"clear_keyring_slot": True})
    assert lock_res.status_code == 200
    assert lock_res.json()["provider_health"]["openai"]["key_status"] == "LOCKED"
    assert lock_res.json()["provider_health"]["openai"]["key_source"] == "encrypted_vault_locked"
    assert lock_res.json()["provider_health"]["openai"]["ready"] is False
    assert lock_res.json()["provider_health"]["gemini"]["key_status"] == "NOT SET"

    blocked_put = client.put(
        "/api/providers/keys",
        json={"provider": "gemini", "api_key": "gem-should-not-write"},
    )
    assert blocked_put.status_code == 423
    assert "GEMINI_API_KEY" not in env_file.read_text(encoding="utf-8")

    blocked_del = client.delete("/api/providers/keys/openai")
    assert blocked_del.status_code == 423

    locked_test = client.post("/api/providers/openai/test")
    assert locked_test.status_code == 200
    assert locked_test.json()["ok"] is False
    assert locked_test.json()["status"] == "vault_locked"

    # 4. Unlock and delete works cleanly
    unlock_res = client.post(
        "/api/vault/unlock",
        json={"passphrase": "StrongVaultPass!2026", "remember_in_keyring": False},
    )
    assert unlock_res.status_code == 200
    assert unlock_res.json()["provider_health"]["openai"]["key_status"] == "SET"

    del_res = client.delete("/api/providers/keys/openai")
    assert del_res.status_code == 200
    assert del_res.json()["deleted"] is True
    assert del_res.json()["provider_health"]["openai"]["key_status"] == "NOT SET"
    assert del_res.json()["vault_status"]["provider_key_count"] == 1


def test_mcp_server_registry_and_test_endpoint(tmp_path: Path):
    cfg_copy = tmp_path / "config.yaml"
    cfg_copy.write_text(EXAMPLE_CONFIG_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    app = create_app(
        config_path=cfg_copy,
        dry_run=True,
        db_path_override=tmp_path / "mcp_web_test.db",
    )
    client = TestClient(app)

    mcp_stub = tmp_path / "mcp_stub.py"
    mcp_stub.write_text(
        (
            "import json\n"
            "import sys\n"
            "\n"
            "def read_msg():\n"
            "    line = sys.stdin.readline()\n"
            "    if not line:\n"
            "        return None\n"
            "    return json.loads(line)\n"
            "\n"
            "def send_msg(payload):\n"
            "    sys.stdout.write(json.dumps(payload, separators=(',', ':'), ensure_ascii=True) + '\\n')\n"
            "    sys.stdout.flush()\n"
            "\n"
            "while True:\n"
            "    msg = read_msg()\n"
            "    if msg is None:\n"
            "        break\n"
            "    method = msg.get('method')\n"
            "    req_id = msg.get('id')\n"
            "    if method == 'initialize':\n"
            "        send_msg({'jsonrpc':'2.0','id':req_id,'result':{'protocolVersion':'2025-12-11','capabilities':{'tools':{}},'serverInfo':{'name':'stub','version':'0.1.0'}}})\n"
            "    elif method == 'notifications/initialized':\n"
            "        continue\n"
            "    elif method == 'tools/list':\n"
            "        send_msg({'jsonrpc':'2.0','id':req_id,'result':{'tools':[{'name':'plan_search'},{'name':'find_jobs'}]}})\n"
            "    else:\n"
            "        send_msg({'jsonrpc':'2.0','id':req_id,'error':{'code':-32601,'message':'method not found'}})\n"
        ),
        encoding="utf-8",
    )

    add_res = client.post(
        "/api/mcp-servers",
        json={
            "id": "briansjobsearch-test",
            "transport": "stdio",
            "command": sys.executable,
            "args": [str(mcp_stub)],
            "allowed_roles": ["job-discovery-triage"],
            "allowed_phases": ["discover"],
            "allowed_tools": ["plan_search", "find_jobs"],
            "timeout_seconds": 5.0,
            "enabled": True,
        },
    )
    assert add_res.status_code == 200
    assert add_res.json()["mode"] == "created"
    assert "briansjobsearch_test" in add_res.json()["config"]["mcp_servers"]

    dup_res = client.post(
        "/api/mcp-servers",
        json={
            "id": "briansjobsearch-test",
            "transport": "stdio",
            "command": sys.executable,
            "args": [str(mcp_stub)],
            "allowed_roles": ["job-discovery-triage"],
            "allowed_phases": ["discover"],
            "allowed_tools": ["plan_search", "find_jobs"],
            "timeout_seconds": 5.0,
            "enabled": True,
        },
    )
    assert dup_res.status_code == 409

    bad_policy = client.post(
        "/api/mcp-servers",
        json={
            "id": "policy-missing",
            "transport": "stdio",
            "command": sys.executable,
            "args": [str(mcp_stub)],
            "allowed_phases": ["discover"],
            "allowed_tools": ["find_jobs"],
            "enabled": True,
        },
    )
    assert bad_policy.status_code == 400

    test_res = client.post("/api/mcp-servers/briansjobsearch-test/test")
    assert test_res.status_code == 200
    assert test_res.json()["ok"] is True
    assert test_res.json()["status"] == "ok"
    assert test_res.json()["tools"] == ["find_jobs", "plan_search"]

    missing_test = client.post("/api/mcp-servers/unknown-server/test")
    assert missing_test.status_code == 404

    config_res = client.get("/api/config")
    assert config_res.status_code == 200
    assert "briansjobsearch_test" in config_res.json().get("mcp_test_cache", {})

    update_res = client.post(
        "/api/mcp-servers",
        json={
            "id": "briansjobsearch-test",
            "transport": "stdio",
            "command": sys.executable,
            "args": [str(mcp_stub)],
            "allowed_roles": ["job-discovery-triage"],
            "allowed_phases": ["discover"],
            "allowed_tools": ["plan_search", "find_jobs"],
            "timeout_seconds": 8.0,
            "replace_existing": True,
            "enabled": True,
        },
    )
    assert update_res.status_code == 200
    assert update_res.json()["mode"] == "updated"
    config_after_update = client.get("/api/config")
    assert "briansjobsearch_test" not in config_after_update.json().get("mcp_test_cache", {})

    invalid_res = client.post(
        "/api/mcp-servers",
        json={
            "id": "briansjobsearch-test",
            "transport": "stdio",
            "command": sys.executable,
            "args": [str(mcp_stub)],
            "allowed_roles": ["job-discovery-triage"],
            "allowed_phases": ["discover"],
            "allowed_tools": ["plan_search", "find_jobs"],
            "search_provider_order": ["firecrawl", "tavily", "serpapi"],
            "replace_existing": True,
            "enabled": True,
        },
    )
    assert invalid_res.status_code == 400
    invalid_cap = client.post(
        "/api/mcp-servers",
        json={
            "id": "briansjobsearch-test",
            "transport": "stdio",
            "command": sys.executable,
            "args": [str(mcp_stub)],
            "allowed_roles": ["job-discovery-triage"],
            "allowed_phases": ["discover"],
            "allowed_tools": ["plan_search", "find_jobs"],
            "firecrawl_max_limit": 11,
            "replace_existing": True,
            "enabled": True,
        },
    )
    assert invalid_cap.status_code == 422
    bad_cmd = client.post(
        "/api/mcp-servers",
        json={
            "id": "briansjobsearch-test",
            "transport": "stdio",
            "command": "bash",
            "args": [str(mcp_stub)],
            "allowed_roles": ["job-discovery-triage"],
            "allowed_phases": ["discover"],
            "allowed_tools": ["plan_search", "find_jobs"],
            "replace_existing": True,
            "enabled": True,
        },
    )
    assert bad_cmd.status_code == 400

    del_res = client.delete("/api/mcp-servers/briansjobsearch-test")
    assert del_res.status_code == 200
    assert "briansjobsearch_test" not in del_res.json()["config"]["mcp_servers"]


def test_mcp_env_key_crud_and_probe(tmp_path: Path):
    cfg_copy = tmp_path / "config.yaml"
    vault_path = tmp_path / "credentials.local.enc"
    cred_path = tmp_path / "credentials.local.yaml"
    env_file = tmp_path / ".env"
    env_file.write_text("", encoding="utf-8")
    raw = (
        EXAMPLE_CONFIG_PATH.read_text(encoding="utf-8")
        .replace('credentials_file: "config/credentials.local.yaml"', f'credentials_file: "{cred_path}"')
        .replace('vault_file: "config/credentials.local.enc"', f'vault_file: "{vault_path}"')
    )
    cfg_copy.write_text(raw, encoding="utf-8")
    app = create_app(
        config_path=cfg_copy,
        dry_run=True,
        db_path_override=tmp_path / "mcp_env_test.db",
        env_path_override=env_file,
    )
    client = TestClient(app)

    save_res = client.put(
        "/api/mcp-env-keys",
        json={"key": "BRAVE_API_KEY", "value": "brv-abc-123"},
    )
    assert save_res.status_code == 200
    assert save_res.json()["stored_in"] in {".env", "credentials.local.enc"}
    assert "brv-abc-123" not in save_res.text

    test_res = client.post("/api/mcp-env-keys/BRAVE_API_KEY/test")
    assert test_res.status_code == 200
    assert test_res.json()["ok"] is True
    assert test_res.json()["status"] == "set"

    del_res = client.delete("/api/mcp-env-keys/BRAVE_API_KEY")
    assert del_res.status_code == 200
    assert del_res.json()["deleted"] is True

    missing_res = client.post("/api/mcp-env-keys/BRAVE_API_KEY/test")
    assert missing_res.status_code == 200
    assert missing_res.json()["ok"] is False
    assert missing_res.json()["status"] == "missing_key"


def test_discover_uses_mcp_integration_and_respects_modes(tmp_path: Path):
    cfg = load_config(EXAMPLE_CONFIG_PATH)

    ok_stub = tmp_path / "mcp_discover_ok.py"
    ok_stub.write_text(
        (
            "import json\n"
            "import sys\n"
            "while True:\n"
            "    line = sys.stdin.readline()\n"
            "    if not line:\n"
            "        break\n"
            "    msg = json.loads(line)\n"
            "    method = msg.get('method')\n"
            "    req_id = msg.get('id')\n"
            "    if method == 'initialize':\n"
            "        out={'jsonrpc':'2.0','id':req_id,'result':{'protocolVersion':'2025-12-11','capabilities':{'tools':{}},'serverInfo':{'name':'stub','version':'0.1.0'}}}\n"
            "    elif method == 'tools/list':\n"
            "        out={'jsonrpc':'2.0','id':req_id,'result':{'tools':[{'name':'find_jobs'}]}}\n"
            "    elif method == 'tools/call':\n"
            "        out={'jsonrpc':'2.0','id':req_id,'result':{'jobs':[{'title':'Principal SDET','company':'Acme','apply_url':'https://jobs.example/1','location':'Remote','snippet':'automation testing','source':'linkedin'}]}}\n"
            "    else:\n"
            "        continue\n"
            "    sys.stdout.write(json.dumps(out)+'\\n')\n"
            "    sys.stdout.flush()\n"
        ),
        encoding="utf-8",
    )
    cfg.mcp_servers["bjs"] = MCPServerConfig(
        enabled=True,
        command=sys.executable,
        args=[str(ok_stub)],
        allowed_roles=["job-discovery-triage"],
        allowed_phases=["discover"],
        allowed_tools=["find_jobs"],
    )
    cfg.mcp_integration.enabled = True
    cfg.mcp_integration.mode = "best_effort"
    cfg.mcp_integration.server_id = "bjs"
    cfg.mcp_integration.preferred_tool = "find_jobs"
    cfg_copy = tmp_path / "config_ok.yaml"
    cfg_copy.write_text(yaml.safe_dump(cfg.model_dump(), sort_keys=False), encoding="utf-8")

    app_ok = create_app(
        config_path=cfg_copy,
        dry_run=True,
        db_path_override=tmp_path / "mcp_discover_ok.db",
    )
    client_ok = TestClient(app_ok)
    mcp_res = client_ok.post("/api/jobs/discover", json={"portal": "direct_ats"})
    assert mcp_res.status_code == 200
    body = mcp_res.json()
    assert str(body.get("discovery_source", "")).startswith("mcp:")
    assert body.get("mcp_run", {}).get("status") == "ok"

    bad_payload_stub = tmp_path / "mcp_discover_bad_payload.py"
    bad_payload_stub.write_text(
        (
            "import json\n"
            "import sys\n"
            "while True:\n"
            "    line = sys.stdin.readline()\n"
            "    if not line:\n"
            "        break\n"
            "    msg = json.loads(line)\n"
            "    method = msg.get('method')\n"
            "    req_id = msg.get('id')\n"
            "    if method == 'initialize':\n"
            "        out={'jsonrpc':'2.0','id':req_id,'result':{'protocolVersion':'2025-12-11','capabilities':{'tools':{}},'serverInfo':{'name':'stub','version':'0.1.0'}}}\n"
            "    elif method == 'tools/list':\n"
            "        out={'jsonrpc':'2.0','id':req_id,'result':{'tools':[{'name':'find_jobs'}]}}\n"
            "    elif method == 'tools/call':\n"
            "        out={'jsonrpc':'2.0','id':req_id,'result':{'jobs':[{'title':'Principal SDET','apply_url':'https://jobs.example/1'}]}}\n"
            "    else:\n"
            "        continue\n"
            "    sys.stdout.write(json.dumps(out)+'\\n')\n"
            "    sys.stdout.flush()\n"
        ),
        encoding="utf-8",
    )
    cfg.mcp_servers["bjs"] = MCPServerConfig(
        enabled=True,
        command=sys.executable,
        args=[str(bad_payload_stub)],
        allowed_roles=["job-discovery-triage"],
        allowed_phases=["discover"],
        allowed_tools=["find_jobs"],
    )
    cfg.mcp_integration.mode = "best_effort"
    cfg_bad = tmp_path / "config_bad_payload.yaml"
    cfg_bad.write_text(yaml.safe_dump(cfg.model_dump(), sort_keys=False), encoding="utf-8")
    app_bad = create_app(
        config_path=cfg_bad,
        dry_run=True,
        db_path_override=tmp_path / "mcp_discover_bad_payload.db",
    )
    client_bad = TestClient(app_bad)
    bad_res = client_bad.post("/api/jobs/discover", json={"portal": "direct_ats"})
    assert bad_res.status_code == 200
    bad_body = bad_res.json()
    assert bad_body.get("discovery_source") == "native_fallback"
    assert bad_body.get("mcp_run", {}).get("status") == "protocol_error"
    assert "Invalid MCP discovery payload" in str(bad_body.get("mcp_run", {}).get("message", ""))

    fail_stub = tmp_path / "mcp_discover_fail.py"
    fail_stub.write_text(
        (
            "import json\n"
            "import sys\n"
            "while True:\n"
            "    line = sys.stdin.readline()\n"
            "    if not line:\n"
            "        break\n"
            "    msg = json.loads(line)\n"
            "    method = msg.get('method')\n"
            "    req_id = msg.get('id')\n"
            "    if method == 'initialize':\n"
            "        out={'jsonrpc':'2.0','id':req_id,'result':{'protocolVersion':'2025-12-11','capabilities':{'tools':{}},'serverInfo':{'name':'stub','version':'0.1.0'}}}\n"
            "    elif method == 'tools/list':\n"
            "        out={'jsonrpc':'2.0','id':req_id,'result':{'tools':[{'name':'find_jobs'}]}}\n"
            "    elif method == 'tools/call':\n"
            "        out={'jsonrpc':'2.0','id':req_id,'error':{'code':-32602,'message':'boom'}}\n"
            "    else:\n"
            "        continue\n"
            "    sys.stdout.write(json.dumps(out)+'\\n')\n"
            "    sys.stdout.flush()\n"
        ),
        encoding="utf-8",
    )
    cfg.mcp_servers["bjs"] = MCPServerConfig(
        enabled=True,
        command=sys.executable,
        args=[str(fail_stub)],
        allowed_roles=["job-discovery-triage"],
        allowed_phases=["discover"],
        allowed_tools=["find_jobs"],
    )

    cfg.mcp_integration.mode = "best_effort"
    cfg_best = tmp_path / "config_best.yaml"
    cfg_best.write_text(yaml.safe_dump(cfg.model_dump(), sort_keys=False), encoding="utf-8")
    app_best = create_app(
        config_path=cfg_best,
        dry_run=True,
        db_path_override=tmp_path / "mcp_discover_best.db",
    )
    client_best = TestClient(app_best)
    best_res = client_best.post("/api/jobs/discover", json={"portal": "direct_ats"})
    assert best_res.status_code == 200
    best_body = best_res.json()
    assert best_body.get("discovery_source") == "native_fallback"
    assert best_body.get("mcp_run", {}).get("status") in {"protocol_error", "connection_failed", "timeout"}

    cfg.mcp_integration.mode = "fail_closed"
    cfg_fail = tmp_path / "config_fail.yaml"
    cfg_fail.write_text(yaml.safe_dump(cfg.model_dump(), sort_keys=False), encoding="utf-8")
    app_fail = create_app(
        config_path=cfg_fail,
        dry_run=True,
        db_path_override=tmp_path / "mcp_discover_fail.db",
    )
    client_fail = TestClient(app_fail)
    fail_res = client_fail.post("/api/jobs/discover", json={"portal": "direct_ats"})
    assert fail_res.status_code == 400
    assert "MCP discovery failed" in fail_res.text or "fail_closed" in fail_res.text


def test_discover_parses_mcp_content_wrapped_json_and_persists_source(tmp_path: Path):
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    wrapped_stub = tmp_path / "mcp_discover_wrapped.py"
    wrapped_stub.write_text(
        (
            "import json\n"
            "import sys\n"
            "while True:\n"
            "    line = sys.stdin.readline()\n"
            "    if not line:\n"
            "        break\n"
            "    msg = json.loads(line)\n"
            "    method = msg.get('method')\n"
            "    req_id = msg.get('id')\n"
            "    if method == 'initialize':\n"
            "        out={'jsonrpc':'2.0','id':req_id,'result':{'protocolVersion':'2025-12-11','capabilities':{'tools':{}},'serverInfo':{'name':'stub','version':'0.1.0'}}}\n"
            "    elif method == 'tools/list':\n"
            "        out={'jsonrpc':'2.0','id':req_id,'result':{'tools':[{'name':'find_jobs'}]}}\n"
            "    elif method == 'tools/call':\n"
            "        payload={'jobs':[{'title':'QE Lead','company':'Wrapped Co','apply_url':'https://jobs.example/wrapped','location':'Remote','source':'linkedin'}]}\n"
            "        out={'jsonrpc':'2.0','id':req_id,'result':{'content':[{'type':'text','text':json.dumps(payload)}]}}\n"
            "    else:\n"
            "        continue\n"
            "    sys.stdout.write(json.dumps(out)+'\\n')\n"
            "    sys.stdout.flush()\n"
        ),
        encoding="utf-8",
    )
    cfg.mcp_servers["bjs"] = MCPServerConfig(
        enabled=True,
        command=sys.executable,
        args=[str(wrapped_stub)],
        allowed_roles=["job-discovery-triage"],
        allowed_phases=["discover"],
        allowed_tools=["find_jobs"],
    )
    cfg.mcp_integration.enabled = True
    cfg.mcp_integration.mode = "best_effort"
    cfg.mcp_integration.server_id = "bjs"
    cfg.mcp_integration.preferred_tool = "find_jobs"
    cfg_copy = tmp_path / "config_wrapped.yaml"
    cfg_copy.write_text(yaml.safe_dump(cfg.model_dump(), sort_keys=False), encoding="utf-8")

    app = create_app(config_path=cfg_copy, dry_run=True, db_path_override=tmp_path / "mcp_wrapped.db")
    client = TestClient(app)
    res = client.post("/api/jobs/discover", json={"portal": "direct_ats"})
    assert res.status_code == 200
    body = res.json()
    assert body.get("discovery_source", "").startswith("mcp:")
    detail = client.get(f"/api/jobs/{body['job_id']}").json().get("job", {})
    assert str(detail.get("discovery_source", "")).startswith("mcp:")
    assert detail.get("mcp_run", {}).get("tool") == "find_jobs"


def test_discover_with_mcp_disabled_uses_native_source(tmp_path: Path):
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    cfg.mcp_integration.enabled = False
    cfg_copy = tmp_path / "config_native.yaml"
    cfg_copy.write_text(yaml.safe_dump(cfg.model_dump(), sort_keys=False), encoding="utf-8")
    app = create_app(config_path=cfg_copy, dry_run=True, db_path_override=tmp_path / "native_discover.db")
    client = TestClient(app)
    res = client.post("/api/jobs/discover", json={"portal": "direct_ats"})
    assert res.status_code == 200
    body = res.json()
    assert body.get("discovery_source") == "native"
    detail = client.get(f"/api/jobs/{body['job_id']}").json().get("job", {})
    assert detail.get("discovery_source") == "native"
    assert detail.get("mcp_run", {}) == {}


def test_discover_fail_closed_returns_policy_block_error(tmp_path: Path):
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    stub = tmp_path / "mcp_policy_stub.py"
    stub.write_text(
        (
            "import json\n"
            "import sys\n"
            "while True:\n"
            "    line = sys.stdin.readline()\n"
            "    if not line:\n"
            "        break\n"
            "    msg = json.loads(line)\n"
            "    if msg.get('method') == 'initialize':\n"
            "        out={'jsonrpc':'2.0','id':msg.get('id'),'result':{'protocolVersion':'2025-12-11','capabilities':{'tools':{}},'serverInfo':{'name':'stub','version':'0.1.0'}}}\n"
            "        sys.stdout.write(json.dumps(out)+'\\n')\n"
            "        sys.stdout.flush()\n"
            "    elif msg.get('method') == 'tools/list':\n"
            "        out={'jsonrpc':'2.0','id':msg.get('id'),'result':{'tools':[{'name':'find_jobs'}]}}\n"
            "        sys.stdout.write(json.dumps(out)+'\\n')\n"
            "        sys.stdout.flush()\n"
        ),
        encoding="utf-8",
    )
    cfg.mcp_servers["bjs"] = MCPServerConfig(
        enabled=True,
        command=sys.executable,
        args=[str(stub)],
        allowed_roles=["job-discovery-triage"],
        allowed_phases=["discover"],
        allowed_tools=["plan_search"],
    )
    cfg.mcp_integration.enabled = True
    cfg.mcp_integration.mode = "fail_closed"
    cfg.mcp_integration.server_id = "bjs"
    cfg.mcp_integration.preferred_tool = "find_jobs"
    cfg_copy = tmp_path / "config_policy_block.yaml"
    cfg_copy.write_text(yaml.safe_dump(cfg.model_dump(), sort_keys=False), encoding="utf-8")
    app = create_app(config_path=cfg_copy, dry_run=True, db_path_override=tmp_path / "policy_block.db")
    client = TestClient(app)
    res = client.post("/api/jobs/discover", json={"portal": "direct_ats"})
    assert res.status_code == 400
    assert "policy" in res.text.lower()


def test_discover_tier_gate_blocks_tier2_tool_when_disabled(tmp_path: Path):
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    cfg.mcp_integration.enabled = True
    cfg.mcp_integration.mode = "best_effort"
    cfg.mcp_integration.preferred_tool = "expand_boards"
    cfg.mcp_integration.tier2_enabled = False
    cfg.mcp_integration.tier3_enabled = False
    cfg_copy = tmp_path / "config_tier2_off.yaml"
    cfg_copy.write_text(yaml.safe_dump(cfg.model_dump(), sort_keys=False), encoding="utf-8")
    app = create_app(config_path=cfg_copy, dry_run=True, db_path_override=tmp_path / "tier2_gate.db")
    client = TestClient(app)
    res = client.post("/api/jobs/discover", json={"portal": "direct_ats"})
    assert res.status_code == 200
    body = res.json()
    assert body.get("discovery_source") == "native_fallback"
    assert body.get("mcp_run", {}).get("status") == "tier2_disabled"


def test_discover_tier2_tool_runs_when_enabled(tmp_path: Path):
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    tier2_stub = tmp_path / "mcp_discover_tier2.py"
    tier2_stub.write_text(
        (
            "import json\n"
            "import sys\n"
            "while True:\n"
            "    line = sys.stdin.readline()\n"
            "    if not line:\n"
            "        break\n"
            "    msg = json.loads(line)\n"
            "    method = msg.get('method')\n"
            "    req_id = msg.get('id')\n"
            "    if method == 'initialize':\n"
            "        out={'jsonrpc':'2.0','id':req_id,'result':{'protocolVersion':'2025-12-11','capabilities':{'tools':{}},'serverInfo':{'name':'stub','version':'0.1.0'}}}\n"
            "    elif method == 'tools/list':\n"
            "        out={'jsonrpc':'2.0','id':req_id,'result':{'tools':[{'name':'expand_boards'}]}}\n"
            "    elif method == 'tools/call':\n"
            "        out={'jsonrpc':'2.0','id':req_id,'result':{'jobs':[{'title':'QE Tier2','company':'Tier2 Co','apply_url':'https://jobs.example/t2','location':'Remote','source':'linkedin'}]}}\n"
            "    else:\n"
            "        continue\n"
            "    sys.stdout.write(json.dumps(out)+'\\n')\n"
            "    sys.stdout.flush()\n"
        ),
        encoding="utf-8",
    )
    cfg.mcp_servers["bjs"] = MCPServerConfig(
        enabled=True,
        command=sys.executable,
        args=[str(tier2_stub)],
        allowed_roles=["job-discovery-triage"],
        allowed_phases=["discover"],
        allowed_tools=["expand_boards"],
    )
    cfg.mcp_integration.enabled = True
    cfg.mcp_integration.server_id = "bjs"
    cfg.mcp_integration.preferred_tool = "expand_boards"
    cfg.mcp_integration.tier2_enabled = True
    cfg_copy = tmp_path / "config_tier2_on.yaml"
    cfg_copy.write_text(yaml.safe_dump(cfg.model_dump(), sort_keys=False), encoding="utf-8")
    app = create_app(config_path=cfg_copy, dry_run=True, db_path_override=tmp_path / "tier2_on.db")
    client = TestClient(app)
    res = client.post("/api/jobs/discover", json={"portal": "direct_ats"})
    assert res.status_code == 200
    body = res.json()
    assert str(body.get("discovery_source", "")).startswith("mcp:")
    assert body.get("mcp_run", {}).get("status") == "ok"


def test_discover_persists_all_mcp_jobs_in_response_batch(tmp_path: Path):
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    batch_stub = tmp_path / "mcp_discover_batch.py"
    batch_stub.write_text(
        (
            "import json\n"
            "import sys\n"
            "while True:\n"
            "    line = sys.stdin.readline()\n"
            "    if not line:\n"
            "        break\n"
            "    msg = json.loads(line)\n"
            "    method = msg.get('method')\n"
            "    req_id = msg.get('id')\n"
            "    if method == 'initialize':\n"
            "        out={'jsonrpc':'2.0','id':req_id,'result':{'protocolVersion':'2025-12-11','capabilities':{'tools':{}},'serverInfo':{'name':'stub','version':'0.1.0'}}}\n"
            "    elif method == 'tools/list':\n"
            "        out={'jsonrpc':'2.0','id':req_id,'result':{'tools':[{'name':'find_jobs'}]}}\n"
            "    elif method == 'tools/call':\n"
            "        out={'jsonrpc':'2.0','id':req_id,'result':{'jobs':[{'title':'QE 1','company':'Acme','apply_url':'https://jobs.example/1','location':'Remote','source':'linkedin'},{'title':'QE 2','company':'Acme','apply_url':'https://jobs.example/2','location':'Remote','source':'linkedin'}]}}\n"
            "    else:\n"
            "        continue\n"
            "    sys.stdout.write(json.dumps(out)+'\\n')\n"
            "    sys.stdout.flush()\n"
        ),
        encoding="utf-8",
    )
    cfg.mcp_servers["bjs"] = MCPServerConfig(
        enabled=True,
        command=sys.executable,
        args=[str(batch_stub)],
        allowed_roles=["job-discovery-triage"],
        allowed_phases=["discover"],
        allowed_tools=["find_jobs"],
    )
    cfg.mcp_integration.enabled = True
    cfg.mcp_integration.server_id = "bjs"
    cfg.mcp_integration.preferred_tool = "find_jobs"
    cfg_copy = tmp_path / "config_batch.yaml"
    cfg_copy.write_text(yaml.safe_dump(cfg.model_dump(), sort_keys=False), encoding="utf-8")
    app = create_app(config_path=cfg_copy, dry_run=True, db_path_override=tmp_path / "mcp_batch.db")
    client = TestClient(app)
    res = client.post("/api/jobs/discover", json={"portal": "direct_ats"})
    assert res.status_code == 200
    body = res.json()
    assert body.get("mcp_run", {}).get("job_count") == 2
    assert body.get("imported_count") == 2
    assert len(body.get("additional_job_ids", [])) == 1
    jobs = client.get("/api/jobs").json().get("jobs", [])
    assert len(jobs) >= 2


def test_discover_blocks_job_board_when_ats_direct_only_enabled(tmp_path: Path):
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    cfg.app.ats_direct_only_discovery = True
    cfg_copy = tmp_path / "config_ats_only.yaml"
    cfg_copy.write_text(yaml.safe_dump(cfg.model_dump(), sort_keys=False), encoding="utf-8")
    app = create_app(config_path=cfg_copy, dry_run=True, db_path_override=tmp_path / "ats_only.db")
    client = TestClient(app)
    res = client.post(
        "/api/jobs/discover",
        json={"portal": "linkedin", "url": "https://www.linkedin.com/jobs/view/1234567890"},
    )
    assert res.status_code == 400
    assert "blocked by ATS/direct-only discovery mode" in res.text
    telem = client.get("/api/telemetry?event=discovery_filter_block").json()
    assert any(
        evt.get("details", {}).get("reason_code") == "portal_blocked_by_ats_direct_only_mode"
        for evt in telem.get("events", [])
    )


def test_daily_scan_filters_non_direct_portals_when_ats_direct_only_enabled(tmp_path: Path):
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    cfg.app.ats_direct_only_discovery = True
    cfg_copy = tmp_path / "config_ats_daily.yaml"
    cfg_copy.write_text(yaml.safe_dump(cfg.model_dump(), sort_keys=False), encoding="utf-8")
    app = create_app(config_path=cfg_copy, dry_run=True, db_path_override=tmp_path / "ats_daily.db")
    client = TestClient(app)
    res = client.post(
        "/api/pipeline/daily-scan",
        json={"portals": ["linkedin", "direct_ats"], "max_per_portal": 1},
    )
    assert res.status_code == 200
    body = res.json()
    assert body.get("skipped_by_mode", 0) >= 1
    portal_results = body.get("portal_results", [])
    assert any(p.get("portal") == "linkedin" and p.get("status") == "blocked_by_mode" for p in portal_results)
    assert any(p.get("portal") == "direct_ats" for p in portal_results)


def test_discover_batch_filters_job_board_when_ats_direct_only_enabled(tmp_path: Path):
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    cfg.app.ats_direct_only_discovery = True
    cfg_copy = tmp_path / "config_ats_batch.yaml"
    cfg_copy.write_text(yaml.safe_dump(cfg.model_dump(), sort_keys=False), encoding="utf-8")
    app = create_app(config_path=cfg_copy, dry_run=True, db_path_override=tmp_path / "ats_batch.db")
    client = TestClient(app)
    raw = """
| Company | Title | Portal | Link |
|---|---|---|---|
| Foo Corp | QA Lead | linkedin | https://www.linkedin.com/jobs/view/123 |
| Bar Corp | Test Architect | direct_ats | https://careers.example.com/jobs/42 |
"""
    res = client.post("/api/jobs/discover-batch", json={"raw_findings": raw, "log_to_reports": False})
    assert res.status_code == 200
    body = res.json()
    assert body.get("processed") == 1
    assert body.get("skipped_by_mode") == 1
    telem = client.get("/api/telemetry?event=discovery_filter_block").json()
    assert any(evt.get("step") == "discover_batch" for evt in telem.get("events", []))


def test_config_thresholds_roundtrip_ats_direct_only_toggle(tmp_path: Path):
    cfg_copy = tmp_path / "config.yaml"
    cfg_copy.write_text(EXAMPLE_CONFIG_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    app = create_app(config_path=cfg_copy, dry_run=True, db_path_override=tmp_path / "cfg_roundtrip.db")
    client = TestClient(app)
    put_res = client.put("/api/config/thresholds", json={"ats_direct_only_discovery": True})
    assert put_res.status_code == 200
    assert put_res.json()["app"]["ats_direct_only_discovery"] is True
    get_res = client.get("/api/config")
    assert get_res.status_code == 200
    assert get_res.json()["app"]["ats_direct_only_discovery"] is True


def test_delete_job_endpoint_cleans_up_validation_artifacts(tmp_path: Path):
    app = create_app(
        config_path=EXAMPLE_CONFIG_PATH,
        dry_run=True,
        db_path_override=tmp_path / "job_cleanup.db",
    )
    client = TestClient(app)
    discover = client.post(
        "/api/jobs/discover",
        json={
            "portal": "direct_ats",
            "url": "https://boards.greenhouse.io/example/jobs/cleanup-check",
        },
    )
    assert discover.status_code == 200
    job_id = int(discover.json()["job_id"])

    delete_res = client.delete(f"/api/jobs/{job_id}")
    assert delete_res.status_code == 200
    assert delete_res.json() == {"deleted": True, "job_id": job_id}

    not_found = client.get(f"/api/jobs/{job_id}")
    assert not_found.status_code == 404
    jobs = client.get("/api/jobs").json().get("jobs", [])
    assert all(int(j.get("id", 0)) != job_id for j in jobs)

    conn = sqlite3.connect(tmp_path / "job_cleanup.db")
    try:
        for table in ("jobs", "review_loops", "token_telemetry", "batch_run_items", "step_runs"):
            query = (
                "SELECT COUNT(*) FROM jobs WHERE id = ?"
                if table == "jobs"
                else f"SELECT COUNT(*) FROM {table} WHERE job_id = ?"
            )
            count = conn.execute(query, (job_id,)).fetchone()[0]
            assert count == 0
    finally:
        conn.close()


def test_delete_job_endpoint_returns_404_for_missing_job(tmp_path: Path):
    app = create_app(
        config_path=EXAMPLE_CONFIG_PATH,
        dry_run=True,
        db_path_override=tmp_path / "job_cleanup_missing.db",
    )
    client = TestClient(app)
    res = client.delete("/api/jobs/999999")
    assert res.status_code == 404
    assert res.json() == {"detail": "Job not found"}


def test_discover_mcp_filters_job_board_results_when_ats_direct_only_enabled(tmp_path: Path):
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    mcp_stub = tmp_path / "mcp_discover_ats_filter.py"
    mcp_stub.write_text(
        (
            "import json\n"
            "import sys\n"
            "while True:\n"
            "    line = sys.stdin.readline()\n"
            "    if not line:\n"
            "        break\n"
            "    msg = json.loads(line)\n"
            "    method = msg.get('method')\n"
            "    req_id = msg.get('id')\n"
            "    if method == 'initialize':\n"
            "        out={'jsonrpc':'2.0','id':req_id,'result':{'protocolVersion':'2025-12-11','capabilities':{'tools':{}},'serverInfo':{'name':'stub','version':'0.1.0'}}}\n"
            "    elif method == 'tools/list':\n"
            "        out={'jsonrpc':'2.0','id':req_id,'result':{'tools':[{'name':'find_jobs'}]}}\n"
            "    elif method == 'tools/call':\n"
            "        out={'jsonrpc':'2.0','id':req_id,'result':{'jobs':[\n"
            "            {'title':'Blocked Job','company':'Blocked Co','apply_url':'https://www.linkedin.com/jobs/view/1','location':'Remote','source':'linkedin'},\n"
            "            {'title':'Allowed Job','company':'Allowed Co','apply_url':'https://careers.allowed.example/jobs/2','location':'Remote','source':'direct_ats'}\n"
            "        ]}}\n"
            "    else:\n"
            "        continue\n"
            "    sys.stdout.write(json.dumps(out)+'\\n')\n"
            "    sys.stdout.flush()\n"
        ),
        encoding="utf-8",
    )
    cfg.app.ats_direct_only_discovery = True
    cfg.mcp_servers["bjs"] = MCPServerConfig(
        enabled=True,
        command=sys.executable,
        args=[str(mcp_stub)],
        allowed_roles=["job-discovery-triage"],
        allowed_phases=["discover"],
        allowed_tools=["find_jobs"],
    )
    cfg.mcp_integration.enabled = True
    cfg.mcp_integration.mode = "best_effort"
    cfg.mcp_integration.server_id = "bjs"
    cfg.mcp_integration.preferred_tool = "find_jobs"
    cfg_copy = tmp_path / "config_mcp_ats_filter.yaml"
    cfg_copy.write_text(yaml.safe_dump(cfg.model_dump(), sort_keys=False), encoding="utf-8")
    app = create_app(config_path=cfg_copy, dry_run=True, db_path_override=tmp_path / "mcp_ats_filter.db")
    client = TestClient(app)

    res = client.post("/api/jobs/discover", json={"portal": "direct_ats"})
    assert res.status_code == 200
    body = res.json()
    assert str(body.get("discovery_source", "")).startswith("mcp:")
    assert body.get("mcp_run", {}).get("status") == "ok"
    assert body.get("mcp_run", {}).get("job_count") == 1
    assert body.get("mcp_run", {}).get("blocked_by_mode") == 1

    jobs = client.get("/api/jobs").json().get("jobs", [])
    assert len(jobs) == 1
    assert "allowed.example" in str(jobs[0].get("url", ""))
    assert "linkedin.com" not in str(jobs[0].get("url", ""))

    telem = client.get("/api/telemetry?event=discovery_filter_block").json()
    assert any(
        evt.get("step") == "discover"
        and evt.get("details", {}).get("entrypoint") == "discover_mcp_results"
        and evt.get("details", {}).get("reason_code") == "portal_blocked_by_ats_direct_only_mode"
        for evt in telem.get("events", [])
    )


def test_discover_mcp_reliability_baseline(tmp_path: Path):
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    rel_stub = tmp_path / "mcp_discover_reliability.py"
    rel_stub.write_text(
        (
            "import json\n"
            "import sys\n"
            "while True:\n"
            "    line = sys.stdin.readline()\n"
            "    if not line:\n"
            "        break\n"
            "    msg = json.loads(line)\n"
            "    method = msg.get('method')\n"
            "    req_id = msg.get('id')\n"
            "    if method == 'initialize':\n"
            "        out={'jsonrpc':'2.0','id':req_id,'result':{'protocolVersion':'2025-12-11','capabilities':{'tools':{}},'serverInfo':{'name':'stub','version':'0.1.0'}}}\n"
            "    elif method == 'tools/list':\n"
            "        out={'jsonrpc':'2.0','id':req_id,'result':{'tools':[{'name':'find_jobs'}]}}\n"
            "    elif method == 'tools/call':\n"
            "        out={'jsonrpc':'2.0','id':req_id,'result':{'jobs':[{'title':'QE Baseline','company':'Baseline Co','apply_url':'https://jobs.example/base','location':'Remote','source':'linkedin'}]}}\n"
            "    else:\n"
            "        continue\n"
            "    sys.stdout.write(json.dumps(out)+'\\n')\n"
            "    sys.stdout.flush()\n"
        ),
        encoding="utf-8",
    )
    cfg.mcp_servers["bjs"] = MCPServerConfig(
        enabled=True,
        command=sys.executable,
        args=[str(rel_stub)],
        allowed_roles=["job-discovery-triage"],
        allowed_phases=["discover"],
        allowed_tools=["find_jobs"],
    )
    cfg.mcp_integration.enabled = True
    cfg.mcp_integration.server_id = "bjs"
    cfg.mcp_integration.preferred_tool = "find_jobs"
    cfg_copy = tmp_path / "config_rel.yaml"
    cfg_copy.write_text(yaml.safe_dump(cfg.model_dump(), sort_keys=False), encoding="utf-8")
    app = create_app(config_path=cfg_copy, dry_run=True, db_path_override=tmp_path / "reliability.db")
    client = TestClient(app)
    statuses: list[str] = []
    latencies: list[int] = []
    wall_times: list[float] = []
    for _ in range(10):
        t0 = time.perf_counter()
        res = client.post("/api/jobs/discover", json={"portal": "direct_ats"})
        wall_times.append((time.perf_counter() - t0) * 1000)
        assert res.status_code == 200
        body = res.json()
        statuses.append(str(body.get("mcp_run", {}).get("status", "")))
        latencies.append(int(body.get("mcp_run", {}).get("latency_ms", 0)))

    success_ratio = sum(1 for s in statuses if s == "ok") / len(statuses)
    p95_wall = sorted(wall_times)[int(len(wall_times) * 0.95) - 1]
    assert success_ratio >= 0.95
    assert p95_wall < 2500
    assert max(latencies) > 0


def test_9router_key_probe_checks_chat_completions_auth(tmp_path: Path, monkeypatch):
    import httpx

    from src import config as cfg_mod
    from src.config import load_config, test_provider_key

    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    monkeypatch.delenv("NINE_ROUTER_API_KEY", raising=False)
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    cfg.storage.credentials_file = str(tmp_path / "credentials.local.yaml")
    cfg.storage.vault_file = str(tmp_path / "credentials.local.enc")
    cfg.app.dry_run = False
    cfg.providers["9router"].allow_empty_key = False
    env_file = tmp_path / ".env"

    monkeypatch.setattr(
        cfg_mod,
        "probe_9router",
        lambda *a, **kw: (True, ["oc/big-pickle", "oc/deepseek-v4.1-flash-free"]),
    )

    missing = test_provider_key("9router", cfg, env_path=env_file)
    assert missing["ok"] is False
    assert missing["status"] == "missing_key"

    env_file.write_text("NINE_ROUTER_API_KEY=bad-key\n", encoding="utf-8")

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, headers=None, json=None):
            if headers and headers.get("Authorization") == "Bearer valid-key":
                return httpx.Response(200, json={"choices": [{"message": {"content": "OK"}}]})
            return httpx.Response(401, json={"error": {"code": "invalid_api_key"}})

    monkeypatch.setattr(httpx, "Client", FakeClient)
    bad = test_provider_key("9router", cfg, env_path=env_file)
    assert bad["ok"] is False
    assert bad["status"] == "invalid_key"
    assert bad["key_source"] == "dotenv"
    assert "source=dotenv" in bad["message"]

    env_file.write_text("NINE_ROUTER_API_KEY=valid-key\n", encoding="utf-8")
    good = test_provider_key("9router", cfg, env_path=env_file)
    assert good["ok"] is True
    assert good["status"] == "verified"
    assert "oc/deepseek-v4.1-flash-free" in good["message"]


def test_fetch_live_jd_endpoint_updates_job_details(tmp_path: Path):
    cfg_copy = tmp_path / "config.yaml"
    raw = EXAMPLE_CONFIG_PATH.read_text(encoding="utf-8").replace(
        'staging_dir: "staging"',
        f'staging_dir: "{tmp_path / "staging"}"',
    )
    cfg_copy.write_text(raw, encoding="utf-8")
    app = create_app(
        config_path=cfg_copy,
        dry_run=True,
        db_path_override=tmp_path / "fetch_jd.db",
    )
    client = TestClient(app)

    disc = client.post(
        "/api/jobs/discover",
        json={
            "company": "PortalFetchCorp",
            "title": "Test Architect",
            "portal": "linkedin",
            "url": "https://www.linkedin.com/jobs/view/123456",
            "jd_text": "Short initial summary",
        },
    )
    assert disc.status_code == 200
    jid = disc.json()["job_id"]

    fetch_res = client.post(f"/api/jobs/{jid}/fetch-jd")
    assert fetch_res.status_code == 200
    body = fetch_res.json()
    assert body["job_id"] == jid
    assert body["jd_length"] > len("Short initial summary")
    detail = client.get(f"/api/jobs/{jid}").json()
    assert len(detail["job"]["jd_text"]) == body["jd_length"]


def test_ego_lite_login_script_uses_list_task_spaces(tmp_path: Path, monkeypatch):
    from src.config import load_config, save_portal_credentials
    from src.scrapers.ego_lite import EgoLiteScraper

    cfg = load_config(EXAMPLE_CONFIG_PATH)
    cfg.app.dry_run = False
    cfg.storage.credentials_file = str(tmp_path / "creds.yaml")
    cfg.storage.vault_file = str(tmp_path / "creds.enc")
    cfg.storage.log_file = str(tmp_path / "events.jsonl")
    save_portal_credentials("linkedin", "user@example.com", "secret-pw", cfg)

    captured_scripts: list[str] = []

    def fake_run(self, script: str) -> str:
        captured_scripts.append(script)
        return '__AUTH_TEST__{"outcome":"signed_in","finalUrl":"https://www.linkedin.com/feed/","detail":"ok"}__AUTH_END__'

    monkeypatch.setattr(EgoLiteScraper, "is_available", staticmethod(lambda: True))
    monkeypatch.setattr(EgoLiteScraper, "_run_ego_nodejs", fake_run)

    res = EgoLiteScraper(cfg, dry_run=False).test_portal_login("linkedin")
    assert res["ok"] is True
    assert res["status"] == "signed_in"
    assert len(captured_scripts) == 1
    assert "listTaskSpaces()" in captured_scripts[0]
    assert "findTaskSpace" not in captured_scripts[0]
    assert "waitForFunction(" in captured_scripts[0]
    assert "cs.visibility !== 'hidden'" in captured_scripts[0]
    assert "form button" in captured_scripts[0]


def test_run_ego_nodejs_captures_stderr(monkeypatch):
    import subprocess

    from src.config import load_config
    from src.scrapers.ego_lite import EgoLiteScraper

    cfg = load_config(EXAMPLE_CONFIG_PATH)
    monkeypatch.setattr(EgoLiteScraper, "resolve_binary", staticmethod(lambda: "/bin/echo"))
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **kw: subprocess.CompletedProcess(
            args=a[0], returncode=0, stdout="", stderr='__AUTH_TEST__{"ok":true}__AUTH_END__\n'
        ),
    )
    out = EgoLiteScraper(cfg, dry_run=False)._run_ego_nodejs("console.log(1)")
    assert "__AUTH_TEST__" in out


def test_batch_discover_log_reports_and_daily_scan(tmp_path: Path):
    from datetime import UTC, datetime

    from src.pipeline import compute_daily_lookback_hours

    # Verify Monday = 72h vs Tuesday = 48h lookback rule
    monday_dt = datetime(2026, 12, 14, 9, 30, tzinfo=UTC)
    tuesday_dt = datetime(2026, 12, 15, 9, 30, tzinfo=UTC)
    assert compute_daily_lookback_hours("Asia/Kolkata", monday_dt)[0] == 72
    assert compute_daily_lookback_hours("Asia/Kolkata", tuesday_dt)[0] == 48

    cfg_copy = tmp_path / "config.yaml"
    raw = EXAMPLE_CONFIG_PATH.read_text(encoding="utf-8").replace(
        'staging_dir: "staging"',
        f'staging_dir: "{tmp_path / "staging"}"',
    )
    cfg_copy.write_text(raw, encoding="utf-8")
    app = create_app(
        config_path=cfg_copy,
        dry_run=True,
        db_path_override=tmp_path / "batch_scan.db",
    )
    client = TestClient(app)

    md_table = (
        "| Company | Job Title | Location | Portal | URL | Summary |\n"
        "|---|---|---|---|---|---|\n"
        "| BatchAlpha | Principal Test Architect | Remote | LinkedIn | https://linkedin.com/jobs/1 | Playwright & CI/CD |\n"
        "| BatchBeta | QA Manager | Gurugram | Naukri | https://naukri.com/job/2 | Python & AI testing |\n"
    )
    batch_res = client.post(
        "/api/jobs/discover-batch",
        json={"raw_findings": md_table, "log_to_reports": True},
    )
    assert batch_res.status_code == 200
    bjson = batch_res.json()
    assert bjson["processed"] == 2
    assert bjson["new_imported"] == 2
    assert bjson["reports_log"]["logged_count"] == 2

    manual_log = client.post("/api/jobs/log-reports", json={"limit": 5})
    assert manual_log.status_code == 200
    assert manual_log.json()["logged_count"] >= 2

    scan_res = client.post("/api/pipeline/daily-scan", json={"log_to_reports": True})
    assert scan_res.status_code == 200
    sjson = scan_res.json()
    assert sjson["portals_scanned"] >= 1
    assert sjson["processed"] >= 1
    assert sjson["lookback_hours"] in (48, 72)

    # Re-ingesting identical batch skips LLM calls via duplicate/hash fast-path
    rebatch = client.post(
        "/api/jobs/discover-batch",
        json={"raw_findings": md_table, "log_to_reports": False},
    )
    assert rebatch.status_code == 200
    assert rebatch.json()["new_imported"] == 0
    assert all(j.get("llm_skipped") is True for j in rebatch.json()["jobs"])


def test_lookback_filter_and_today_only_reports_batch(tmp_path: Path):
    from src.pipeline import _is_within_lookback

    assert _is_within_lookback("Posted 2 days ago", "", lookback_hours=72) is True
    assert _is_within_lookback("Posted 2 days ago", "", lookback_hours=48) is True
    assert _is_within_lookback("Posted 3 days ago", "", lookback_hours=48) is False
    assert _is_within_lookback("Posted 1 week ago", "", lookback_hours=72) is False
    assert _is_within_lookback("Just posted today", "", lookback_hours=48) is True
