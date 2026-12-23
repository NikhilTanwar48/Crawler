from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import List
from urllib.parse import quote_plus

from src.budget import BudgetGuard, get_run_cost, get_run_dataset_id
from src.normalize import JobPosting, clean_url

ACTOR_ID = "easyapi/stepstone-jobs-scraper"
EST_COST_PER_50 = 0.06


def fetch_stepstone(
    query: str,
    location: str = "Germany",
    max_items: int = 50,
    budget: BudgetGuard | None = None,
    dry_run: bool = False,
) -> List[JobPosting]:
    """Fetch StepStone.de job listings via Apify."""
    est_cost = round(EST_COST_PER_50 * (max_items / 50.0), 4)
    if dry_run:
        return []
    if budget:
        budget.check_or_raise(est_cost)

    token = os.getenv("APIFY_TOKEN", "")
    if not token:
        raise RuntimeError("APIFY_TOKEN is not set in .env")

    from apify_client import ApifyClient

    client = ApifyClient(token)
    q_slug = "-".join(query.lower().split())
    search_url = f"https://www.stepstone.de/jobs/{quote_plus(q_slug)}"
    if location and location.lower() != "germany":
        loc_slug = "-".join(location.lower().split())
        search_url += f"/in-{quote_plus(loc_slug)}"

    run = client.actor(ACTOR_ID).call(
        run_input={
            "searchUrls": [search_url],
            "maxItems": max_items,
        }
    )
    dataset_id = get_run_dataset_id(run)
    items = list(client.dataset(dataset_id).iterate_items()) if dataset_id else []

    raw_dir = Path("data/raw")
    raw_dir.mkdir(parents=True, exist_ok=True)
    raw_path = raw_dir / f"stepstone_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.json"
    raw_path.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")

    actual_cost = get_run_cost(run, est_cost)
    if budget:
        budget.record("stepstone", ACTOR_ID, est_cost, actual_cost, len(items))

    postings: List[JobPosting] = []
    for idx, it in enumerate(items):
        url = clean_url(it.get("url") or it.get("jobUrl") or "")
        if not url:
            continue
        postings.append(
            JobPosting(
                source="stepstone",
                source_detail="stepstone.de",
                job_id=str(it.get("id") or f"ss-{idx}"),
                title=it.get("title", "Untitled"),
                company=it.get("companyName") or it.get("company", "Unknown"),
                city=str(it.get("location", "")).split(",")[0].strip(),
                location_raw=str(it.get("location", "")),
                posted_date=it.get("datePosted"),
                description_text=it.get("description", ""),
                posting_url=url,
                apply_url=clean_url(it.get("applyUrl") or url),
                raw_json_path=str(raw_path),
                status_open="open",
            )
        )
    return postings
