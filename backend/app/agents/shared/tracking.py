"""LLM call tracking: one ``llm_calls`` row per gateway call (cost + audit).

``TrackingGateway`` wraps any ``LlmClientProtocol`` (concrete ``LlmGateway`` in
production) and records model, provider, token usage, latency and status for
every call through the ``LlmCallSink``. Records are written through short-lived
transactions so a crashed run still leaves the calls it already made behind.
Nothing sensitive (prompts, keys) is ever recorded — only the error class text.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from app.agents.shared.base import LlmClientProtocol
from app.core.logging import log_extra
from app.core.pricing import compute_cost_usd
from app.core.tracing import SpanTimer, new_trace_id
from app.integrations.llm_gateway import LLMError, LLMResponse

logger = logging.getLogger(__name__)

_ERROR_MAX_CHARS = 500


@dataclass(frozen=True)
class LlmCallRecord:
    """One completed (or failed) LLM call, ready for the ``llm_calls`` table.

    ``cost_usd`` is computed from configured model pricing at tracking time;
    ``None`` means "price not configured", never zero-by-default. Trace/span
    ids let the UI walk a workflow trace down to this exact call.
    """

    provider: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    latency_ms: int
    status: str  # success | error
    error: str | None = None
    cost_usd: float | None = None
    trace_id: str | None = None
    span_id: str | None = None
    parent_span_id: str | None = None

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens


class LlmCallSink(Protocol):
    async def record(self, record: LlmCallRecord) -> None: ...


class BudgetExceededError(LLMError):
    """The workflow's token budget is exhausted (gateway-enforced cap).

    Raised AFTER the offending call is recorded, so accounting stays complete.
    The runner fails the workflow with a report — never silently.
    """

    def __init__(self, used: int, cap: int) -> None:
        super().__init__(f"workflow token budget exceeded: {used} tokens used, cap {cap}")
        self.used = used
        self.cap = cap


@dataclass
class BudgetTracker:
    """Mutable per-workflow token counter shared by every TrackingGateway of
    one run (Project Manager + all task agents charge the same cap)."""

    cap: int
    used: int = 0

    def charge(self, total_tokens: int) -> None:
        self.used += total_tokens
        if self.used > self.cap:
            raise BudgetExceededError(self.used, self.cap)


class TrackingGateway:
    """Pass-through LLM client that records every call to a sink.

    Records are also kept in ``calls`` so the caller can aggregate usage
    without re-reading the database. With a ``budget`` tracker set, the shared
    per-workflow token total is charged after every successful call and
    ``BudgetExceededError`` aborts the run at the gateway boundary.
    """

    def __init__(
        self,
        gateway: LlmClientProtocol,
        sink: LlmCallSink,
        budget: BudgetTracker | None = None,
        *,
        trace_id: str | None = None,
        parent_span_id: str | None = None,
    ) -> None:
        self._gateway = gateway
        self._sink = sink
        self._budget = budget
        self._trace_id = trace_id or new_trace_id()
        self._parent_span_id = parent_span_id
        self.calls: list[LlmCallRecord] = []
        self.provider = gateway.provider
        self.default_model = gateway.default_model

    async def complete(
        self,
        messages: Sequence[Mapping[str, str]],
        *,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        json_mode: bool = False,
    ) -> LLMResponse:
        started = time.perf_counter()
        span_fields: dict[str, object] = {
            "model": model or self.default_model,
            "provider": self.provider,
        }
        with SpanTimer(
            "llm.complete",
            trace_id=self._trace_id,
            parent_span_id=self._parent_span_id,
            attributes=span_fields,
        ) as span:
            try:
                response = await self._gateway.complete(
                    messages,
                    model=model,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    json_mode=json_mode,
                )
            except LLMError as exc:
                span.attributes["status"] = "error"
                await self._record(
                    model or self.default_model,
                    prompt_tokens=0,
                    completion_tokens=0,
                    latency_ms=self._elapsed_ms(started),
                    status="error",
                    error=str(exc)[:_ERROR_MAX_CHARS],
                    span_id=span.span_id,
                )
                raise
            used_model = response.model or model or self.default_model
            span.attributes.update(
                {
                    "status": "success",
                    "model": used_model,
                    "prompt_tokens": response.prompt_tokens,
                    "completion_tokens": response.completion_tokens,
                }
            )
            await self._record(
                used_model,
                prompt_tokens=response.prompt_tokens,
                completion_tokens=response.completion_tokens,
                latency_ms=self._elapsed_ms(started),
                status="success",
                error=None,
                span_id=span.span_id,
            )
            if self._budget is not None:
                self._budget.charge(response.prompt_tokens + response.completion_tokens)
            return response

    @staticmethod
    def _elapsed_ms(started: float) -> int:
        return int((time.perf_counter() - started) * 1000)

    async def _record(
        self,
        model: str,
        *,
        prompt_tokens: int,
        completion_tokens: int,
        latency_ms: int,
        status: str,
        error: str | None = None,
        span_id: str | None = None,
    ) -> None:
        record = LlmCallRecord(
            provider=self.provider,
            model=model,
            trace_id=self._trace_id,
            parent_span_id=self._parent_span_id,
            cost_usd=compute_cost_usd(model, prompt_tokens, completion_tokens),
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            latency_ms=latency_ms,
            status=status,
            error=error,
            span_id=span_id,
        )
        self.calls.append(record)
        try:
            await self._sink.record(record)
        except Exception:
            # Tracking must never take the agent run down; ops can see the gap.
            logger.exception("llm call tracking failed", extra=log_extra(agent_model=model))


class BufferedLlmCallSink:
    """In-memory sink for tests and dry runs."""

    def __init__(self) -> None:
        self.records: list[LlmCallRecord] = []

    async def record(self, record: LlmCallRecord) -> None:
        self.records.append(record)
