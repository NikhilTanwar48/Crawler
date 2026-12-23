from __future__ import annotations

import re
from datetime import datetime
from typing import List, Literal, Optional
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

from pydantic import BaseModel, Field

SourceStatus = Literal["idle", "running", "done", "failed", "skipped", "unavailable"]
OpenStatus = Literal["open", "expired", "unknown"]
AppStatus = Literal["none", "saved", "applied", "interview", "rejected", "hidden"]

TRACKING_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "refId",
    "trackingId",
    "trk",
    "fbclid",
    "gclid",
}


class JobPosting(BaseModel):
    """Unified schema for all job postings across sources."""

    source: str
    source_detail: str = ""
    job_id: str
    title: str
    company: str
    city: str = ""
    location_raw: str = ""
    remote_flag: bool = False
    employment_type: str = ""
    role_family: str = ""
    posted_date: Optional[str] = None
    valid_through: Optional[str] = None
    first_seen: str = Field(default_factory=lambda: datetime.utcnow().isoformat(timespec="seconds"))
    last_seen: str = Field(default_factory=lambda: datetime.utcnow().isoformat(timespec="seconds"))
    description_text: str = ""
    language_of_posting: str = ""
    german_level: str = ""
    english_ok: Optional[bool] = None
    skills_required: List[str] = Field(default_factory=list)
    skills_nice: List[str] = Field(default_factory=list)
    posting_url: str
    apply_url: str = ""
    also_on: List[str] = Field(default_factory=list)
    status_open: OpenStatus = "unknown"
    raw_json_path: str = ""

    # Local UI / tracker metadata
    is_new: bool = False
    relevance_score: float = 0.0
    app_status: AppStatus = "none"
    app_note: str = ""
    app_date: Optional[str] = None


def clean_url(url: str) -> str:
    """Strip safe tracking parameters without altering the destination."""
    if not url:
        return ""
    try:
        parsed = urlparse(url.strip())
        query = parse_qs(parsed.query, keep_blank_values=True)
        filtered = {k: v for k, v in query.items() if k not in TRACKING_PARAMS}
        new_query = urlencode(filtered, doseq=True)
        return urlunparse(parsed._replace(query=new_query))
    except Exception:
        return url.strip()


def normalize_title(title: str) -> str:
    """Normalize job title for deduplication."""
    t = title.lower()
    t = re.sub(r"\(m/w/d\)|\(w/m/d\)|\(f/m/d\)|\(d/f/m\)|\(all genders\)", "", t)
    t = re.sub(r"[^a-z0-9äöüß\s]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def normalize_company(company: str) -> str:
    """Normalize company name for deduplication."""
    c = company.lower()
    c = re.sub(r"\b(gmbh|ag|se|kg|ohg|inc|ltd|llc|co\.|corp)\b", "", c)
    c = re.sub(r"[^a-z0-9äöüß\s]", " ", c)
    c = re.sub(r"\s+", " ", c).strip()
    return c
