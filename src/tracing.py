"""Per-posting latency and token-cost spans.

Local path writes JSONL. If Langfuse keys or OTEL_EXPORTER_OTLP_ENDPOINT
are set, the same spans are exported over OTLP (Langfuse accepts that endpoint).
Extraction and ranking are deterministic, so token cost stays 0 unless a caller
records usage with record_usage().
"""
from __future__ import annotations

import base64
import json
import os
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

_READY = False


def _trace_path() -> Path:
    return Path(os.getenv("TRACE_PATH", "data/traces.jsonl"))


class _JsonlExporter:
    def export(self, spans) -> None:
        path = _trace_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            for span in spans:
                attrs = dict(getattr(span, "attributes", {}) or {})
                start = getattr(span, "start_time", None)
                end = getattr(span, "end_time", None)
                latency_ms = None
                if start and end:
                    latency_ms = round((end - start) / 1_000_000, 3)
                fh.write(
                    json.dumps(
                        {
                            "name": span.name,
                            "posting_id": attrs.get("posting.id"),
                            "latency_ms": latency_ms,
                            "input_tokens": attrs.get("gen_ai.usage.input_tokens", 0),
                            "output_tokens": attrs.get("gen_ai.usage.output_tokens", 0),
                            "cost_usd": attrs.get("cost.usd", 0),
                        }
                    )
                    + "\n"
                )

    def shutdown(self) -> None:
        return None

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        return True


def setup_tracing() -> None:
    global _READY
    if _READY:
        return
    from opentelemetry import trace
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor

    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(_JsonlExporter()))

    endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip()
    headers: dict[str, str] = {}
    public = os.getenv("LANGFUSE_PUBLIC_KEY", "").strip()
    secret = os.getenv("LANGFUSE_SECRET_KEY", "").strip()
    if public and secret:
        host = os.getenv("LANGFUSE_HOST", "https://cloud.langfuse.com").rstrip("/")
        endpoint = endpoint or f"{host}/api/public/otel/v1/traces"
        token = base64.b64encode(f"{public}:{secret}".encode()).decode()
        headers["Authorization"] = f"Basic {token}"
    if endpoint:
        try:
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
            from opentelemetry.sdk.trace.export import BatchSpanProcessor

            provider.add_span_processor(
                BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint, headers=headers or None))
            )
        except Exception:
            pass

    trace.set_tracer_provider(provider)
    _READY = True


def record_usage(span, input_tokens: int = 0, output_tokens: int = 0, cost_usd: float = 0.0) -> None:
    span.set_attribute("gen_ai.usage.input_tokens", int(input_tokens))
    span.set_attribute("gen_ai.usage.output_tokens", int(output_tokens))
    span.set_attribute("cost.usd", float(cost_usd))


@contextmanager
def trace_posting(posting_id: str) -> Iterator:
    setup_tracing()
    from opentelemetry import trace

    tracer = trace.get_tracer("job-radar")
    started = time.perf_counter()
    with tracer.start_as_current_span("posting.pipeline") as span:
        span.set_attribute("posting.id", posting_id)
        record_usage(span, 0, 0, 0.0)
        try:
            yield span
        finally:
            span.set_attribute("latency.ms", round((time.perf_counter() - started) * 1000, 3))
