"""Lightweight observability context: deterministic trace ids + span export.

The UI needs one stable identifier that ties every step of a workflow together
(planning LLM calls, task LLM calls, tool calls, audit rows). We derive it from
the workflow id with ``uuid5`` so a worker restart, a resume, or a re-export
always produces the same trace id without extra tables or coordination.

Export is deliberately dependency-free and best-effort:

- OTLP/JSON (``OTEL_EXPORTER_OTLP_ENDPOINT``) is posted as one resource span.
- Langfuse ingestion (``LANGFUSE_PUBLIC_KEY``/``LANGFUSE_SECRET_KEY``) receives
  a trace/span pair.
- With neither configured nothing is sent; DB correlation still works.

No prompt content or secrets are exported — only model, token counts, timing and
status attributes.
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.core.config import get_settings
from app.core.logging import log_extra

logger = logging.getLogger(__name__)

_TRACE_NAMESPACE = uuid.UUID("6f9619ff-8b86-d011-b42d-00c04fc964ff")
MAX_ATTR_CHARS = 500


def trace_id_for_workflow(workflow_id: uuid.UUID | str) -> str:
    """Deterministic 32-hex-character trace id for one workflow."""
    return uuid.uuid5(_TRACE_NAMESPACE, f"workflow:{workflow_id}").hex


def new_trace_id() -> str:
    """Random trace id for work that is not attached to a workflow."""
    return uuid.uuid4().hex


def new_span_id() -> str:
    """16-hex-character span id (OTLP-compatible)."""
    return uuid.uuid4().hex[:16]


@dataclass
class Span:
    """One completed unit of work, ready for export/UI display."""

    name: str
    trace_id: str
    span_id: str
    started_ns: int
    ended_ns: int
    parent_span_id: str | None = None
    attributes: dict[str, Any] = field(default_factory=dict)

    @property
    def duration_ms(self) -> int:
        return max(0, (self.ended_ns - self.started_ns) // 1_000_000)

    def public_attributes(self) -> dict[str, Any]:
        """Bounded scalar attributes safe to export/display."""
        bounded: dict[str, Any] = {}
        for key, value in self.attributes.items():
            if isinstance(value, (str, int, float, bool)) or value is None:
                bounded[key] = str(value)[:MAX_ATTR_CHARS] if isinstance(value, str) else value
            else:
                bounded[key] = str(value)[:MAX_ATTR_CHARS]
        return bounded


class SpanTimer:
    """Context manager that records and exports one span (best-effort)."""

    def __init__(
        self,
        name: str,
        *,
        trace_id: str,
        parent_span_id: str | None = None,
        attributes: dict[str, Any] | None = None,
    ) -> None:
        self.span = Span(
            name=name,
            trace_id=trace_id,
            span_id=new_span_id(),
            parent_span_id=parent_span_id,
            started_ns=time.time_ns(),
            ended_ns=0,
            attributes=dict(attributes or {}),
        )

    def __enter__(self) -> Span:
        return self.span

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.span.ended_ns = time.time_ns()
        if exc is not None:
            self.span.attributes["error"] = type(exc).__name__
        export_span(self.span)


def export_span(span: Span) -> None:
    """Schedule best-effort export; never raises into the caller."""
    settings = get_settings()
    otlp = bool(settings.otel_traces_enabled and settings.otel_exporter_otlp_endpoint)
    langfuse = bool(settings.langfuse_public_key and settings.langfuse_secret_key)
    if not otlp and not langfuse:
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    loop.create_task(_export(span, otlp=otlp, langfuse=langfuse))


async def _export(span: Span, *, otlp: bool, langfuse: bool) -> None:
    if otlp:
        try:
            await _post_otlp(span)
        except Exception as exc:  # noqa: BLE001  # observability never breaks work
            logger.debug("OTLP span export failed", extra=log_extra(error=str(exc)))
    if langfuse:
        try:
            await _post_langfuse(span)
        except Exception as exc:  # noqa: BLE001
            logger.debug("Langfuse span export failed", extra=log_extra(error=str(exc)))


def _attribute(key: str, value: Any) -> dict[str, Any]:
    if isinstance(value, bool):
        return {"key": key, "value": {"boolValue": value}}
    if isinstance(value, int):
        return {"key": key, "value": {"intValue": str(value)}}
    if isinstance(value, float):
        return {"key": key, "value": {"doubleValue": value}}
    return {"key": key, "value": {"stringValue": str(value)}}


def _otlp_payload(span: Span) -> dict[str, Any]:
    settings = get_settings()
    return {
        "resourceSpans": [
            {
                "resource": {
                    "attributes": [
                        _attribute("service.name", settings.otel_service_name),
                    ]
                },
                "scopeSpans": [
                    {
                        "scope": {"name": "ai-workforce-platform", "version": "1"},
                        "spans": [
                            {
                                "traceId": span.trace_id,
                                "spanId": span.span_id,
                                "parentSpanId": span.parent_span_id or "",
                                "name": span.name,
                                "kind": 1,
                                "startTimeUnixNano": str(span.started_ns),
                                "endTimeUnixNano": str(span.ended_ns),
                                "attributes": [
                                    _attribute(key, value)
                                    for key, value in span.public_attributes().items()
                                ],
                            }
                        ],
                    }
                ],
            }
        ]
    }


async def _post_otlp(span: Span) -> None:
    settings = get_settings()
    endpoint = (settings.otel_exporter_otlp_endpoint or "").rstrip("/")
    if not endpoint:
        return
    url = endpoint if endpoint.endswith("/v1/traces") else f"{endpoint}/v1/traces"
    async with httpx.AsyncClient(timeout=5.0) as client:
        await client.post(url, json=_otlp_payload(span))


async def _post_langfuse(span: Span) -> None:
    settings = get_settings()
    if settings.langfuse_secret_key is None:
        return
    auth = (settings.langfuse_public_key or "", settings.langfuse_secret_key.get_secret_value())
    timestamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(span.ended_ns / 1e9))
    started = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(span.started_ns / 1e9))
    events = [
        {
            "id": f"trace-{span.trace_id}",
            "type": "trace-create",
            "timestamp": timestamp,
            "body": {
                "id": span.trace_id,
                "name": "workflow",
                "metadata": {"service": settings.otel_service_name},
            },
        },
        {
            "id": f"span-{span.span_id}",
            "type": "span-create",
            "timestamp": timestamp,
            "body": {
                "id": span.span_id,
                "traceId": span.trace_id,
                "parentObservationId": span.parent_span_id,
                "name": span.name,
                "startTime": started,
                "endTime": timestamp,
                "metadata": span.public_attributes(),
            },
        },
    ]
    url = settings.langfuse_host.rstrip("/") + "/api/public/ingestion"
    async with httpx.AsyncClient(timeout=5.0, auth=auth) as client:
        await client.post(url, json={"batch": events})
