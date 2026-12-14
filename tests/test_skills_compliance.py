"""Tests verifying cross-CLI AGENTS.md, CLAUDE.md, symlinks, and Agent Skills compliance."""

from __future__ import annotations

import yaml

from src.config import REPO_ROOT

EXPECTED_SKILLS = {
    "portal-scraper",
    "job-discovery-triage",
    "cv-coverletter-builder",
    "recruiter-redteam-review",
    "gdrive-tracker-sync",
    "portal-autofill",
    "frontier-advisor",
}


def test_cross_cli_files_and_symlinks():
    assert (REPO_ROOT / "AGENTS.md").exists()
    claude_md = REPO_ROOT / "CLAUDE.md"
    assert claude_md.exists()
    assert claude_md.read_text(encoding="utf-8").strip() == "@AGENTS.md"

    assert (REPO_ROOT / ".claude" / "skills").is_symlink()
    assert (REPO_ROOT / ".github" / "skills").is_symlink()


def test_skill_frontmatter_and_limits():
    skills_dir = REPO_ROOT / ".agents" / "skills"
    found = {p.name for p in skills_dir.iterdir() if p.is_dir()}
    assert EXPECTED_SKILLS.issubset(found)

    for name in EXPECTED_SKILLS:
        skill_md = skills_dir / name / "SKILL.md"
        assert skill_md.exists(), f"Missing {skill_md}"
        raw = skill_md.read_text(encoding="utf-8")
        lines = raw.splitlines()
        assert len(lines) < 500, f"{name} exceeds 500 lines"
        assert raw.startswith("---\n")
        _, fm_text, body = raw.split("---", 2)
        fm = yaml.safe_load(fm_text)
        assert fm["name"] == name
        assert isinstance(fm["description"], str) and len(fm["description"]) < 1024
        assert "allowed-tools" in fm
        assert "## Tool Permissions & Forbidden Actions" in body
