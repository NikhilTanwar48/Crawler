from __future__ import annotations

from typing import Literal, Optional

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from src.agent_workflow import get_run, resume_run, start_run

app = FastAPI(title="Job Market Radar", version="1.0.0")


class PostingIn(BaseModel):
    job_id: str
    title: str
    company: str = ""
    city: str = ""
    description_text: str = ""
    posting_url: str = "https://example.local/job"
    source: str = "api"


class RunRequest(BaseModel):
    posting: PostingIn
    query_terms: list[str] = Field(default_factory=list)
    location: str = ""


class ResumeRequest(BaseModel):
    decision: Literal["approve", "reject", "override"]
    skills_required: Optional[list[str]] = None
    skills_nice: Optional[list[str]] = None
    employment_type: Optional[str] = None
    german_level: Optional[str] = None


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/v1/runs")
def create_run(body: RunRequest) -> dict:
    return start_run(body.posting.model_dump(), body.query_terms, body.location)


@app.get("/v1/runs/{run_id}")
def read_run(run_id: str) -> dict:
    try:
        return get_run(run_id)
    except Exception as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/v1/runs/{run_id}/resume")
def resume(run_id: str, body: ResumeRequest) -> dict:
    try:
        return resume_run(run_id, body.model_dump(exclude_none=True))
    except Exception as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
