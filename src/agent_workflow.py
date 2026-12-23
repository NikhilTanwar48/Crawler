"""Extract → rank → pause when a posting is ambiguous.

Checkpoints live in SQLite so a review can resume after a process restart.
Token use is zero: both steps call the existing deterministic extractor and ranker.
"""
from __future__ import annotations

import os
import sqlite3
import uuid
from typing import Any, TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from src.extract import JobExtractor
from src.normalize import JobPosting
from src.rank import rank_postings
from src.tracing import trace_posting

class WFState(TypedDict, total=False):
    raw: dict
    query_terms: list
    location: str
    extracted_posting: dict
    edge_reasons: list
    extracted: dict
    score: float
    human_decision: str
    status: str


_EXTRACTOR: JobExtractor | None = None
_GRAPH = None
_SAVER = None


def edge_reasons(posting: JobPosting) -> list[str]:
    reasons: list[str] = []
    text = posting.description_text or ""
    blob = f"{posting.title} {text}".lower()
    if len(text) < 40:
        reasons.append("short_description")
    if not posting.skills_required and not posting.skills_nice:
        reasons.append("no_skills")
    if not (posting.company or "").strip():
        reasons.append("missing_company")
    if "junior" in blob and "senior" in blob:
        reasons.append("seniority_conflict")
    germanish = any(w in blob for w in (" und ", "wir ", "deutsch", "kenntnisse"))
    if len(text) > 80 and not posting.german_level and germanish:
        reasons.append("unknown_language_requirement")
    return reasons


def _extractor() -> JobExtractor:
    global _EXTRACTOR
    if _EXTRACTOR is None:
        _EXTRACTOR = JobExtractor(os.getenv("CONFIG_PATH", "config.yaml"))
    return _EXTRACTOR


def _snapshot(posting: JobPosting, score: float) -> dict[str, Any]:
    return {
        "job_id": posting.job_id,
        "title": posting.title,
        "company": posting.company,
        "city": posting.city,
        "employment_type": posting.employment_type,
        "german_level": posting.german_level,
        "english_ok": posting.english_ok,
        "role_family": posting.role_family,
        "skills_required": list(posting.skills_required),
        "skills_nice": list(posting.skills_nice),
        "relevance_score": score,
    }


def _posting_from_raw(raw: dict[str, Any]) -> JobPosting:
    return JobPosting(
        source=raw.get("source") or "api",
        job_id=str(raw.get("job_id") or uuid.uuid4()),
        title=raw.get("title") or "",
        company=raw.get("company") or "",
        city=raw.get("city") or "",
        location_raw=raw.get("location_raw") or raw.get("city") or "",
        description_text=raw.get("description_text") or "",
        posting_url=raw.get("posting_url") or "https://example.local/job",
        remote_flag=bool(raw.get("remote_flag") or False),
    )


def extract_node(state: WFState) -> dict:
    posting = _extractor().enrich_posting(_posting_from_raw(state["raw"]))
    return {
        "extracted_posting": posting.model_dump(),
        "edge_reasons": edge_reasons(posting),
    }


def rank_node(state: WFState) -> dict:
    posting = JobPosting.model_validate(state["extracted_posting"])
    ranked = rank_postings([posting], state.get("query_terms") or [], state.get("location") or "")
    score = ranked[0].relevance_score if ranked else 0.0
    posting.relevance_score = score
    return {"extracted": _snapshot(posting, score), "score": score}


def review_node(state: WFState) -> dict:
    if state.get("edge_reasons") and not state.get("human_decision"):
        decision = interrupt(
            {
                "job_id": state["extracted"]["job_id"],
                "edge_reasons": state["edge_reasons"],
                "extracted": state["extracted"],
            }
        )
        return _apply_decision(state, decision or {})
    return {"status": "completed", "human_decision": state.get("human_decision") or "auto"}


def _apply_decision(state: WFState, decision: dict) -> dict:
    kind = decision.get("decision") or "approve"
    extracted = dict(state["extracted"])
    score = state.get("score") or 0.0
    if kind == "reject":
        return {"human_decision": "reject", "status": "rejected", "score": 0.0, "extracted": {**extracted, "relevance_score": 0.0}}
    if kind == "override":
        for key in ("skills_required", "skills_nice", "employment_type", "german_level"):
            if decision.get(key) is not None:
                extracted[key] = decision[key]
        return {"human_decision": "override", "status": "completed", "extracted": extracted, "score": score}
    return {"human_decision": "approve", "status": "completed", "extracted": extracted, "score": score}


def _db_path() -> str:
    return os.getenv("WORKFLOW_DB", "data/workflow.db")


def get_graph():
    global _GRAPH, _SAVER
    if _GRAPH is None:
        path = _db_path()
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        conn = sqlite3.connect(path, check_same_thread=False)
        _SAVER = SqliteSaver(conn)
        if hasattr(_SAVER, "setup"):
            _SAVER.setup()
        graph = StateGraph(WFState)
        graph.add_node("extract", extract_node)
        graph.add_node("rank", rank_node)
        graph.add_node("review", review_node)
        graph.add_edge(START, "extract")
        graph.add_edge("extract", "rank")
        graph.add_edge("rank", "review")
        graph.add_edge("review", END)
        _GRAPH = graph.compile(checkpointer=_SAVER)
    return _GRAPH


def _config(run_id: str) -> dict:
    return {"configurable": {"thread_id": run_id}}


def _view(run_id: str, result: dict) -> dict:
    interrupt_payload = None
    pending = result.get("__interrupt__")
    if pending:
        first = pending[0]
        interrupt_payload = getattr(first, "value", first)
    status = "needs_review" if interrupt_payload else result.get("status") or "completed"
    return {
        "run_id": run_id,
        "status": status,
        "edge_reasons": result.get("edge_reasons") or [],
        "score": result.get("score"),
        "extracted": result.get("extracted"),
        "human_decision": result.get("human_decision"),
        "review": interrupt_payload,
    }


def start_run(raw: dict, query_terms: list[str], location: str = "") -> dict:
    run_id = str(uuid.uuid4())
    posting_id = str(raw.get("job_id") or run_id)
    with trace_posting(posting_id):
        result = get_graph().invoke(
            {"raw": raw, "query_terms": query_terms, "location": location},
            _config(run_id),
        )
    return _view(run_id, result)


def resume_run(run_id: str, decision: dict) -> dict:
    with trace_posting(run_id):
        result = get_graph().invoke(Command(resume=decision), _config(run_id))
    return _view(run_id, result)


def get_run(run_id: str) -> dict:
    snapshot = get_graph().get_state(_config(run_id))
    values = dict(snapshot.values or {})
    if snapshot.tasks and any(getattr(t, "interrupts", None) for t in snapshot.tasks):
        values["__interrupt__"] = snapshot.tasks[0].interrupts
        values["status"] = "needs_review"
    return _view(run_id, values)
