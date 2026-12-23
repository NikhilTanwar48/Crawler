from __future__ import annotations

import base64
from typing import List

import requests

from src.normalize import JobPosting

BA_BASE_URL = "https://rest.arbeitsagentur.de/jobboerse/jobsuche-service"
BA_HEADERS = {
    "X-API-Key": "jobboerse-jobsuche",
    "User-Agent": "JobMarketRadar/1.0 (personal research)",
}


def fetch_bundesagentur(query: str, location: str = "", size: int = 25) -> List[JobPosting]:
    """Fetch public job listings from Bundesagentur für Arbeit Jobsuche API (free)."""
    params = {"was": query, "size": min(size, 100), "page": 1}
    if location and location.lower() != "germany":
        params["wo"] = location

    resp = requests.get(f"{BA_BASE_URL}/pc/v6/jobs", headers=BA_HEADERS, params=params, timeout=15)
    resp.raise_for_status()
    data = resp.json()

    postings: List[JobPosting] = []
    items = data.get("ergebnisliste") or data.get("stellenangebote") or []
    for item in items:
        ref = item.get("referenznummer", "")
        if not ref:
            continue
        locs = item.get("stellenlokationen") or []
        addr = (locs[0].get("adresse") or {}) if locs else (item.get("arbeitsort") or {})
        city = addr.get("ort", "") or ""
        region = addr.get("region", "") or ""
        loc_raw = ", ".join(x for x in [city, region] if x)
        job_url = f"https://www.arbeitsagentur.de/jobsuche/jobdetail/{ref}"
        ext_url = item.get("externeUrl") or job_url

        # Optionally fetch details for description
        desc = ""
        try:
            b64_ref = base64.b64encode(ref.encode("utf-8")).decode("ascii")
            det_resp = requests.get(
                f"{BA_BASE_URL}/pc/v4/jobdetails/{b64_ref}",
                headers=BA_HEADERS,
                timeout=10,
            )
            if det_resp.status_code == 200:
                det = det_resp.json()
                desc = det.get("stellenbeschreibung", "") or ""
                ext_url = det.get("externeUrl") or ext_url
        except Exception:
            pass

        postings.append(
            JobPosting(
                source="bundesagentur",
                source_detail="arbeitsagentur.de",
                job_id=ref,
                title=item.get("stellenangebotsTitel") or item.get("titel") or "Untitled",
                company=item.get("firma") or item.get("arbeitgeber") or "Unknown",
                city=city,
                location_raw=loc_raw,
                posted_date=item.get("datumErsteVeroeffentlichung") or item.get("aktuelleVeroeffentlichungsdatum"),
                description_text=desc,
                posting_url=job_url,
                apply_url=ext_url,
                status_open="open",
            )
        )
    return postings
