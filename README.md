# Job Market Radar

A search-first job discovery and market-demand analytics app for Germany (LinkedIn, StepStone, Xing, Bundesagentur für Arbeit, and company career pages via Google/ATS).

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Add your APIFY_TOKEN to .env for paid live fetching
```

## API service

FastAPI wraps the same extractor and ranker. Ambiguous postings pause for review (`needs_review`) and resume with approve, reject, or override. Spans record latency and token cost per posting (cost stays 0 on this path). Set `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` to export those spans to Langfuse, or set `OTEL_EXPORTER_OTLP_ENDPOINT`.

```bash
pip install -r requirements-api.txt
uvicorn api.main:app --port 8000
```

Railway uses the repo `Dockerfile` (`railway.toml`, health check `/health`). Keep `data/` on a volume so review state survives restarts.

Offline eval (`evals/labeled_postings.jsonl`, 55 rows) runs in GitHub Actions and fails the check if skill F1, employment accuracy, German-level accuracy, or ranking order drops under `evals/thresholds.json`.

## Run the App

The app ships with a 200-posting sample dataset in `data/sample/sample_postings.json` so you can explore all source lanes, job cards, and the Market Demand tab without spending any Apify credits:

```bash
streamlit run app.py
```

## Run Tests

```bash
pytest -v
```

## How to Stay in the Free Tier
- **Local cache first**: searches query SQLite (`data/jobs.db`) first at $0.00.
- **Free live sources**: Bundesagentur für Arbeit API and Greenhouse/Lever JSON endpoints are completely free.
- **Budget Guard**: `MAX_BUDGET_USD=3.00` and `MAX_ITEMS=50` are enforced before every paid Apify call, with a live remaining-budget meter on the main page and sidebar.
