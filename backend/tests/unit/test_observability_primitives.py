"""Phase 4 observability primitives: pricing, deterministic trace ids, spans,
and the tracking gateway that links them to persisted call records."""

from __future__ import annotations

import uuid
from typing import Any

import pytest

from app.agents.shared.tracking import TrackingGateway
from app.core import tracing
from app.core.config import get_settings
from app.core.pricing import compute_cost_usd, price_for_model
from app.core.tracing import Span, SpanTimer, trace_id_for_workflow
from app.integrations.llm_gateway import LLMResponse

pytestmark = pytest.mark.unit

PRICING = {"openai/gpt-oss-120b": {"input": 0.15, "output": 0.60}}


class TestPricing:
    def test_computes_cost_per_million_tokens(self) -> None:
        # 1,000,000 input at 0.15 + 500,000 output at 0.60 = 0.45
        assert compute_cost_usd(
            "openai/gpt-oss-120b", 1_000_000, 500_000, pricing=PRICING
        ) == pytest.approx(0.45)

    def test_matches_provider_prefixed_model_names(self) -> None:
        assert price_for_model("groq/openai/gpt-oss-120b", PRICING) == (0.15, 0.60)
        assert price_for_model("openai/gpt-oss-120b", PRICING) == (0.15, 0.60)

    def test_unknown_model_has_no_invented_price(self) -> None:
        assert price_for_model("unknown/model", PRICING) is None
        assert compute_cost_usd("unknown/model", 1_000, 1_000, pricing=PRICING) is None

    @pytest.mark.parametrize(
        "entry",
        [
            {"input": -1, "output": 1},
            {"input": True, "output": 1},
            {"input": "0.15", "output": 0.6},
            {"input": 0.15},
        ],
    )
    def test_invalid_price_entries_are_ignored(self, entry: dict[str, Any]) -> None:
        assert price_for_model("m", {"m": entry}) is None

    def test_negative_token_counts_are_clamped(self) -> None:
        assert compute_cost_usd(
            "openai/gpt-oss-120b", -100, 0, pricing=PRICING
        ) == 0.0


class TestTraceIds:
    def test_workflow_trace_id_is_deterministic(self) -> None:
        workflow_id = uuid.uuid4()
        first = trace_id_for_workflow(workflow_id)
        assert first == trace_id_for_workflow(str(workflow_id))
        assert len(first) == 32
        int(first, 16)  # valid hex
        assert trace_id_for_workflow(uuid.uuid4()) != first

    def test_span_bounds_attributes_and_measures_duration(self) -> None:
        span = Span(
            name="llm.complete",
            trace_id=trace_id_for_workflow(uuid.uuid4()),
            span_id=tracing.new_span_id(),
            started_ns=1_000_000,
            ended_ns=6_000_000,
            attributes={"long": "x" * (tracing.MAX_ATTR_CHARS + 50), "ok": True},
        )
        assert span.duration_ms == 5
        public = span.public_attributes()
        assert public["ok"] is True
        assert len(public["long"]) == tracing.MAX_ATTR_CHARS

    def test_span_timer_records_errors(self) -> None:
        with pytest.raises(RuntimeError):
            with SpanTimer("work", trace_id=tracing.new_trace_id()) as span:
                raise RuntimeError("boom")
        assert span.attributes["error"] == "RuntimeError"
        assert span.ended_ns >= span.started_ns

    def test_export_is_a_noop_without_exporters(self, monkeypatch: pytest.MonkeyPatch) -> None:
        settings = get_settings()
        monkeypatch.setattr(settings, "otel_traces_enabled", False)
        monkeypatch.setattr(settings, "otel_exporter_otlp_endpoint", None)
        monkeypatch.setattr(settings, "langfuse_public_key", None)
        monkeypatch.setattr(settings, "langfuse_secret_key", None)
        span = Span(
            name="work",
            trace_id=tracing.new_trace_id(),
            span_id=tracing.new_span_id(),
            started_ns=1,
            ended_ns=2,
        )
        tracing.export_span(span)  # must not raise or schedule anything

    def test_otlp_payload_uses_hex_ids_and_resource_name(self) -> None:
        span = Span(
            name="llm.complete",
            trace_id=tracing.new_trace_id(),
            span_id=tracing.new_span_id(),
            started_ns=1,
            ended_ns=2,
            attributes={"prompt_tokens": 10, "status": "success"},
        )
        payload = tracing._otlp_payload(span)
        resource_span = payload["resourceSpans"][0]
        otlp_span = resource_span["scopeSpans"][0]["spans"][0]
        assert otlp_span["traceId"] == span.trace_id
        assert otlp_span["spanId"] == span.span_id
        assert otlp_span["name"] == "llm.complete"
        assert {attribute["key"] for attribute in otlp_span["attributes"]} == {
            "prompt_tokens",
            "status",
        }
        assert resource_span["resource"]["attributes"][0]["key"] == "service.name"


class StubGateway:
    provider = "fake"
    default_model = "openai/gpt-oss-120b"

    async def complete(
        self,
        messages: Any,
        *,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        json_mode: bool = False,
    ) -> LLMResponse:
        return LLMResponse(
            content="ok",
            model=model or self.default_model,
            prompt_tokens=1_000_000,
            completion_tokens=500_000,
            total_tokens=1_500_000,
        )


class RecordingSink:
    def __init__(self) -> None:
        self.records: list[Any] = []

    async def record(self, record: Any) -> None:
        self.records.append(record)


async def test_tracking_gateway_links_cost_and_trace(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "llm_model_pricing", PRICING)
    sink = RecordingSink()
    trace_id = tracing.new_trace_id()
    gateway = TrackingGateway(StubGateway(), sink, trace_id=trace_id)

    await gateway.complete([{"role": "user", "content": "hi"}])

    record = sink.records[0]
    assert record.trace_id == trace_id
    assert record.cost_usd == pytest.approx(0.45)
    assert record.total_tokens == 1_500_000
    assert record.span_id is not None and len(record.span_id) == 16
    assert record.status == "success"


async def test_tracking_gateway_keeps_calls_when_sink_fails() -> None:
    class BrokenSink:
        async def record(self, record: Any) -> None:
            raise RuntimeError("database down")

    gateway = TrackingGateway(StubGateway(), BrokenSink())
    response = await gateway.complete([{"role": "user", "content": "hi"}])
    assert response.content == "ok"
    assert gateway.calls[0].status == "success"
