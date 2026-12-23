from __future__ import annotations

import json
import random
from datetime import datetime, timedelta
from pathlib import Path

from src.normalize import JobPosting

SOURCES = [
    ("linkedin", "linkedin.com"),
    ("stepstone", "stepstone.de"),
    ("xing", "xing.com"),
    ("bundesagentur", "arbeitsagentur.de"),
    ("company_site", "jobs.personio.de"),
    ("company_site", "boards.greenhouse.io"),
    ("company_site", "jobs.lever.co"),
    ("company_site", "join.com"),
]

CITIES = ["Koblenz", "Cologne", "Frankfurt", "Düsseldorf", "Mainz", "Berlin", "Munich", "Hamburg", "Remote"]
COMPANIES = [
    "CompuGroup Medical", "Debeka", "Canyon Bicycles", "REWE digital", "RTL Deutschland",
    "Deutsche Bank", "Commerzbank", "Trivago", "Zalando", "N26", "Celonis", "Personio",
    "SAP", "Bosch", "Siemens", "Allianz", "DeepL", "ada Learning", "Scalable Capital", "Trade Republic",
]
ROLE_TEMPLATES = [
    ("Werkstudent Data Analyst (m/w/d)", "Data Analyst", "Werkstudent", ["Python", "SQL", "Power BI", "Excel"], ["Tableau", "Git"]),
    ("Working Student Business Intelligence (m/w/d)", "BI Analyst", "Werkstudent", ["SQL", "Power BI", "Excel"], ["Python", "Looker"]),
    ("Junior Data Scientist (m/w/d)", "Data Scientist", "Junior", ["Python", "SQL", "Pandas", "scikit-learn", "Statistics"], ["XGBoost", "Docker"]),
    ("Werkstudent Machine Learning / AI (m/w/d)", "ML Engineer", "Werkstudent", ["Python", "PyTorch", "Git"], ["Docker", "FastAPI", "LLMs"]),
    ("Junior Data Engineer (m/w/d)", "Data Engineer", "Junior", ["Python", "SQL", "dbt", "Airflow", "AWS"], ["Spark", "Databricks", "Docker"]),
    ("Praktikum Data Analytics (m/w/d)", "Data Analyst", "Praktikum", ["SQL", "Python", "Pandas"], ["Power BI", "Tableau"]),
    ("Senior Data Engineer (m/w/d)", "Data Engineer", "Senior", ["Python", "SQL", "Spark", "Databricks", "Kubernetes", "AWS"], ["Kafka", "Airflow"]),
    ("ML Engineer - GenAI & RAG (m/w/d)", "ML Engineer", "Junior", ["Python", "PyTorch", "LLMs", "RAG", "Docker"], ["LangChain", "FastAPI"]),
]


def generate_sample_dataset(output_path: str | Path = "data/sample/sample_postings.json", count: int = 200) -> list[dict]:
    random.seed(42)
    postings = []
    now = datetime.utcnow()

    for i in range(1, count + 1):
        source, source_detail = random.choice(SOURCES)
        title, role_family, emp_type, req_skills, nice_skills = random.choice(ROLE_TEMPLATES)
        company = random.choice(COMPANIES)
        city = random.choice(CITIES)
        remote = city == "Remote" or random.random() < 0.35
        days_ago = random.randint(0, 45)
        posted_date = (now - timedelta(days=days_ago)).strftime("%Y-%m-%d")

        is_en = random.random() < 0.45
        if is_en:
            german_level = random.choice(["none / English OK", "basic (A2-B1)"])
            english_ok = True
            lang = "en"
            desc = (
                f"We are looking for a {title} at {company} in {city}. "
                f"Requirements: {', '.join(req_skills)}. "
                f"Nice to have: {', '.join(nice_skills)}. "
                f"Working language is English; no German required."
            )
        else:
            german_level = random.choice(["business (B2)", "fluent (C1+)", "basic (A2-B1)"])
            english_ok = german_level == "basic (A2-B1)"
            lang = "de"
            desc = (
                f"Für unseren Standort {city} sucht {company} Verstärkung als {title}. "
                f"Anforderungen: {', '.join(req_skills)}. "
                f"Wünschenswert: {', '.join(nice_skills)}. "
                f"{'Gute Deutschkenntnisse (B2).' if german_level == 'business (B2)' else 'Fließend Deutsch (C1+) erforderlich.'}"
            )

        url_slug = f"{source}-{i}-{company.lower().replace(' ', '-')}"
        posting = JobPosting(
            source=source,
            source_detail=source_detail,
            job_id=f"sample-{source}-{i}",
            title=title,
            company=company,
            city=city,
            location_raw=f"{city}, Germany",
            remote_flag=remote,
            employment_type=emp_type,
            role_family=role_family,
            posted_date=posted_date,
            first_seen=(now - timedelta(days=min(days_ago, 5))).isoformat(timespec="seconds"),
            last_seen=now.isoformat(timespec="seconds"),
            description_text=desc,
            language_of_posting=lang,
            german_level=german_level,
            english_ok=english_ok,
            skills_required=req_skills,
            skills_nice=nice_skills,
            posting_url=f"https://{source_detail}/jobs/{url_slug}",
            apply_url=f"https://{source_detail}/jobs/{url_slug}/apply",
            status_open="open",
        )
        postings.append(posting.model_dump())

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(postings, indent=2, ensure_ascii=False), encoding="utf-8")
    return postings


if __name__ == "__main__":
    data = generate_sample_dataset()
    print(f"Generated {len(data)} sample postings.")
