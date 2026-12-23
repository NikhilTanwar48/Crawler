from __future__ import annotations

import requests

from src.normalize import JobPosting
from src.sources.websearch import extract_jsonld_job


def check_link_still_open(url: str) -> str:
    """Re-fetch a posting URL and return 'open', 'expired', or 'unknown'."""
    try:
        resp = requests.get(url, timeout=10, headers={"User-Agent": "JobMarketRadar/1.0"}, allow_redirects=True)
        if resp.status_code in (404, 410):
            return "expired"
        if resp.status_code == 200:
            low = resp.text.lower()
            if any(k in low for k in ["position filled", "no longer available", "stelle nicht mehr verfügbar", "abgelaufen"]):
                return "expired"
            return "open"
    except Exception:
        return "unknown"
    return "unknown"


def check_watchlist_url(company: str, career_url: str) -> list[JobPosting]:
    """Check a watchlisted company career URL for JSON-LD job postings."""
    try:
        resp = requests.get(career_url, timeout=12, headers={"User-Agent": "JobMarketRadar/1.0"})
        if resp.status_code == 200:
            job = extract_jsonld_job(resp.text, career_url)
            if job:
                job.company = company
                return [job]
    except Exception:
        pass
    return []
