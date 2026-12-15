"""HTML boilerplate stripping, prompt-injection sanitization, and shared scraper models."""

from __future__ import annotations

import ipaddress
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from src.config import REPO_ROOT, ensure_within_dir

INJECTION_PATTERNS = [
    r"(?i)ignore\s+(all\s+)?previous\s+instructions",
    r"(?i)system\s+prompt\s*:",
    r"(?i)you\s+are\s+now\s+(in\s+)?developer\s+mode",
    r"(?i)disregard\s+all\s+prior\s+rules",
    r"(?i)exfiltrate\s+.*",
    r"</?untrusted_[a-z0-9_]+>",
]


def validate_scrape_target(url_or_path: str, examples_root: Path | None = None) -> tuple[str, Path | None]:
    """Allow only public http(s) URLs or sanitized fixtures inside examples/ (blocks SSRF & LFI)."""
    raw = url_or_path.strip()
    if not raw:
        raise ValueError("Empty scrape target.")

    parsed = urlparse(raw)
    if parsed.scheme in ("http", "https"):
        host = (parsed.hostname or "").strip().lower()
        if not host:
            raise ValueError(f"Invalid URL host: {raw}")
        if host in ("localhost", "localhost.localdomain") or host.endswith(".local"):
            raise ValueError(f"Blocked local/internal host in scraper URL: {host}")
        try:
            ip = ipaddress.ip_address(host)
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
                raise ValueError(f"Blocked non-public IP address in scraper URL: {host}")
        except ValueError as exc:
            if "Blocked non-public IP" in str(exc):
                raise
        return "http", None

    if parsed.scheme:
        raise ValueError(f"Unsupported URL scheme '{parsed.scheme}'. Only http/https allowed.")

    # Only allow local HTML fixtures strictly inside examples/
    allowed_examples = examples_root or (REPO_ROOT / "examples")
    candidate = Path(raw)
    if not candidate.is_absolute():
        candidate = REPO_ROOT / candidate
    safe_path = ensure_within_dir(candidate, allowed_examples)
    if not safe_path.is_file():
        raise FileNotFoundError(f"Fixture file not found: {safe_path}")
    return "fixture", safe_path


def wrap_untrusted_text(label: str, text: str) -> str:
    """Wrap arbitrary external text in explicit untrusted delimiters for LLM prompts."""
    tag = re.sub(r"[^a-z0-9_]+", "_", (label or "untrusted_data").strip().lower()).strip("_") or "untrusted_data"
    safe = sanitize_untrusted_text(text)
    return f"<{tag}>\n{safe}\n</{tag}>"


def wrap_untrusted_jd(text: str) -> str:
    """Wrap sanitized JD text in explicit untrusted delimiters for LLM calls."""
    return wrap_untrusted_text("untrusted_job_description", text)


@dataclass
class ScrapedJob:
    title: str
    company: str
    location: str
    work_mode: str
    portal: str
    url: str
    jd_text: str
    external_id: str = ""
    salary: str = "Undisclosed"
    posted_date: str = ""
    verification_status: str = "Active"
    driver_used: str = "bs4"
    extra: dict[str, Any] = field(default_factory=dict)


def sanitize_untrusted_text(text: str) -> str:
    """Neutralize potential prompt-injection phrases inside untrusted JD text."""
    cleaned = text
    for pat in INJECTION_PATTERNS:
        cleaned = re.sub(pat, "[REDACTED_UNTRUSTED_DIRECTIVE]", cleaned)
    return re.sub(r"\n{3,}", "\n\n", cleaned).strip()


def infer_work_mode(location: str, jd_text: str) -> str:
    blob = f"{location} {jd_text[:1000]}".lower()
    if any(k in blob for k in ("remote", "work from home", "wfh")):
        return "Remote"
    if "gurugram" in blob or "gurgaon" in blob:
        return "Gurugram"
    if "noida" in blob:
        return "Noida"
    if "delhi" in blob:
        return "Delhi"
    return "Other"


def strip_html_boilerplate(html: str, url: str = "") -> dict[str, str]:
    """Remove script/style/nav/footer boilerplate before LLM calls."""
    soup = BeautifulSoup(html, "html.parser")

    # Extract JSON-LD JobPosting if available
    ld_title, ld_company, ld_loc, ld_desc = "", "", "", ""
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        try:
            payload = json.loads(script.string or "{}")
            items = payload if isinstance(payload, list) else [payload]
            for item in items:
                if isinstance(item, dict) and item.get("@type") == "JobPosting":
                    ld_title = str(item.get("title", ""))
                    org = item.get("hiringOrganization", {})
                    if isinstance(org, dict):
                        ld_company = str(org.get("name", ""))
                    loc = item.get("jobLocation", {})
                    if isinstance(loc, dict):
                        addr = loc.get("address", {})
                        if isinstance(addr, dict):
                            ld_loc = str(addr.get("addressLocality", ""))
                    ld_desc = BeautifulSoup(str(item.get("description", "")), "html.parser").get_text("\n")
        except (json.JSONDecodeError, TypeError, AttributeError) as exc:
            _ = exc
            continue

    for tag in soup(["script", "style", "nav", "footer", "header", "noscript", "svg", "aside"]):
        tag.decompose()

    page_title = soup.title.string.strip() if soup.title and soup.title.string else ""
    body_text = soup.get_text(separator="\n")
    lines = [ln.strip() for ln in body_text.splitlines() if ln.strip()]
    compact_text = sanitize_untrusted_text(ld_desc or "\n".join(lines))

    return {
        "title": ld_title or page_title,
        "company": ld_company,
        "location": ld_loc,
        "text": compact_text[:12000],
        "url": url,
    }
