from __future__ import annotations

from typing import List

import requests

from src.normalize import JobPosting


def fetch_greenhouse_board(board_token: str, company_name: str = "") -> List[JobPosting]:
    """Fetch public jobs from Greenhouse JSON API (free)."""
    url = f"https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs?content=true"
    resp = requests.get(url, timeout=15)
    resp.raise_for_status()
    data = resp.json()

    postings: List[JobPosting] = []
    for job in data.get("jobs", []):
        loc = (job.get("location") or {}).get("name", "")
        postings.append(
            JobPosting(
                source="company_site",
                source_detail="boards.greenhouse.io",
                job_id=str(job.get("id", "")),
                title=job.get("title", "Untitled"),
                company=company_name or board_token,
                city=loc.split(",")[0].strip() if loc else "",
                location_raw=loc,
                posted_date=(job.get("updated_at") or "")[:10] or None,
                description_text=job.get("content", "") or "",
                posting_url=job.get("absolute_url", ""),
                apply_url=job.get("absolute_url", ""),
                status_open="open",
            )
        )
    return postings


def fetch_lever_board(company_slug: str, company_name: str = "") -> List[JobPosting]:
    """Fetch public jobs from Lever JSON API (free)."""
    url = f"https://api.lever.co/v0/postings/{company_slug}?mode=json"
    resp = requests.get(url, timeout=15)
    resp.raise_for_status()
    data = resp.json()

    postings: List[JobPosting] = []
    for job in data:
        cats = job.get("categories") or {}
        loc = cats.get("location", "")
        postings.append(
            JobPosting(
                source="company_site",
                source_detail="jobs.lever.co",
                job_id=str(job.get("id", "")),
                title=job.get("text", "Untitled"),
                company=company_name or company_slug,
                city=loc.split(",")[0].strip() if loc else "",
                location_raw=loc,
                description_text=job.get("descriptionPlain", "") or "",
                posting_url=job.get("hostedUrl", ""),
                apply_url=job.get("applyUrl", "") or job.get("hostedUrl", ""),
                status_open="open",
            )
        )
    return postings
