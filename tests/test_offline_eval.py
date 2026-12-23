"""CI gate: extraction F1, field accuracy, and ranking order on labeled postings."""
from __future__ import annotations

import json
from pathlib import Path

import src.extract as extract_mod
from src.extract import JobExtractor
from src.normalize import JobPosting
from src.rank import rank_postings

extract_mod.detect = None

ROOT = Path(__file__).resolve().parents[1]
LABELS = ROOT / "evals" / "labeled_postings.jsonl"
THRESHOLDS = json.loads((ROOT / "evals" / "thresholds.json").read_text())


def _f1(pred: list[str], gold: list[str]) -> float:
    p, g = set(pred), set(gold)
    if not p and not g:
        return 1.0
    tp = len(p & g)
    prec = tp / len(p) if p else 0.0
    rec = tp / len(g) if g else 0.0
    if prec + rec == 0:
        return 0.0
    return 2 * prec * rec / (prec + rec)


def _load():
    rows = [json.loads(line) for line in LABELS.read_text().splitlines() if line.strip()]
    assert len(rows) >= THRESHOLDS["min_rows"]
    return rows


def test_extraction_and_ranking_do_not_regress():
    rows = _load()
    extractor = JobExtractor(ROOT / "config.yaml")
    skill_scores = []
    employment_hits = 0
    german_hits = 0
    postings = []

    for row in rows:
        posting = extractor.enrich_posting(
            JobPosting(
                source="eval",
                job_id=row["id"],
                title=row["title"],
                company=row["company"],
                city=row["city"],
                description_text=row["description"],
                posting_url=f"https://example.local/{row['id']}",
            )
        )
        skill_scores.append(_f1(posting.skills_required, row["skills_required"]))
        if row.get("skills_nice") is not None:
            skill_scores.append(_f1(posting.skills_nice, row["skills_nice"]))
        employment_hits += int(posting.employment_type == row["employment_type"])
        german_hits += int(posting.german_level == row["german_level"])
        postings.append((row["relevance"], posting))

    skill_f1 = sum(skill_scores) / len(skill_scores)
    employment_acc = employment_hits / len(rows)
    german_acc = german_hits / len(rows)

    ranked = rank_postings([p for _, p in postings], ["data analyst", "sql"], "Berlin")
    score_by_id = {p.job_id: p.relevance_score for p in ranked}
    pairs = 0
    correct = 0
    for i, (rel_i, post_i) in enumerate(postings):
        for rel_j, post_j in postings[i + 1 :]:
            if rel_i == rel_j:
                continue
            si = score_by_id.get(post_i.job_id, 0.0)
            sj = score_by_id.get(post_j.job_id, 0.0)
            pairs += 1
            higher_rel_wins = (rel_i > rel_j and si > sj) or (rel_j > rel_i and sj > si)
            correct += int(higher_rel_wins)
    pairwise = correct / pairs if pairs else 0.0

    failures = []
    if skill_f1 < THRESHOLDS["skill_f1"]:
        failures.append(f"skill_f1 {skill_f1:.3f} < {THRESHOLDS['skill_f1']}")
    if employment_acc < THRESHOLDS["employment_accuracy"]:
        failures.append(f"employment_accuracy {employment_acc:.3f} < {THRESHOLDS['employment_accuracy']}")
    if german_acc < THRESHOLDS["german_accuracy"]:
        failures.append(f"german_accuracy {german_acc:.3f} < {THRESHOLDS['german_accuracy']}")
    if pairwise < THRESHOLDS["ranking_pairwise"]:
        failures.append(f"ranking_pairwise {pairwise:.3f} < {THRESHOLDS['ranking_pairwise']}")
    assert not failures, "; ".join(failures)
