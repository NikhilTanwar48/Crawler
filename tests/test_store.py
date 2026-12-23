from pathlib import Path

from data.sample.generate_sample import generate_sample_dataset
from src.normalize import JobPosting, clean_url, normalize_company, normalize_title
from src.store import JobStore


def test_clean_url_strips_tracking():
    url = "https://jobs.personio.de/job/123?utm_source=linkedin&gh_jid=456&trk=abc"
    assert clean_url(url) == "https://jobs.personio.de/job/123?gh_jid=456"


def test_normalize_helpers():
    assert normalize_title("Werkstudent Data Analyst (m/w/d)") == "werkstudent data analyst"
    assert normalize_company("CompuGroup Medical SE") == "compugroup medical"


def test_store_upsert_and_sample(tmp_path: Path):
    sample_file = tmp_path / "sample.json"
    items = generate_sample_dataset(sample_file, count=25)
    assert len(items) == 25

    store = JobStore(tmp_path / "test.db")
    postings = [JobPosting(**item) for item in items]
    inserted, updated = store.upsert_postings(postings)
    assert inserted == 25
    assert updated == 0
    assert store.count_postings() == 25

    # Re-upsert should update, not duplicate
    inserted2, updated2 = store.upsert_postings(postings[:5])
    assert inserted2 == 0
    assert updated2 == 5
    assert store.count_postings() == 25
