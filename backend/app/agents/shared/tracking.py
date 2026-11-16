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
from app.integrations.llm_gateway import LLMError, LLMResponse

logger = logging.getLogger(__name__)

_ERROR_MAX_CHARS = 500


@dataclass(frozen=True)
class LlmCallRecord:
    """One completed (or failed) LLM call, ready for the ``llm_calls`` table."""

    provider: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    latency_ms: int
    status: str  # success | error
    error: str | None = None

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens


class LlmCallSink(Protocol):
    async def record(self, record: LlmCallRecord) -> None: ...


class TrackingGateway:
    """Pass-through LLM client that records every call to a sink.

    Records are also kept in ``calls`` so the caller can aggregate usage
    without re-reading the database.
    """

    def __init__(self, gateway: LlmClientProtocol, sink: LlmCallSink) -> None:
        self._gateway = gateway
        self._sink = sink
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
        try:
            response = await self._gateway.complete(
                messages,
                model=model,
                temperature=temperature,
                max_tokens=max_tokens,
                json_mode=json_mode,
            )
        except LLMError as exc:
            await self._record(
                model or self.default_model,
                prompt_tokens=0,
                completion_tokens=0,
                latency_ms=self._elapsed_ms(started),
                status="error",
                error=str(exc)[:_ERROR_MAX_CHARS],
            )
            raise
        await self._record(
            response.model or model or self.default_model,
            prompt_tokens=response.prompt_tokens,
            completion_tokens=response.completion_tokens,
            latency_ms=self._elapsed_ms(started),
            status="success",
            error=None,
        )
        return response

    @staticmethod
    def _elapsed_ms(started: float) -> int:
        return int((time.perf_counter() - started) * 1000)

    async def _record(self, model: str, **fields: object) -> None:
        record = LlmCallRecord(provider=self.provider, model=model, **fields)  # type: ignore[arg-type]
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
