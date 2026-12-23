from __future__ import annotations

import math
import re
from typing import List

from src.normalize import JobPosting

try:
    from rapidfuzz import fuzz
except ImportError:  # pragma: no cover
    fuzz = None


def _tokenize(text: str) -> List[str]:
    return re.findall(r"[a-z0-9äöüß]+", text.lower())


def rank_postings(
    postings: List[JobPosting],
    query_terms: List[str],
    location: str = "",
) -> List[JobPosting]:
    """Rank postings using BM25-like term frequency + fuzzy title match."""
    if not postings:
        return []
    if not query_terms:
        for p in postings:
            p.relevance_score = 1.0
        return postings

    terms_lower = [t.lower().strip() for t in query_terms if t.strip()]
    loc_lower = location.lower().strip()

    # Document frequency for IDF
    N = len(postings)
    df: dict[str, int] = {t: 0 for t in terms_lower}
    for p in postings:
        blob = f"{p.title} {p.company} {p.description_text}".lower()
        for t in terms_lower:
            if t in blob:
                df[t] += 1

    scored: List[JobPosting] = []
    for p in postings:
        title_l = p.title.lower()
        desc_l = (p.description_text or "").lower()
        score = 0.0

        for idx, t in enumerate(terms_lower):
            weight = 2.0 if idx == 0 else 1.0
            idf = math.log(1 + (N - df[t] + 0.5) / (df[t] + 0.5))
            if t in title_l:
                score += 3.0 * weight * idf
            if t in desc_l:
                tf = desc_l.count(t)
                score += (1.2 * tf / (tf + 1.0)) * weight * idf
            if fuzz is not None:
                sim = fuzz.partial_ratio(t, title_l) / 100.0
                if sim > 0.75:
                    score += sim * weight

        if loc_lower and loc_lower != "germany":
            if loc_lower in (p.city or "").lower() or loc_lower in (p.location_raw or "").lower():
                score += 1.5
            elif loc_lower == "remote" and p.remote_flag:
                score += 1.5

        p.relevance_score = round(score, 2)
        if score > 0 or not query_terms:
            scored.append(p)

    scored.sort(key=lambda x: x.relevance_score, reverse=True)
    return scored
