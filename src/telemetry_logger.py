"""High-value structured JSONL sub-task logger with rotation and secret scrubbing."""

from __future__ import annotations

import csv
import io
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.config import REPO_ROOT, resolve_path

DEFAULT_LOG_PATH = REPO_ROOT / "data" / "logs" / "events.jsonl"
SENSITIVE_KEY_TOKENS = ("password", "secret", "api_key", "auth", "credential", "bearer")

HIGH_VALUE_EVENTS = frozenset(
    {
        "llm_call",
        "budget_event",
        "scrape_sanitize",
        "docx_lint",
        "redteam_gate",
        "drive_sync",
        "portal_prefill",
        "credential_test",
        "mcp_server_test",
        "mcp_call",
        "mcp_policy_block",
        "discovery_filter_block",
    }
)


def _is_sensitive_key(key: str) -> bool:
    ks = key.lower().strip()
    if any(tok in ks for tok in SENSITIVE_KEY_TOKENS):
        return True
    # Catch 'token', 'access_token', 'refresh_token', etc., without redacting 'input_tokens'/'today_tokens'
    return ks == "token" or ks.endswith("_token") or ks.startswith("token_")


def _scrub_payload(obj: Any) -> Any:
    """Recursively redact any accidentally passed sensitive keys before logging."""
    if isinstance(obj, dict):
        cleaned: dict[str, Any] = {}
        for k, v in obj.items():
            if _is_sensitive_key(str(k)):
                cleaned[k] = "[REDACTED]"
            else:
                cleaned[k] = _scrub_payload(v)
        return cleaned
    if isinstance(obj, list):
        return [_scrub_payload(x) for x in obj]
    return obj


def serialize_records(records: list[dict[str, Any]], fmt: str) -> str:
    """Shared JSONL and formula-safe CSV serializer for CLI and FastAPI export."""
    if fmt == "jsonl":
        return "\n".join(json.dumps(r, ensure_ascii=False) for r in records) + ("\n" if records else "")
    buf = io.StringIO()
    if records:
        flat_records: list[dict[str, Any]] = []
        for r in records:
            flat = dict(r)
            if isinstance(flat.get("details"), dict):
                flat["details"] = json.dumps(flat["details"], ensure_ascii=False)
            for k, v in flat.items():
                if isinstance(v, str) and v.startswith(("=", "+", "-", "@", "\t", "\r")):
                    flat[k] = "'" + v
            flat_records.append(flat)
        writer = csv.DictWriter(buf, fieldnames=list(flat_records[0].keys()))
        writer.writeheader()
        writer.writerows(flat_records)
    return buf.getvalue()


class SubtaskLogger:
    """Appends structured JSONL records for high-value pipeline sub-tasks."""

    def __init__(
        self,
        log_path: Path | None = None,
        max_bytes: int = 5 * 1024 * 1024,
        backup_count: int = 3,
    ) -> None:
        self.log_path = log_path or DEFAULT_LOG_PATH
        self.max_bytes = max_bytes
        self.backup_count = backup_count

    def _rotate_if_needed(self) -> None:
        if not self.log_path.exists():
            return
        if self.log_path.stat().st_size < self.max_bytes:
            return
        for idx in range(self.backup_count, 0, -1):
            src = Path(f"{self.log_path}.{idx}") if idx > 1 else self.log_path
            if idx == self.backup_count and Path(f"{self.log_path}.{idx}").exists():
                Path(f"{self.log_path}.{idx}").unlink()
            if idx > 1:
                prev = Path(f"{self.log_path}.{idx - 1}")
                if prev.exists():
                    prev.replace(src)
        self.log_path.replace(Path(f"{self.log_path}.1"))

    def log(
        self,
        event: str,
        *,
        step: str,
        status: str = "ok",
        job_id: int | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        if event not in HIGH_VALUE_EVENTS:
            raise ValueError(f"Unsupported sub-task event '{event}'.")
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self._rotate_if_needed()

        record = {
            "ts": datetime.now(UTC).isoformat(),
            "event": event,
            "step": step,
            "status": status,
            "job_id": job_id,
            "details": _scrub_payload(details or {}),
        }
        with open(self.log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        try:
            os.chmod(self.log_path, 0o600)
        except OSError:
            pass

    def read_events(
        self,
        *,
        job_id: int | None = None,
        step: str | None = None,
        event: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        if not self.log_path.exists():
            return []
        matched: list[dict[str, Any]] = []
        lines = self.log_path.read_text(encoding="utf-8", errors="ignore").splitlines()
        for raw in reversed(lines):
            if not raw.strip():
                continue
            try:
                rec = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if job_id is not None and rec.get("job_id") != job_id:
                continue
            if step and rec.get("step") != step:
                continue
            if event and rec.get("event") != event:
                continue
            ts_date = str(rec.get("ts", ""))[:10]
            if date_from and ts_date < date_from:
                continue
            if date_to and ts_date > date_to:
                continue
            matched.append(rec)
            if len(matched) >= limit:
                break
        return matched


def get_subtask_logger(log_rel_or_abs: str | None = None) -> SubtaskLogger:
    path = resolve_path(log_rel_or_abs) if log_rel_or_abs else DEFAULT_LOG_PATH
    return SubtaskLogger(log_path=path)
