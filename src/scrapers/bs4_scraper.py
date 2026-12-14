"""Static httpx + BeautifulSoup4 scraper with optional ego-lite fallback."""

from __future__ import annotations

import httpx

from src.permissions import assert_permitted
from src.scrapers.base import (
    ScrapedJob,
    infer_work_mode,
    strip_html_boilerplate,
    validate_scrape_target,
)


class Bs4Scraper:
    """Lightweight read-only HTML scraper."""

    def __init__(self, timeout_seconds: float = 15.0) -> None:
        self.timeout_seconds = timeout_seconds

    def fetch_html(self, url_or_path: str) -> str:
        assert_permitted("portal-scraper", "scrape_read")
        kind, fixture_path = validate_scrape_target(url_or_path)
        if kind == "fixture" and fixture_path is not None:
            return fixture_path.read_text(encoding="utf-8", errors="ignore")
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
            )
        }
        with httpx.Client(timeout=self.timeout_seconds, follow_redirects=True) as client:
            resp = client.get(url_or_path, headers=headers)
            resp.raise_for_status()
            return resp.text

    def scrape_job(
        self,
        url_or_path: str,
        portal: str = "direct_ats",
        fallback_company: str = "",
        fallback_title: str = "",
    ) -> ScrapedJob:
        html = self.fetch_html(url_or_path)
        parsed = strip_html_boilerplate(html, url=url_or_path)
        title = fallback_title or parsed["title"] or "Quality Engineering Role"
        company = fallback_company or parsed["company"] or "Unknown Company"
        location = parsed["location"] or "Unspecified"
        jd_text = parsed["text"]
        verification = "Active" if len(jd_text) > 120 else "Unverified (Thin/JS-Gated)"
        return ScrapedJob(
            title=title,
            company=company,
            location=location,
            work_mode=infer_work_mode(location, jd_text),
            portal=portal,
            url=url_or_path,
            jd_text=jd_text,
            verification_status=verification,
            driver_used="bs4",
        )
