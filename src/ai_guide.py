from __future__ import annotations

import hashlib
import os
import sqlite3
from typing import List

import requests

from src.normalize import JobPosting

GEMINI_MODEL = "gemini-3.5-flash-lite"
GEMINI_URL = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"


def _get_cached_guide(cache_key: str, db_path: str = "data/jobs.db") -> str | None:
    try:
        with sqlite3.connect(db_path) as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS gemini_cache (cache_key TEXT PRIMARY KEY, response_md TEXT)"
            )
            row = conn.execute(
                "SELECT response_md FROM gemini_cache WHERE cache_key=?", (cache_key,)
            ).fetchone()
            return row[0] if row else None
    except Exception:
        return None


def _save_cached_guide(cache_key: str, response_md: str, db_path: str = "data/jobs.db") -> None:
    try:
        with sqlite3.connect(db_path) as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS gemini_cache (cache_key TEXT PRIMARY KEY, response_md TEXT)"
            )
            conn.execute(
                "INSERT OR REPLACE INTO gemini_cache (cache_key, response_md) VALUES (?, ?)",
                (cache_key, response_md),
            )
    except Exception:
        pass


def analyze_jobs_with_gemini(
    query: str,
    location: str,
    postings: List[JobPosting],
    my_skills: List[str],
    max_jobs: int = 15,
) -> str:
    """Use Gemini to analyze scraped 'About the job' descriptions and act as a career guide."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not set in .env")

    with_desc = [p for p in postings if (p.description_text or "").strip()]
    sample = with_desc[:max_jobs] if with_desc else postings[:max_jobs]
    if not sample:
        return "No postings available to analyze. Fetch some jobs first."

    raw_key = f"{query.lower()}|{location.lower()}|{len(sample)}|{','.join(sorted(my_skills))}"
    cache_key = hashlib.sha256(raw_key.encode("utf-8")).hexdigest()
    cached = _get_cached_guide(cache_key)
    if cached:
        return cached + "\n\n*(Loaded from local cache — 0 Gemini quota used)*"

    snippets = []
    for idx, p in enumerate(sample, 1):
        desc = (p.description_text or "")[:800].replace("\n", " ")
        snippets.append(
            f"[{idx}] {p.title} | {p.company} | {p.city or p.location_raw} | "
            f"Source: {p.source}\nAbout: {desc}"
        )

    prompt = (
        f"You are a senior career & technical mentor for an MSc Web & Data Science student in Germany "
        f"(German B1, English fluent).\n"
        f"Search query: '{query}' in '{location}'.\n"
        f"Student's current skills: {', '.join(my_skills) if my_skills else 'None listed'}.\n\n"
        f"Below are {len(sample)} real job postings (including their 'About the job' sections):\n\n"
        + "\n\n".join(snippets)
        + "\n\nBased ONLY on these postings, provide a concise, actionable Career Guide with:\n"
        "1. **Most Demanded Skills Right Now** (top 5–8 skills with approximate frequency and whether they are must-have vs nice-to-have).\n"
        "2. **Common Tool & Skill Combinations** (what stacks appear together).\n"
        "3. **Language & Level Reality** (how many require fluent German vs English-only / B1 OK).\n"
        "4. **Your Personal 4-Week Action Plan** (what to learn or build next given the student's current skills vs what these postings ask for).\n"
    )

    resp = requests.post(
        GEMINI_URL,
        params={"key": api_key},
        json={
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"maxOutputTokens": 2048, "temperature": 0.3},
        },
        timeout=45,
    )
    if resp.status_code == 429:
        raise RuntimeError("Gemini free-tier rate limit reached (429). Wait ~60 seconds and try again.")
    if resp.status_code != 200:
        raise RuntimeError(f"Gemini API error {resp.status_code}: {resp.text[:300]}")

    data = resp.json()
    try:
        text = data["candidates"][0]["content"]["parts"][0]["text"]
        _save_cached_guide(cache_key, text)
        return text
    except (KeyError, IndexError) as exc:
        raise RuntimeError(f"Unexpected Gemini response format: {data}") from exc
