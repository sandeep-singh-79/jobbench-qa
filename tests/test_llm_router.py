"""Tests for multi-provider fallback failover (429/5xx/401/missing key) and token telemetry."""

from __future__ import annotations

from pathlib import Path

import httpx

from src.config import EXAMPLE_CONFIG_PATH, ProviderConfig, load_config
from src.llm_router import AllProvidersFailedError, LLMRouter
from src.state_db import StateDB


def test_fallback_on_429_5xx_401_and_missing_key(tmp_path: Path):
    env_file = tmp_path / ".env"
    # anthropic key missing -> skipped; 9router -> 429; gemini -> 503; openai -> 401; openrouter -> OK
    env_file.write_text(
        "GEMINI_API_KEY=g-test\n"
        "OPENAI_API_KEY=o-test\n"
        "OPENROUTER_API_KEY=or-test\n",
        encoding="utf-8",
    )
    cfg = load_config(EXAMPLE_CONFIG_PATH, env_path=env_file)
    db = StateDB(tmp_path / "state.db")

    calls: list[str] = []

    def fake_caller(
        prov_name: str,
        prov: ProviderConfig,
        model_id: str,
        messages: list[dict[str, str]],
        max_tokens: int,
        temperature: float,
        api_key: str,
    ) -> tuple[str, int, int]:
        calls.append(prov_name)
        req = httpx.Request("POST", "https://example.com")
        if prov_name == "9router":
            raise httpx.HTTPStatusError("429", request=req, response=httpx.Response(429, request=req))
        if prov_name == "gemini":
            raise httpx.HTTPStatusError("503", request=req, response=httpx.Response(503, request=req))
        if prov_name == "openai":
            raise httpx.HTTPStatusError("401", request=req, response=httpx.Response(401, request=req))
        return '{"ok": true}', 120, 45

    router = LLMRouter(cfg, db=db, dry_run=False, env_path=env_file, http_caller=fake_caller)
    assert router.resolve_chain("discover")[1][0] == "9router/ag/gemini-3.8-flash"
    assert router.resolve_chain("generate")[1][0] == "9router/ag/claude-sonnet-4-6"
    assert router.resolve_chain("escalate")[1][0] == "9router/ag/claude-opus-4-6-thinking"

    res = router.complete("generate", [{"role": "user", "content": "test"}])

    assert res.provider == "openrouter"
    assert res.fallback_used is True
    assert res.fallback_from == "9router/ag/claude-sonnet-4-6"
    assert calls == ["9router", "gemini", "openai", "openrouter"]

    telemetry = db.get_telemetry_summary()
    assert telemetry["cumulative"]["input_tokens"] == 120
    assert telemetry["cumulative"]["output_tokens"] == 45
    assert telemetry["cumulative"]["fallback_triggers"] >= 1


def test_all_providers_fail_raises(tmp_path: Path):
    env_file = tmp_path / ".env"
    env_file.write_text("", encoding="utf-8")
    cfg = load_config(EXAMPLE_CONFIG_PATH, env_path=env_file)
    db = StateDB(tmp_path / "state.db")

    def always_fail(*args, **kwargs):
        raise TimeoutError("gateway down")

    router = LLMRouter(cfg, db=db, dry_run=False, env_path=env_file, http_caller=always_fail)
    try:
        router.complete("discover", [{"role": "user", "content": "test"}])
        assert False, "Expected AllProvidersFailedError"
    except AllProvidersFailedError as exc:
        assert "All configured providers failed" in str(exc)


def test_router_decrypts_vault_provider_keys_lazily_and_respects_lock(tmp_path: Path, monkeypatch):
    from src import vault
    from src.vault import lock_vault, setup_or_rotate_vault, upsert_vault_provider_key

    fake_kr: dict[tuple[str, str], str] = {}
    monkeypatch.setattr(vault, "_keyring_backend_ready", lambda: True)
    monkeypatch.setattr(vault.keyring, "get_password", lambda s, a: fake_kr.get((s, a)))
    monkeypatch.setattr(vault.keyring, "set_password", lambda s, a, v: fake_kr.__setitem__((s, a), v))
    monkeypatch.setattr(vault.keyring, "delete_password", lambda s, a: fake_kr.pop((s, a), None))
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    for env_name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY", "NINE_ROUTER_API_KEY"):
        monkeypatch.delenv(env_name, raising=False)

    env_file = tmp_path / ".env"
    env_file.write_text("", encoding="utf-8")
    cfg = load_config(EXAMPLE_CONFIG_PATH, env_path=env_file)
    cfg.storage.credentials_file = str(tmp_path / "credentials.local.yaml")
    cfg.storage.vault_file = str(tmp_path / "credentials.local.enc")
    cfg.tiers["worker"].primary = "openrouter/anthropic/claude-sonnet-4-6"
    cfg.tiers["worker"].fallback_chain = []
    cfg.steps["generate"].primary = "openrouter/anthropic/claude-sonnet-4-6"
    cfg.steps["generate"].fallback_chain = []

    setup_or_rotate_vault(cfg, "RouterVault!2026", remember_in_keyring=False, env_path=env_file)
    upsert_vault_provider_key(cfg, "openrouter", "sk-or-vault-secret-777")

    seen_keys: list[str] = []

    def fake_caller(prov_name, prov, model_id, messages, max_tokens, temperature, api_key):
        seen_keys.append(api_key)
        return '{"ok": true}', 20, 10

    db = StateDB(tmp_path / "router_vault.db")
    router = LLMRouter(cfg, db=db, dry_run=False, env_path=env_file, http_caller=fake_caller)

    res = router.complete("generate", [{"role": "user", "content": "hello"}])
    assert res.provider == "openrouter"
    assert seen_keys == ["sk-or-vault-secret-777"]
    assert "sk-or-vault-secret-777" not in str(res)
    assert "sk-or-vault-secret-777" not in str(db.get_telemetry_summary())

    # Locking the vault immediately prevents the SAME router instance from decrypting the key
    lock_vault(cfg, clear_keyring_slot=True)
    try:
        router.complete("generate", [{"role": "user", "content": "hello again"}])
        assert False, "Expected AllProvidersFailedError when vault is locked"
    except AllProvidersFailedError as exc:
        assert "sk-or-vault-secret-777" not in str(exc)
        assert "locked" in str(exc).lower()
