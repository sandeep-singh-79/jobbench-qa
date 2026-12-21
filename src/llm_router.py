"""Multi-provider LLM router with tier/step overrides, failover, and token telemetry."""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from src.config import AppConfig, BudgetConfig, ProviderConfig, resolve_provider_api_key
from src.state_db import StateDB
from src.telemetry_logger import get_subtask_logger


class BudgetExceededError(RuntimeError):
    """Raised when daily/monthly USD budget cap or per-job token limit is reached."""


def estimate_cost_usd(
    model: str,
    input_tokens: int,
    output_tokens: int,
    budget_cfg: BudgetConfig,
) -> float:
    """Estimate USD spend for a call using configured pricing_per_1m_usd."""
    if model.startswith("mock"):
        return 0.0
    pricing = budget_cfg.pricing_per_1m_usd
    price = pricing.get(model)
    if price is None and "/" in model:
        short = model.split("/", 1)[1]
        price = pricing.get(short)
    in_rate = price.input if price is not None else 1.0
    out_rate = price.output if price is not None else 3.0
    return round(((input_tokens * in_rate) + (output_tokens * out_rate)) / 1_000_000.0, 6)


def parse_llm_json(raw: str, default: dict[str, Any] | None = None) -> dict[str, Any]:
    """Parse JSON from LLM output, stripping optional markdown code fences."""
    cleaned = raw.strip()
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned, flags=re.IGNORECASE)
    if fence_match:
        cleaned = fence_match.group(1).strip()
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        brace_start = cleaned.find("{")
        brace_end = cleaned.rfind("}")
        if brace_start != -1 and brace_end > brace_start:
            try:
                parsed = json.loads(cleaned[brace_start : brace_end + 1])
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                pass
    return dict(default) if default is not None else {}


class AllProvidersFailedError(RuntimeError):
    """Raised when primary and all fallback providers fail."""


@dataclass
class LLMResult:
    content: str
    provider: str
    model: str
    tier: str
    input_tokens: int
    output_tokens: int
    fallback_used: bool
    fallback_from: str = ""
    cost_usd: float = 0.0
    budget_downgraded: bool = False
    latency_ms: int = 0


def parse_model_ref(ref: str) -> tuple[str, str]:
    """Split 'provider/model_id' into (provider, model_id)."""
    if "/" not in ref:
        return ref, ref
    provider, model_id = ref.split("/", 1)
    return provider.strip(), model_id.strip()


def _mock_response(step: str, tier: str, messages: list[dict[str, str]]) -> tuple[str, int, int]:
    """Deterministic --dry-run response generator for offline tests and demos."""
    joined = "\n".join(m.get("content", "") for m in messages).lower()
    in_tok = max(60, len(joined.split()) + 40)

    if step == "discover":
        payload = {
            "summary": "Engineering-led Test Architect / QE Leadership opportunity verified in dry-run mode.",
            "fit_score": 8.4 if "remote" in joined or "gurugram" in joined else 6.8,
            "breakdown": {
                "seniority_leadership": 8.5,
                "automation_cloud_stack": 8.5,
                "domain_governance": 8.2,
                "location_work_mode": 8.5 if "remote" in joined else 7.0,
            },
            "watchouts": [
                "Verify player-coach hands-on automation ratio during hiring manager screen.",
                "Confirm reporting structure and release governance ownership."
            ],
            "verdict": "Apply (High Priority)" if ("remote" in joined or "gurugram" in joined) else "Apply (Secondary / Opportunistic)",
        }
        txt = json.dumps(payload)
        return txt, in_tok, 140

    if step == "generate":
        payload = {
            "tailored_summary": (
                "Principal Quality Engineering & Test Architect with 13+ years designing scalable UI/API "
                "automation, CI/CD quality gates, and governed AI-assisted QE workflows grounded in the Master CV."
            ),
            "role_highlights": [
                "Architected Playwright, Selenium, and REST-Assured validation frameworks across CI/CD pipelines.",
                "Established QA Ready / QA Done risk-based release governance and deterministic RTM evidence gates.",
                "Implemented OpenTelemetry failure diagnostics and parallelized regression execution across microservices."
            ],
            "cover_letter_paragraphs": [
                "I am writing to express interest in this quality engineering leadership role, bringing 13+ years of test architecture and delivery enablement experience across fintech, payments, and high-scale SaaS.",
                "In my current Test Architect role, I designed scalable UI/API automation frameworks, CI/CD quality gates in GitHub Actions, and deterministic RTM checks for AI-assisted testing workflows.",
                "Having previously led backend/service quality engineering at scale (WireMock virtualization, ephemeral environments, and Python automation), I can contribute immediately to your quality roadmap."
            ],
        }
        txt = json.dumps(payload)
        return txt, in_tok, 210

    if step == "review":
        if "force_low_score_loop1" in joined and "loop 2" not in joined:
            score = 6.2
            findings = [
                "Summary needs sharper alignment to target CI/CD quality gates and observability stack.",
                "Cover letter should explicitly reference role-specific architectural challenges."
            ]
        else:
            score = 8.3
            findings = [
                "Strong alignment with Test Architect / QE leadership seniority and Master CV metrics.",
                "Zero banned phrases and zero leftover artifacts detected."
            ]
        payload = {
            "score": score,
            "dimensions": {
                "seniority_alignment": score,
                "keyword_coverage": score + 0.2,
                "factual_grounding": 9.0,
                "tone_cleanliness": 9.0,
                "cover_letter_specificity": score - 0.3,
            },
            "findings": findings,
        }
        txt = json.dumps(payload)
        return txt, in_tok, 130

    if step == "escalate" or tier == "advisor":
        payload = {
            "recommendation": "Anchor on the highest-tier Architect/Leadership requisition first and hold lower-band IC requisitions for 5-7 days.",
            "revision_directives": [
                "Lead the Professional Summary with CI/CD quality gates, Playwright/REST-Assured architecture, and OpenTelemetry diagnostics.",
                "Keep all metrics strictly anchored to Master CV facts without introducing unverified numbers."
            ],
            "confidence": 0.88,
        }
        txt = json.dumps(payload)
        return txt, in_tok, 110

    return json.dumps({"ok": True, "step": step}), in_tok, 45


class LLMRouter:
    """Routes LLM calls across named provider profiles with automatic failover and telemetry."""

    def __init__(
        self,
        cfg: AppConfig,
        db: StateDB | None = None,
        dry_run: bool | None = None,
        env_path: Path | None = None,
        http_caller: Callable[[str, ProviderConfig, str, list[dict[str, str]], int, float, str], tuple[str, int, int]] | None = None,
    ) -> None:
        self.cfg = cfg
        self.db = db
        self.dry_run = cfg.app.dry_run if dry_run is None else dry_run
        self.env_path = env_path
        self.http_caller = http_caller
        self.logger = get_subtask_logger(cfg.storage.log_file)

    def resolve_chain(self, step: str, tier_override: str | None = None) -> tuple[str, list[str], int, float]:
        """Return (tier, ordered_model_refs, max_tokens, temperature)."""
        step_cfg = self.cfg.steps.get(step)
        tier = tier_override or (step_cfg.tier if step_cfg else "worker")
        tier_cfg = self.cfg.tiers.get(tier) or self.cfg.tiers.get("worker")
        if tier_cfg is None:
            return tier, ["mock/mock-worker"], 2048, 0.2

        primary = (step_cfg.primary if step_cfg and step_cfg.primary else None) or tier_cfg.primary
        chain = [primary]
        extra = (step_cfg.fallback_chain if step_cfg and step_cfg.fallback_chain else None) or tier_cfg.fallback_chain
        for item in extra:
            if item and item not in chain:
                chain.append(item)
        max_tokens = (step_cfg.max_tokens if step_cfg and step_cfg.max_tokens else None) or tier_cfg.max_tokens
        return tier, chain, max_tokens, tier_cfg.temperature

    def _record_success(
        self,
        step: str,
        tier: str,
        provider: str,
        model: str,
        text: str,
        in_tok: int,
        out_tok: int,
        latency: int,
        fallback_used: bool = False,
        fallback_from: str = "",
        budget_downgraded: bool = False,
        job_id: int | None = None,
    ) -> LLMResult:
        cost = estimate_cost_usd(model, in_tok, out_tok, self.cfg.budget)
        if self.db is not None:
            self.db.log_telemetry(
                step=step,
                tier=tier,
                provider=provider,
                model=model,
                input_tokens=in_tok,
                output_tokens=out_tok,
                status="ok",
                fallback_used=fallback_used,
                fallback_from=fallback_from,
                cost_usd=cost,
                budget_downgraded=budget_downgraded,
                latency_ms=latency,
                job_id=job_id,
            )
        self.logger.log(
            "llm_call",
            step=step,
            status="ok",
            job_id=job_id,
            details={
                "tier": tier,
                "provider": provider,
                "model": model,
                "input_tokens": in_tok,
                "output_tokens": out_tok,
                "cost_usd": cost,
                "fallback_used": fallback_used,
                "budget_downgraded": budget_downgraded,
                "latency_ms": latency,
            },
        )
        return LLMResult(
            content=text,
            provider=provider,
            model=model,
            tier=tier,
            input_tokens=in_tok,
            output_tokens=out_tok,
            fallback_used=fallback_used,
            fallback_from=fallback_from,
            cost_usd=cost,
            budget_downgraded=budget_downgraded,
            latency_ms=latency,
        )

    def _apply_budget_policy(
        self,
        step: str,
        tier: str,
        chain: list[str],
        job_id: int | None,
    ) -> tuple[list[str], bool]:
        """Enforce hard caps and soft-downgrade policy before dispatching LLM calls."""
        if self.db is None or not self.cfg.budget.enabled:
            return chain, False

        status = self.db.get_budget_status(self.cfg.budget)
        if status["hard_cap_reached"]:
            msg = (
                f"Budget hard cap reached (today=${status['today_usd']:.2f}/${status['daily_usd_cap']:.2f}, "
                f"month=${status['month_usd']:.2f}/${status['monthly_usd_cap']:.2f})."
            )
            self.logger.log("budget_event", step=step, status="blocked", job_id=job_id, details={"reason": msg})
            raise BudgetExceededError(msg)
        if job_id is not None and self.cfg.budget.max_tokens_per_job > 0:
            usage = self.db.get_job_token_usage(job_id)
            if usage["tokens"] >= self.cfg.budget.max_tokens_per_job:
                msg = f"Per-job token cap reached for job #{job_id} ({usage['tokens']}/{self.cfg.budget.max_tokens_per_job})."
                self.logger.log("budget_event", step=step, status="blocked", job_id=job_id, details={"reason": msg})
                raise BudgetExceededError(msg)
        if status["soft_downgrade_active"]:
            downgrade_chain = [self.cfg.budget.downgrade_model, *self.cfg.budget.downgrade_fallback_chain]
            deduped = [m for i, m in enumerate(downgrade_chain) if m and m not in downgrade_chain[:i]]
            self.logger.log(
                "budget_event",
                step=step,
                status="soft_downgrade",
                job_id=job_id,
                details={"today_usd": status["today_usd"], "downgrade_model": self.cfg.budget.downgrade_model},
            )
            return deduped or chain, True
        return chain, False

    def complete(
        self,
        step: str,
        messages: list[dict[str, str]],
        tier_override: str | None = None,
        job_id: int | None = None,
    ) -> LLMResult:
        tier, chain, max_tokens, temperature = self.resolve_chain(step=step, tier_override=tier_override)
        chain, budget_downgraded = self._apply_budget_policy(step=step, tier=tier, chain=chain, job_id=job_id)

        if self.dry_run:
            t0 = time.perf_counter()
            text, in_tok, out_tok = _mock_response(step, tier, messages)
            latency = int((time.perf_counter() - t0) * 1000)
            return self._record_success(
                step=step,
                tier=tier,
                provider="mock",
                model=f"mock-{tier}",
                text=text,
                in_tok=in_tok,
                out_tok=out_tok,
                latency=latency,
                budget_downgraded=budget_downgraded,
                job_id=job_id,
            )

        errors: list[str] = []
        primary_ref = chain[0] if chain else ""
        for idx, ref in enumerate(chain):
            prov_name, model_id = parse_model_ref(ref)
            prov = self.cfg.providers.get(prov_name)
            if prov is None:
                errors.append(f"{ref}: unknown provider")
                continue

            if prov.transport == "mock":
                t0 = time.perf_counter()
                text, in_tok, out_tok = _mock_response(step, tier, messages)
                latency = int((time.perf_counter() - t0) * 1000)
                return self._record_success(
                    step=step,
                    tier=tier,
                    provider=prov_name,
                    model=model_id,
                    text=text,
                    in_tok=in_tok,
                    out_tok=out_tok,
                    latency=latency,
                    fallback_used=idx > 0,
                    fallback_from=primary_ref if idx > 0 else "",
                    budget_downgraded=budget_downgraded,
                    job_id=job_id,
                )

            api_key, key_source = resolve_provider_api_key(prov_name, self.cfg, env_path=self.env_path)
            if not api_key and not prov.allow_empty_key:
                is_locked = key_source == "encrypted_vault_locked"
                reason = "encrypted vault is locked" if is_locked else f"missing key {prov.key_env}"
                errors.append(f"{ref}: {reason}")
                if self.db is not None:
                    self.db.log_telemetry(
                        step=step,
                        tier=tier,
                        provider=prov_name,
                        model=model_id,
                        input_tokens=0,
                        output_tokens=0,
                        status="skipped_vault_locked" if is_locked else "skipped_missing_key",
                        fallback_used=idx > 0,
                        fallback_from=primary_ref if idx > 0 else "",
                        error_reason=reason,
                        job_id=job_id,
                    )
                continue

            t0 = time.perf_counter()
            try:
                if self.http_caller is not None:
                    text, in_tok, out_tok = self.http_caller(
                        prov_name, prov, model_id, messages, max_tokens, temperature, api_key
                    )
                else:
                    text, in_tok, out_tok = self._invoke_provider(
                        prov=prov,
                        model_id=model_id,
                        messages=messages,
                        max_tokens=max_tokens,
                        temperature=temperature,
                        api_key=api_key,
                    )
                latency = int((time.perf_counter() - t0) * 1000)
                return self._record_success(
                    step=step,
                    tier=tier,
                    provider=prov_name,
                    model=model_id,
                    text=text,
                    in_tok=in_tok,
                    out_tok=out_tok,
                    latency=latency,
                    fallback_used=idx > 0,
                    fallback_from=primary_ref if idx > 0 else "",
                    budget_downgraded=budget_downgraded,
                    job_id=job_id,
                )
            except (httpx.HTTPError, TimeoutError, ValueError, KeyError, RuntimeError) as exc:
                latency = int((time.perf_counter() - t0) * 1000)
                reason = f"{type(exc).__name__}: {exc}"
                errors.append(f"{ref}: {reason}")
                if self.db is not None:
                    self.db.log_telemetry(
                        step=step,
                        tier=tier,
                        provider=prov_name,
                        model=model_id,
                        input_tokens=0,
                        output_tokens=0,
                        status="error",
                        fallback_used=idx > 0,
                        fallback_from=primary_ref if idx > 0 else "",
                        latency_ms=latency,
                        error_reason=reason[:240],
                        job_id=job_id,
                    )
                self.logger.log(
                    "llm_call",
                    step=step,
                    status="error",
                    job_id=job_id,
                    details={
                        "tier": tier,
                        "provider": prov_name,
                        "model": model_id,
                        "fallback_used": idx > 0,
                        "latency_ms": latency,
                        "error_reason": reason[:200],
                    },
                )
                continue

        raise AllProvidersFailedError("All configured providers failed: " + " | ".join(errors))

    def _invoke_provider(
        self,
        prov: ProviderConfig,
        model_id: str,
        messages: list[dict[str, str]],
        max_tokens: int,
        temperature: float,
        api_key: str,
    ) -> tuple[str, int, int]:
        if prov.transport == "anthropic":
            return self._call_anthropic(prov, model_id, messages, max_tokens, temperature, api_key)
        return self._call_openai_compat(prov, model_id, messages, max_tokens, temperature, api_key)

    def _call_openai_compat(
        self,
        prov: ProviderConfig,
        model_id: str,
        messages: list[dict[str, str]],
        max_tokens: int,
        temperature: float,
        api_key: str,
    ) -> tuple[str, int, int]:
        url = prov.base_url.rstrip("/") + "/chat/completions"
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        elif prov.allow_empty_key:
            headers["Authorization"] = "Bearer local-gateway"

        body: dict[str, Any] = {
            "model": model_id,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "stream": False,
        }
        with httpx.Client(timeout=prov.timeout_seconds) as client:
            resp = client.post(url, headers=headers, json=body)
            if resp.status_code in (401, 403, 429) or resp.status_code >= 500:
                raise httpx.HTTPStatusError(
                    f"HTTP {resp.status_code} from {prov.label}",
                    request=resp.request,
                    response=resp,
                )
            resp.raise_for_status()
            try:
                data = resp.json()
            except json.JSONDecodeError:
                # Some gateways append `data: [DONE]` even on non-streaming JSON responses.
                data, _ = json.JSONDecoder().raw_decode(resp.text.lstrip())
        text = (data["choices"][0]["message"].get("content") or "").strip()
        if not text:
            raise ValueError(f"Empty response content from {prov.label} ({model_id})")
        usage = data.get("usage", {})
        return text, int(usage.get("prompt_tokens", 0)), int(usage.get("completion_tokens", 0))

    def _call_anthropic(
        self,
        prov: ProviderConfig,
        model_id: str,
        messages: list[dict[str, str]],
        max_tokens: int,
        temperature: float,
        api_key: str,
    ) -> tuple[str, int, int]:
        url = prov.base_url.rstrip("/") + "/messages"
        system_parts = [m["content"] for m in messages if m.get("role") == "system"]
        user_msgs = [m for m in messages if m.get("role") != "system"]
        headers = {
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }
        body: dict[str, Any] = {
            "model": model_id,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": user_msgs,
        }
        if system_parts:
            body["system"] = "\n".join(system_parts)

        with httpx.Client(timeout=prov.timeout_seconds) as client:
            resp = client.post(url, headers=headers, json=body)
            if resp.status_code in (401, 403, 429) or resp.status_code >= 500:
                raise httpx.HTTPStatusError(
                    f"HTTP {resp.status_code} from Anthropic",
                    request=resp.request,
                    response=resp,
                )
            resp.raise_for_status()
            data = resp.json()
        blocks = data.get("content", [])
        text = "\n".join(b.get("text", "") for b in blocks if isinstance(b, dict))
        usage = data.get("usage", {})
        return text, int(usage.get("input_tokens", 0)), int(usage.get("output_tokens", 0))
