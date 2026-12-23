import os

import pytest

os.environ.setdefault("WORKFLOW_DB", "data/workflow-test.db")
os.environ.setdefault("TRACE_PATH", "data/traces-test.jsonl")


def test_clean_posting_completes_without_review():
    pytest.importorskip("langgraph")
    from src.agent_workflow import start_run

    result = start_run(
        {
            "job_id": "ok-1",
            "title": "Junior Data Analyst",
            "company": "Acme",
            "city": "Berlin",
            "description_text": "Junior data analyst role. Required: Python and SQL. English only.",
        },
        ["data analyst"],
        "Berlin",
    )
    assert result["status"] == "completed"
    assert "Python" in result["extracted"]["skills_required"]
    assert result["human_decision"] == "auto"


def test_short_posting_pauses_then_resumes():
    pytest.importorskip("langgraph")
    from src.agent_workflow import resume_run, start_run

    result = start_run(
        {
            "job_id": "edge-1",
            "title": "Analyst",
            "company": "",
            "description_text": "SQL role",
        },
        ["sql"],
        "",
    )
    assert result["status"] == "needs_review"
    assert "short_description" in result["edge_reasons"]
    done = resume_run(result["run_id"], {"decision": "approve"})
    assert done["status"] == "completed"
    assert done["human_decision"] == "approve"
