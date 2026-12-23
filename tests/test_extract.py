from src.extract import JobExtractor
from src.normalize import JobPosting


def test_skill_extraction_and_split():
    ext = JobExtractor("config.yaml")
    text = (
        "Anforderungen: Python, SQL, PowerBI und Git. "
        "Wünschenswert: Docker, Kubernetes und LangChain."
    )
    req, nice = ext.extract_skills(text)
    assert "Python" in req
    assert "SQL" in req
    assert "Power BI" in req
    assert "Git" in req
    assert "Docker" in nice
    assert "Kubernetes" in nice
    assert "LangChain" in nice


def test_german_level_detection():
    ext = JobExtractor("config.yaml")
    lvl1, ok1 = ext.extract_german_level("Working language is English. No German required.")
    assert lvl1 == "none / English OK"
    assert ok1 is True

    lvl2, ok2 = ext.extract_german_level("Fließend Deutsch (C1) erforderlich.")
    assert lvl2 == "fluent (C1+)"
    assert ok2 is False

    lvl3, ok3 = ext.extract_german_level("Gute Deutschkenntnisse (B2) in Wort und Schrift.")
    assert lvl3 == "business (B2)"
    assert ok3 is False


def test_enrich_posting():
    ext = JobExtractor("config.yaml")
    p = JobPosting(
        source="linkedin",
        job_id="1",
        title="Werkstudent Data Analyst (m/w/d)",
        company="TestCo",
        description_text="Requirements: Python, SQL, Pandas. Nice to have: Tableau. English-speaking team.",
        posting_url="https://example.com/1",
    )
    enriched = ext.enrich_posting(p)
    assert enriched.employment_type == "Werkstudent"
    assert enriched.role_family == "Data Analyst"
    assert enriched.english_ok is True
    assert "Python" in enriched.skills_required
    assert "Tableau" in enriched.skills_nice
