from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

from src.analyze import compute_skill_demand, compute_skill_stacks, compute_tiers_and_roadmap, deduplicate_for_market
from src.normalize import JobPosting


def export_markdown_report(
    postings: List[JobPosting],
    skills_cfg: Dict[str, dict],
    my_skills: List[str],
    output_dir: str | Path = "reports",
) -> Path:
    unique = deduplicate_for_market(postings)
    N = len(unique)
    demand = compute_skill_demand(unique)
    stacks = compute_skill_stacks(unique, size=3, top_n=8)
    roadmap = compute_tiers_and_roadmap(unique, skills_cfg, my_skills)

    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    date_str = datetime.utcnow().strftime("%Y-%m-%d")
    out_path = out_dir / f"{date_str}.md"

    lines = [
        f"# Job Market Radar Report — {date_str}",
        "",
        f"Based on **{N}** collected deduplicated postings.",
        "",
        "## Top Skills Demand",
        "| Skill | Postings | % | Required | Nice-to-have |",
        "| :--- | ---: | ---: | ---: | ---: |",
    ]
    for r in demand[:20]:
        lines.append(f"| {r['skill']} | {r['postings']} | {r['pct']}% | {r['required']} | {r['nice_to_have']} |")

    lines += ["", "## Top Skill Stacks (3-skill bundles)"]
    for s in stacks:
        lines.append(f"- **{s['stack']}**: {s['postings']} postings ({s['pct']}%)")

    lines += ["", "## My Role Coverage"]
    for role, cov in roadmap["role_coverage"].items():
        lines.append(f"- **{role}**: ~{cov}% skill demand covered")

    lines += ["", "## Top Learning Gaps (Demand / Effort)"]
    for g in roadmap["top_gaps"][:10]:
        lines.append(f"- **{g['skill']}** ({g['pct']}%, ~{g['effort_weeks']}w effort)")

    out_path.write_text("\n".join(lines), encoding="utf-8")
    return out_path
