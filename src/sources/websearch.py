from __future__ import annotations

import json
import os
from datetime import datetime
from typing import List, Optional
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

from src.budget import BudgetGuard
from src.normalize import JobPosting, clean_url

ACTOR_ID = "apify/google-search-scraper"
EST_COST_PER_QUERY = 0.005


def extract_jsonld_job(html: str, url: str) -> Optional[JobPosting]:
    """Extract schema.org JobPosting from HTML JSON-LD blocks."""
    soup = BeautifulSoup(html, "html.parser")
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string or "")
        except Exception:
            continue
        candidates = data if isinstance(data, list) else [data]
        for obj in candidates:
            if not isinstance(obj, dict):
                continue
            if obj.get("@type") == "JobPosting":
                valid_through = obj.get("validThrough")
                if valid_through:
                    try:
                        if datetime.fromisoformat(valid_through[:10]) < datetime.utcnow():
                            return None
                    except Exception:
                        pass
                org = obj.get("hiringOrganization") or {}
                company = org.get("name", "Unknown") if isinstance(org, dict) else "Unknown"
                loc = obj.get("jobLocation") or {}
                if isinstance(loc, list) and loc:
                    loc = loc[0]
                addr = loc.get("address", {}) if isinstance(loc, dict) else {}
                city = addr.get("addressLocality", "") if isinstance(addr, dict) else ""
                host = urlparse(url).netloc
                return JobPosting(
                    source="company_site",
                    source_detail=host,
                    job_id=url,
                    title=obj.get("title", "Untitled"),
                    company=company,
                    city=city,
                    location_raw=city,
                    posted_date=(obj.get("datePosted") or "")[:10] or None,
                    valid_through=valid_through,
                    description_text=BeautifulSoup(obj.get("description", ""), "html.parser").get_text(" "),
                    posting_url=clean_url(url),
                    apply_url=clean_url(url),
                    status_open="open",
                )
    # Fallback: extract basic title & main text if JSON-LD is missing
    title_el = soup.find("h1") or soup.find("title")
    title = title_el.get_text(" ", strip=True) if title_el else ""
    if not title:
        return None
    main_el = soup.find("main") or soup.find("article") or soup.body
    desc = main_el.get_text(" ", strip=True)[:4000] if main_el else ""
    host = urlparse(url).netloc
    return JobPosting(
        source="company_site",
        source_detail=host,
        job_id=url,
        title=title[:150],
        company=host.split(".")[0].capitalize(),
        location_raw="Germany",
        description_text=desc,
        posting_url=clean_url(url),
        apply_url=clean_url(url),
        status_open="open",
    )


def fetch_google_company_jobs(
    queries: List[str],
    max_results_per_query: int = 10,
    budget: BudgetGuard | None = None,
    dry_run: bool = False,
    existing_urls: set[str] | None = None,
) -> List[JobPosting]:
    """Run Google Search via Apify and extract JobPosting pages."""
    est_cost = round(EST_COST_PER_QUERY * len(queries), 4)
    if dry_run:
        return []
    if budget:
        budget.check_or_raise(est_cost)

    token = os.getenv("APIFY_TOKEN", "")
    if not token:
        raise RuntimeError("APIFY_TOKEN is not set in .env")

    from apify_client import ApifyClient

    client = ApifyClient(token)
    run = client.actor(ACTOR_ID).call(
        run_input={"queries": "\n".join(queries), "maxResultsPerQuery": max_results_per_query, "country": "de"}
    )
    from src.budget import get_run_cost, get_run_dataset_id
    dataset_id = get_run_dataset_id(run)
    items = list(client.dataset(dataset_id).iterate_items()) if dataset_id else []
    actual_cost = get_run_cost(run, est_cost)
    if budget:
        budget.record("company_site", ACTOR_ID, est_cost, actual_cost, len(items))

    known = existing_urls or set()
    postings: List[JobPosting] = []
    for item in items:
        for res in item.get("organicResults", []):
            url = res.get("url")
            if not url or clean_url(url) in known or url in known:
                continue
            try:
                resp = requests.get(url, timeout=10, headers={"User-Agent": "JobMarketRadar/1.0"})
                if resp.status_code == 200:
                    job = extract_jsonld_job(resp.text, url)
                    if job:
                        postings.append(job)
            except Exception:
                continue
    return postings
