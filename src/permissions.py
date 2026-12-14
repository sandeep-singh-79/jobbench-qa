"""Least-privilege permission matrix and runtime action enforcement."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from src.config import REPO_ROOT


class PermissionDeniedError(PermissionError):
    """Raised when an agent/skill attempts an action outside its least-privilege scope."""


@dataclass(frozen=True)
class RolePolicy:
    role: str
    hermes_toolsets: tuple[str, ...]
    allowed_tools_frontmatter: str
    allowed_actions: frozenset[str]
    denied_actions: frozenset[str]
    staging_write_only: bool = False
    read_only_fs: bool = False
    tool_free: bool = False


ROLE_POLICIES: dict[str, RolePolicy] = {
    "portal-scraper": RolePolicy(
        role="portal-scraper",
        hermes_toolsets=("terminal", "web"),
        allowed_tools_frontmatter="Bash(python -m src.cli discover:*) WebFetch",
        allowed_actions=frozenset({"scrape_read", "cli_scrape"}),
        denied_actions=frozenset(
            {
                "gdrive_read",
                "gdrive_write",
                "gsheets_write",
                "docx_write",
                "portal_submit",
                "portal_prefill",
            }
        ),
        read_only_fs=True,
    ),
    "job-discovery-triage": RolePolicy(
        role="job-discovery-triage",
        hermes_toolsets=("terminal", "file"),
        allowed_tools_frontmatter="Read Bash(python -m src.cli discover:*) Bash(gdrive readonly:*) Bash(gsheets readonly:*)",
        allowed_actions=frozenset({"sqlite_read", "sqlite_write_discovery", "gdrive_read", "gsheets_read", "llm_worker"}),
        denied_actions=frozenset(
            {
                "gdrive_write",
                "gsheets_write",
                "docx_write",
                "portal_prefill",
                "portal_submit",
            }
        ),
    ),
    "cv-coverletter-builder": RolePolicy(
        role="cv-coverletter-builder",
        hermes_toolsets=("file", "terminal"),
        allowed_tools_frontmatter="Read Write(staging/**) Bash(python -m src.cli generate:*) Bash(gdrive readonly:*)",
        allowed_actions=frozenset({"master_cv_read", "archetype_read", "docx_write_staging", "llm_worker"}),
        denied_actions=frozenset(
            {
                "scrape_read",
                "gdrive_write",
                "gsheets_write",
                "portal_prefill",
                "portal_submit",
                "write_outside_staging",
            }
        ),
        staging_write_only=True,
    ),
    "recruiter-redteam-review": RolePolicy(
        role="recruiter-redteam-review",
        hermes_toolsets=("file",),
        allowed_tools_frontmatter="Read Grep Glob",
        allowed_actions=frozenset({"staging_read", "jd_read", "master_cv_read", "llm_worker"}),
        denied_actions=frozenset(
            {
                "file_write",
                "docx_write_staging",
                "write_outside_staging",
                "scrape_read",
                "gdrive_write",
                "gsheets_write",
                "portal_prefill",
                "portal_submit",
            }
        ),
        read_only_fs=True,
    ),
    "frontier-advisor": RolePolicy(
        role="frontier-advisor",
        hermes_toolsets=(),
        allowed_tools_frontmatter="",
        allowed_actions=frozenset({"llm_advisor_reason"}),
        denied_actions=frozenset(
            {
                "file_read",
                "file_write",
                "terminal",
                "scrape_read",
                "gdrive_read",
                "gdrive_write",
                "gsheets_read",
                "gsheets_write",
                "portal_prefill",
                "portal_submit",
            }
        ),
        read_only_fs=True,
        tool_free=True,
    ),
    "gdrive-tracker-sync": RolePolicy(
        role="gdrive-tracker-sync",
        hermes_toolsets=("terminal", "file"),
        allowed_tools_frontmatter="Read Bash(python -m src.cli sync:*) Bash(gdrive:*) Bash(gsheets:*)",
        allowed_actions=frozenset({"staging_read", "gdrive_read", "gdrive_write", "gsheets_read", "gsheets_write_targeted"}),
        denied_actions=frozenset(
            {
                "gsheets_rebuild_charts",
                "master_cv_write",
                "scrape_read",
                "portal_prefill",
                "portal_submit",
            }
        ),
    ),
    "portal-autofill": RolePolicy(
        role="portal-autofill",
        hermes_toolsets=("terminal",),
        allowed_tools_frontmatter="Bash(python -m src.cli prefill:*)",
        allowed_actions=frozenset({"staging_read", "portal_prefill"}),
        denied_actions=frozenset(
            {
                "portal_submit",
                "gdrive_write",
                "gsheets_write",
                "docx_write_staging",
                "scrape_read",
            }
        ),
    ),
}


def assert_permitted(
    role: str,
    action: str,
    target_path: Path | None = None,
    staging_root: Path | None = None,
) -> None:
    """Enforce least-privilege runtime guardrails for a given role and action."""
    policy = ROLE_POLICIES.get(role)
    if policy is None:
        raise PermissionDeniedError(f"Unknown agent role '{role}'")
    if action in policy.denied_actions or action not in policy.allowed_actions:
        raise PermissionDeniedError(
            f"Role '{role}' is not permitted to perform '{action}'."
        )
    if target_path is not None and policy.staging_write_only and action == "docx_write_staging":
        root = (staging_root or (REPO_ROOT / "staging")).resolve()
        resolved = target_path.resolve()
        if root not in resolved.parents and resolved != root:
            raise PermissionDeniedError(
                f"Role '{role}' may write only inside staging/ ({root}), got {resolved}"
            )


def get_permission_matrix() -> list[dict[str, object]]:
    """Return serializable permission matrix for CLI and Web UI Config tab."""
    rows: list[dict[str, object]] = []
    for role, p in ROLE_POLICIES.items():
        rows.append(
            {
                "role": role,
                "hermes_toolsets": list(p.hermes_toolsets),
                "allowed_tools_frontmatter": p.allowed_tools_frontmatter,
                "allowed_actions": sorted(p.allowed_actions),
                "denied_actions": sorted(p.denied_actions),
                "read_only": p.read_only_fs,
                "tool_free": p.tool_free,
            }
        )
    return rows
