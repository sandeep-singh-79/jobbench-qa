"""Tests for config loading, secret redaction, and local portal credentials isolation."""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest
import yaml

from src.config import (
    EXAMPLE_CONFIG_PATH,
    MCPPolicyError,
    MCPServerConfig,
    MCPStdioClient,
    call_mcp_tool,
    check_portal_credentials_status,
    check_provider_health,
    clamp_mcp_search_limit,
    delete_mcp_server_config,
    delete_provider_api_key,
    effective_mcp_search_provider_order,
    enforce_mcp_invocation_policy,
    get_portal_credentials,
    load_config,
    load_env_dict,
    normalize_mcp_search_results,
    redact_config_for_ui,
    resolve_provider_api_key,
    save_provider_api_key,
    should_mcp_search_failover,
    upsert_mcp_server_config,
)
from src.config import test_mcp_server as run_mcp_server_probe
from src.config import test_provider_key as run_provider_key_probe
from src.vault import VaultLockedError, lock_vault, setup_or_rotate_vault


def test_load_example_config():
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    assert cfg.review_gate.review_threshold == 7.0
    assert cfg.review_gate.max_review_loops == 2
    assert "9router" in cfg.providers
    assert "anthropic" in cfg.providers
    assert "gemini" in cfg.providers
    assert "openai" in cfg.providers
    assert "openrouter" in cfg.providers
    assert cfg.portals["direct_ats"].allow_submit is False


def test_local_credentials_never_leaked_in_ui_redaction(tmp_path: Path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "LINKEDIN_EMAIL=user@example.com\n"
        "LINKEDIN_PASSWORD=super-secret-pass\n"
        "OPENAI_API_KEY=sk-secret-key-123\n",
        encoding="utf-8",
    )
    cfg = load_config(EXAMPLE_CONFIG_PATH, env_path=env_file)
    cfg.storage.credentials_file = str(tmp_path / "creds.yaml")
    cfg.storage.vault_file = str(tmp_path / "creds.enc")

    email, pw = get_portal_credentials("linkedin", cfg, env_path=env_file)
    assert email == "user@example.com"
    assert pw == "super-secret-pass"

    status = check_portal_credentials_status(cfg, env_path=env_file)
    assert status["linkedin"]["email_status"] == "SET"
    assert status["linkedin"]["password_status"] == "SET"
    assert status["naukri"]["password_status"] == "NOT SET"

    redacted = redact_config_for_ui(cfg, env_path=env_file)
    serialized = yaml.safe_dump(redacted)
    assert "super-secret-pass" not in serialized
    assert "sk-secret-key-123" not in serialized


def test_provider_key_resolution_precedence_lock_and_test_probe(tmp_path: Path, monkeypatch):
    from src import vault

    fake_kr: dict[tuple[str, str], str] = {}
    monkeypatch.setattr(vault, "_keyring_backend_ready", lambda: True)
    monkeypatch.setattr(vault.keyring, "get_password", lambda s, a: fake_kr.get((s, a)))
    monkeypatch.setattr(vault.keyring, "set_password", lambda s, a, v: fake_kr.__setitem__((s, a), v))
    monkeypatch.setattr(vault.keyring, "delete_password", lambda s, a: fake_kr.pop((s, a), None))
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    for env_name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY", "NINE_ROUTER_API_KEY"):
        monkeypatch.delenv(env_name, raising=False)

    env_file = tmp_path / ".env"
    env_file.write_text("GSHEET_TRACKER_ID=keep-me\n", encoding="utf-8")
    cfg = load_config(EXAMPLE_CONFIG_PATH, env_path=env_file)
    cfg.storage.credentials_file = str(tmp_path / "credentials.local.yaml")
    cfg.storage.vault_file = str(tmp_path / "credentials.local.enc")

    # 1. Uninitialized vault: saving falls back to .env (matching credentials vault)
    key_env, stored_path = save_provider_api_key("openai", "sk-openai-uninit", cfg, env_path=env_file)
    assert key_env == "OPENAI_API_KEY"
    assert stored_path == env_file
    assert resolve_provider_api_key("openai", cfg, env_path=env_file) == ("sk-openai-uninit", "dotenv")

    # 2. Initialize vault: auto-migrates & scrubs .env
    setup_or_rotate_vault(cfg, "Passphrase!2026", remember_in_keyring=False, env_path=env_file)
    assert "OPENAI_API_KEY" not in env_file.read_text(encoding="utf-8")
    assert resolve_provider_api_key("openai", cfg, env_path=env_file) == ("sk-openai-uninit", "encrypted_vault")

    # 3. Save another key directly to unlocked vault; .env stays clean
    _, stored_vault = save_provider_api_key("anthropic", "sk-ant-vault-123", cfg, env_path=env_file)
    assert stored_vault == Path(cfg.storage.vault_file)
    assert "ANTHROPIC_API_KEY" not in env_file.read_text(encoding="utf-8")
    assert resolve_provider_api_key("anthropic", cfg, env_path=env_file) == ("sk-ant-vault-123", "encrypted_vault")

    # 4. Shell env overrides encrypted vault
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-shell-override")
    assert resolve_provider_api_key("anthropic", cfg, env_path=env_file) == ("sk-ant-shell-override", "shell_env")
    monkeypatch.delenv("ANTHROPIC_API_KEY")

    # 5. Locking vault exposes LOCKED status ONLY for vault-indexed keys, blocks save/delete, and flags test_provider_key
    lock_vault(cfg)
    assert resolve_provider_api_key("anthropic", cfg, env_path=env_file) == ("", "encrypted_vault_locked")
    assert resolve_provider_api_key("gemini", cfg, env_path=env_file) == ("", "none")

    health_locked = check_provider_health(cfg, env_path=env_file)
    assert health_locked["anthropic"]["key_status"] == "LOCKED"
    assert health_locked["anthropic"]["key_source"] == "encrypted_vault_locked"
    assert health_locked["anthropic"]["ready"] is False
    assert health_locked["gemini"]["key_status"] == "NOT SET"
    assert health_locked["gemini"]["key_source"] == "none"

    cfg.app.dry_run = True
    probe_locked = run_provider_key_probe("anthropic", cfg, env_path=env_file)
    assert probe_locked["ok"] is False
    assert probe_locked["status"] == "vault_locked"

    with pytest.raises(VaultLockedError):
        save_provider_api_key("gemini", "sk-gem-blocked", cfg, env_path=env_file)
    assert "GEMINI_API_KEY" not in env_file.read_text(encoding="utf-8")

    with pytest.raises(VaultLockedError):
        delete_provider_api_key("anthropic", cfg, env_path=env_file)


def test_mcp_server_config_and_stdio_probe(tmp_path: Path):
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    cfg.storage.vault_file = str(tmp_path / "credentials.local.enc")
    cfg.storage.credentials_file = str(tmp_path / "credentials.local.yaml")
    cfg_path = tmp_path / "config.yaml"
    cfg_path.write_text(yaml.safe_dump(cfg.model_dump(), sort_keys=False), encoding="utf-8")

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
            "        send_msg({'jsonrpc':'2.0','id':req_id,'result':{'tools':[{'name':'find_jobs'},{'name':'verify_jobs'}]}})\n"
            "    else:\n"
            "        send_msg({'jsonrpc':'2.0','id':req_id,'error':{'code':-32601,'message':'method not found'}})\n"
        ),
        encoding="utf-8",
    )

    slug, updated = upsert_mcp_server_config(
        "briansjobsearch-test",
        MCPServerConfig(
            enabled=True,
            transport="stdio",
            command=sys.executable,
            args=[str(mcp_stub)],
            allowed_roles=["job-discovery-triage"],
            allowed_phases=["discover"],
            allowed_tools=["find_jobs", "verify_jobs"],
            timeout_seconds=5.0,
        ),
        cfg,
        config_path=cfg_path,
    )
    assert slug == "briansjobsearch_test"
    assert slug in updated.mcp_servers

    probe = run_mcp_server_probe("briansjobsearch-test", updated)
    assert probe["ok"] is True
    assert probe["status"] == "ok"
    assert probe["tool_count"] == 2
    assert probe["tools"] == ["find_jobs", "verify_jobs"]
    assert probe["search_provider_order"] == ["tavily", "firecrawl", "serpapi"]
    assert probe["search_policy"]["firecrawl_max_limit"] == 10
    assert probe["search_policy"]["provider_monthly_search_caps"]["tavily"] == 1500
    assert probe["search_policy"]["failover_on_empty_results"] is False

    redacted = redact_config_for_ui(updated)
    assert "mcp_servers" in redacted
    assert slug in redacted["mcp_servers"]

    deleted = delete_mcp_server_config("briansjobsearch-test", updated, config_path=cfg_path)
    assert deleted is True
    assert slug not in updated.mcp_servers


def test_mcp_search_policy_failover_limit_and_mapping(tmp_path: Path):
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    mcp_cfg = MCPServerConfig(enabled=False)
    cfg.mcp_servers["bjs"] = mcp_cfg

    assert should_mcp_search_failover(
        "tavily",
        status_code=429,
        network_error=False,
        result_count=0,
        server_cfg=mcp_cfg,
    )
    assert should_mcp_search_failover(
        "tavily",
        status_code=432,
        network_error=False,
        result_count=0,
        server_cfg=mcp_cfg,
    )
    assert should_mcp_search_failover(
        "firecrawl",
        status_code=402,
        network_error=False,
        result_count=0,
        server_cfg=mcp_cfg,
    )
    assert should_mcp_search_failover(
        "serpapi",
        status_code=502,
        network_error=False,
        result_count=0,
        server_cfg=mcp_cfg,
    )
    assert should_mcp_search_failover(
        "firecrawl",
        status_code=None,
        network_error=True,
        result_count=0,
        server_cfg=mcp_cfg,
    )
    assert should_mcp_search_failover(
        "tavily",
        status_code=200,
        network_error=False,
        result_count=5,
        server_cfg=mcp_cfg,
        provider_usage_this_month=1500,
    )
    assert (
        should_mcp_search_failover(
            "tavily",
            status_code=200,
            network_error=False,
            result_count=5,
            server_cfg=mcp_cfg,
            provider_usage_this_month=1499,
        )
        is False
    )
    assert (
        should_mcp_search_failover(
            "tavily",
            status_code=200,
            network_error=False,
            result_count=0,
            server_cfg=mcp_cfg,
        )
        is False
    )
    mcp_cfg.failover_on_empty_results = True
    assert should_mcp_search_failover(
        "tavily",
        status_code=200,
        network_error=False,
        result_count=0,
        server_cfg=mcp_cfg,
    )

    assert clamp_mcp_search_limit("firecrawl", 25, mcp_cfg) == 10
    assert clamp_mcp_search_limit("tavily", 25, mcp_cfg) == 25

    mapped = normalize_mcp_search_results(
        "serpapi",
        {"organic_results": [{"title": "QA Role", "link": "https://x/jobs/1", "snippet": "Remote"}]},
    )
    assert mapped == [{"title": "QA Role", "url": "https://x/jobs/1", "content": "Remote"}]

    env_file = tmp_path / ".env"
    env_file.write_text("", encoding="utf-8")
    assert effective_mcp_search_provider_order(mcp_cfg, cfg, env_path=env_file) == [
        "tavily",
        "firecrawl",
        "serpapi",
    ]


def test_mcp_server_probe_handles_searxng_http_errors(tmp_path: Path, monkeypatch):
    import httpx

    from src import config as cfg_mod

    cfg = load_config(EXAMPLE_CONFIG_PATH)
    mcp_stub = tmp_path / "mcp_stub.py"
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
        args=[str(mcp_stub)],
        env_refs=["SEARXNG_URL"],
        allowed_roles=["job-discovery-triage"],
        allowed_phases=["discover"],
        allowed_tools=["find_jobs"],
        require_searxng_json=True,
    )
    env_file = tmp_path / ".env"
    env_file.write_text("SEARXNG_URL=http://127.0.0.1:9999/search\n", encoding="utf-8")

    def _boom(*_args, **_kwargs):
        raise httpx.ConnectError("boom")

    monkeypatch.setattr(cfg_mod, "_probe_searxng_json", _boom)
    probe = run_mcp_server_probe("bjs", cfg, env_path=env_file)
    assert probe["ok"] is False
    assert probe["status"] == "connection_failed"


def test_mcp_invocation_policy_enforced():
    cfg = MCPServerConfig(
        enabled=True,
        command="npx",
        allowed_roles=["job-discovery-triage"],
        allowed_phases=["discover"],
        allowed_tools=["find_jobs"],
    )
    enforce_mcp_invocation_policy(
        cfg,
        role="job-discovery-triage",
        phase="discover",
        tool_name="find_jobs",
    )
    with pytest.raises(MCPPolicyError) as role_exc:
        enforce_mcp_invocation_policy(
            cfg,
            role="portal-scraper",
            phase="discover",
            tool_name="find_jobs",
        )
    assert role_exc.value.reason_code == "role_not_allowed"

    with pytest.raises(MCPPolicyError) as phase_exc:
        enforce_mcp_invocation_policy(
            cfg,
            role="job-discovery-triage",
            phase="generate",
            tool_name="find_jobs",
        )
    assert phase_exc.value.reason_code == "phase_not_allowed"

    with pytest.raises(MCPPolicyError) as tool_exc:
        enforce_mcp_invocation_policy(
            cfg,
            role="job-discovery-triage",
            phase="discover",
            tool_name="verify_jobs",
        )
    assert tool_exc.value.reason_code == "tool_not_allowed"

    disabled = MCPServerConfig(
        enabled=False,
        command="npx",
        allowed_roles=["job-discovery-triage"],
        allowed_phases=["discover"],
        allowed_tools=["find_jobs"],
    )
    with pytest.raises(MCPPolicyError) as disabled_exc:
        enforce_mcp_invocation_policy(
            disabled,
            role="job-discovery-triage",
            phase="discover",
            tool_name="find_jobs",
            correlation_id="corr-123",
        )
    assert disabled_exc.value.reason_code == "server_disabled"
    assert disabled_exc.value.correlation_id == "corr-123"

    events: list[dict[str, str]] = []
    with pytest.raises(MCPPolicyError):
        enforce_mcp_invocation_policy(
            cfg,
            role="portal-scraper",
            phase="discover",
            tool_name="find_jobs",
            correlation_id="corr-abc",
            on_block=lambda p: events.append(p),
        )
    assert events and events[0]["reason_code"] == "role_not_allowed"
    assert events[0]["correlation_id"] == "corr-abc"


def test_mcp_policy_rejects_wildcard_and_unknown_phase():
    with pytest.raises(ValueError):
        MCPServerConfig(
            enabled=False,
            command="npx",
            allowed_roles=["*"],
            allowed_phases=["discover"],
            allowed_tools=["find_jobs"],
        )
    with pytest.raises(ValueError):
        MCPServerConfig(
            enabled=False,
            command="npx",
            allowed_roles=["job-discovery-triage"],
            allowed_phases=["discovery"],
            allowed_tools=["find_jobs"],
        )


def test_upsert_rejects_disallowed_command(tmp_path: Path):
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    with pytest.raises(ValueError):
        upsert_mcp_server_config(
            "bad-cmd",
            MCPServerConfig(
                enabled=False,
                command="bash",
            ),
            cfg,
            config_path=tmp_path / "cfg.yaml",
        )
    with pytest.raises(ValueError):
        upsert_mcp_server_config(
            "bad-python-inline",
            MCPServerConfig(
                enabled=False,
                command="python3",
                args=["-c", "print(1)"],
            ),
            cfg,
            config_path=tmp_path / "cfg-inline.yaml",
        )
    with pytest.raises(ValueError):
        upsert_mcp_server_config(
            "bad-node-eval",
            MCPServerConfig(
                enabled=False,
                command="node",
                args=["--eval=console.log(1)"],
            ),
            cfg,
            config_path=tmp_path / "cfg-node.yaml",
        )
    with pytest.raises(ValueError):
        upsert_mcp_server_config(
            "bad-cwd",
            MCPServerConfig(
                enabled=False,
                command="npx",
                cwd=str(tmp_path / "missing-dir"),
            ),
            cfg,
            config_path=tmp_path / "cfg2.yaml",
        )
    with pytest.raises(ValueError):
        upsert_mcp_server_config(
            "bad-provider-cap",
            MCPServerConfig(
                enabled=False,
                command="npx",
                provider_monthly_search_caps={"tavily": -1},
            ),
            cfg,
            config_path=tmp_path / "cfg3.yaml",
        )


def test_load_env_dict_tolerates_unreadable_home_env(tmp_path: Path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text("TEST_LOCAL_ENV_KEY=ok\n", encoding="utf-8")

    def _no_home() -> Path:
        raise PermissionError("home denied")

    monkeypatch.setattr(Path, "home", _no_home)
    merged = load_env_dict(env_path=env_file)
    assert merged.get("TEST_LOCAL_ENV_KEY") == "ok"


def test_resolve_provider_api_key_tolerates_unreadable_hermes_env(tmp_path: Path, monkeypatch):
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    cfg.providers["openai"].allow_empty_key = False
    env_file = tmp_path / ".env"
    env_file.write_text("", encoding="utf-8")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    def _no_home() -> Path:
        raise PermissionError("home denied")

    monkeypatch.setattr(Path, "home", _no_home)
    key, source = resolve_provider_api_key("openai", cfg, env_path=env_file)
    assert key == ""
    assert source == "none"


def test_mcp_server_stderr_secret_redaction(tmp_path: Path):
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    secret = "ultra-secret-token-123"
    env_file = tmp_path / ".env"
    env_file.write_text(f"TAVILY_API_KEY={secret}\n", encoding="utf-8")
    mcp_stub = tmp_path / "mcp_stderr_stub.py"
    mcp_stub.write_text(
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
            "        sys.stderr.write('auth failed for token ultra-secret-token-123\\n')\n"
            "        sys.stderr.flush()\n"
            "        out={'jsonrpc':'2.0','id':msg.get('id'),'error':{'code':-32601,'message':'method not found'}}\n"
            "        sys.stdout.write(json.dumps(out)+'\\n')\n"
            "        sys.stdout.flush()\n"
        ),
        encoding="utf-8",
    )
    cfg.mcp_servers["stderr_redact"] = MCPServerConfig(
        enabled=True,
        command=sys.executable,
        args=[str(mcp_stub)],
        env_refs=["TAVILY_API_KEY"],
        allowed_roles=["job-discovery-triage"],
        allowed_phases=["discover"],
        allowed_tools=["find_jobs"],
    )
    probe = run_mcp_server_probe("stderr_redact", cfg, env_path=env_file)
    assert probe["ok"] is False
    assert "[REDACTED_MCP_ENV]" in probe["message"]
    assert secret not in probe["message"]


def test_mcp_stdio_client_timeout(tmp_path: Path):
    sleepy = tmp_path / "sleepy_mcp.py"
    sleepy.write_text(
        (
            "import time\n"
            "import sys\n"
            "sys.stdin.readline()\n"
            "time.sleep(2)\n"
        ),
        encoding="utf-8",
    )
    client = MCPStdioClient(
        cmd=[sys.executable, str(sleepy)],
        cwd=None,
        env={},
        deadline=time.monotonic() + 0.2,
        max_output_bytes=4096,
    )
    client.start()
    with pytest.raises(TimeoutError):
        client.request(1, "initialize", {})
    client.close()


def test_mcp_stdio_client_max_output_bytes(tmp_path: Path):
    noisy = tmp_path / "noisy_mcp.py"
    noisy.write_text(
        (
            "import json\n"
            "import sys\n"
            "line = sys.stdin.readline()\n"
            "msg = json.loads(line)\n"
            "out = {'jsonrpc': '2.0', 'id': msg.get('id'), 'result': {'blob': 'x' * 20000}}\n"
            "sys.stdout.write(json.dumps(out) + '\\n')\n"
            "sys.stdout.flush()\n"
        ),
        encoding="utf-8",
    )
    client = MCPStdioClient(
        cmd=[sys.executable, str(noisy)],
        cwd=None,
        env={},
        deadline=time.monotonic() + 2.0,
        max_output_bytes=1024,
    )
    client.start()
    with pytest.raises(ValueError, match="max_output_bytes"):
        client.request(1, "initialize", {})
    client.close()


def test_call_mcp_tool_success_and_policy_block(tmp_path: Path):
    cfg = load_config(EXAMPLE_CONFIG_PATH)
    mcp_stub = tmp_path / "mcp_tool_stub.py"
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
            "        out={'jsonrpc':'2.0','id':req_id,'result':{'jobs':[{'title':'QA Lead','company':'Acme','url':'https://jobs.example/1','content':'Testing role'}]}}\n"
            "    else:\n"
            "        continue\n"
            "    sys.stdout.write(json.dumps(out)+'\\n')\n"
            "    sys.stdout.flush()\n"
        ),
        encoding="utf-8",
    )
    cfg.mcp_servers["tool_call"] = MCPServerConfig(
        enabled=True,
        command=sys.executable,
        args=[str(mcp_stub)],
        allowed_roles=["job-discovery-triage"],
        allowed_phases=["discover"],
        allowed_tools=["find_jobs"],
    )
    ok = call_mcp_tool(
        server_name="tool_call",
        cfg=cfg,
        tool_name="find_jobs",
        arguments={"roles": ["QA Lead"]},
    )
    assert ok["ok"] is True
    assert ok["status"] == "ok"
    assert isinstance(ok["result"], dict)
    assert isinstance(ok["result"].get("jobs"), list)

    with pytest.raises(MCPPolicyError):
        call_mcp_tool(
            server_name="tool_call",
            cfg=cfg,
            tool_name="find_jobs",
            arguments={"roles": ["QA Lead"]},
            role="portal-scraper",
        )
