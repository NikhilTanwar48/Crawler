from __future__ import annotations

from collections import Counter, defaultdict
from itertools import combinations
from typing import Any, Dict, List, Tuple

from src.normalize import JobPosting


def deduplicate_for_market(postings: List[JobPosting]) -> List[JobPosting]:
    """Ensure a posting found on multiple sources counts once in market analytics."""
    seen = set()
    unique: List[JobPosting] = []
    for p in postings:
        key = (p.company.lower().strip(), p.title.lower().strip(), p.city.lower().strip())
        if key not in seen:
            seen.add(key)
            unique.append(p)
    return unique


def compute_skill_demand(postings: List[JobPosting]) -> List[Dict[str, Any]]:
    N = len(postings)
    if N == 0:
        return []
    req_counts: Counter = Counter()
    nice_counts: Counter = Counter()
    total_counts: Counter = Counter()

    for p in postings:
        reqs = set(p.skills_required)
        nices = set(p.skills_nice) - reqs
        for s in reqs:
            req_counts[s] += 1
            total_counts[s] += 1
        for s in nices:
            nice_counts[s] += 1
            total_counts[s] += 1

    rows = []
    for skill, cnt in total_counts.most_common():
        rows.append(
            {
                "skill": skill,
                "postings": cnt,
                "pct": round(100.0 * cnt / N, 1),
                "required": req_counts[skill],
                "nice_to_have": nice_counts[skill],
            }
        )
    return rows


def compute_skill_stacks(postings: List[JobPosting], size: int = 3, top_n: int = 10) -> List[Dict[str, Any]]:
    N = len(postings)
    if N == 0:
        return []
    combo_counts: Counter = Counter()
    for p in postings:
        skills = sorted(set(p.skills_required + p.skills_nice))
        if len(skills) >= size:
            for combo in combinations(skills, size):
                combo_counts[combo] += 1
    return [
        {"stack": " + ".join(c), "postings": cnt, "pct": round(100.0 * cnt / N, 1)}
        for c, cnt in combo_counts.most_common(top_n)
    ]


def compute_tiers_and_roadmap(
    postings: List[JobPosting],
    skills_cfg: Dict[str, dict],
    my_skills: List[str],
) -> Dict[str, Any]:
    demand = compute_skill_demand(postings)
    my_set = {s.lower() for s in my_skills}

    tiers: Dict[str, List[Dict[str, Any]]] = {
        "Foundation (>40%)": [],
        "Core (15-40%)": [],
        "Differentiator (5-15%)": [],
        "Emerging (<5%)": [],
    }
    gaps: List[Dict[str, Any]] = []

    for row in demand:
        skill = row["skill"]
        pct = row["pct"]
        effort = skills_cfg.get(skill, {}).get("effort_weeks", 3)
        entry = {
            **row,
            "category": skills_cfg.get(skill, {}).get("category", "Other"),
            "effort_weeks": effort,
            "have": skill.lower() in my_set,
        }
        if pct >= 40:
            tiers["Foundation (>40%)"].append(entry)
        elif pct >= 15:
            tiers["Core (15-40%)"].append(entry)
        elif pct >= 5:
            tiers["Differentiator (5-15%)"].append(entry)
        else:
            tiers["Emerging (<5%)"].append(entry)

        if not entry["have"]:
            gaps.append({**entry, "priority_score": round(pct / max(effort, 1), 2)})

    gaps.sort(key=lambda x: x["priority_score"], reverse=True)

    # Role-family coverage
    by_role: Dict[str, List[JobPosting]] = defaultdict(list)
    for p in postings:
        by_role[p.role_family or "Other"].append(p)

    role_coverage = {}
    for role, r_posts in by_role.items():
        r_demand = compute_skill_demand(r_posts)
        total_weight = sum(d["pct"] for d in r_demand) or 1.0
        covered_weight = sum(d["pct"] for d in r_demand if d["skill"].lower() in my_set)
        role_coverage[role] = round(100.0 * covered_weight / total_weight, 1)

    return {
        "tiers": tiers,
        "top_gaps": gaps[:15],
        "role_coverage": role_coverage,
    }
