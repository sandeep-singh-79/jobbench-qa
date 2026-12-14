"""Shared pytest isolation so tests never pollute repo data/logs/events.jsonl."""

from __future__ import annotations

from pathlib import Path

import pytest

import src.telemetry_logger as tl


@pytest.fixture(autouse=True)
def _isolate_subtask_logs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    test_log = tmp_path / "test_events.jsonl"
    monkeypatch.setattr(tl, "DEFAULT_LOG_PATH", test_log)
    orig_getter = tl.get_subtask_logger

    def _isolated_getter(log_rel_or_abs: str | None = None) -> tl.SubtaskLogger:
        if not log_rel_or_abs or log_rel_or_abs == "data/logs/events.jsonl":
            return tl.SubtaskLogger(log_path=test_log)
        return orig_getter(log_rel_or_abs)

    monkeypatch.setattr(tl, "get_subtask_logger", _isolated_getter)
    monkeypatch.setattr("src.llm_router.get_subtask_logger", _isolated_getter)
    monkeypatch.setattr("src.docx_engine.get_subtask_logger", _isolated_getter)
    monkeypatch.setattr("src.pipeline.get_subtask_logger", _isolated_getter)
    monkeypatch.setattr("src.web.app.get_subtask_logger", _isolated_getter)
