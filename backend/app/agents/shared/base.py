"""Base agent: shared LLM access for every agent package.

Agents receive an LLM client — never build one — so the gateway stays the only
place that knows about providers (REPO_STRUCTURE + ARCHITECTURE boundary rules).
``complete_structured()`` is the one helper all structured nodes share: it makes
a JSON-mode call and validates the output against a Pydantic schema, retrying
once with the validation error fed back before giving up.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any, ClassVar, Protocol, Self, TypeVar

from pydantic import BaseModel, ValidationError

from app.agents.shared.errors import AgentOutputError
from app.agents.shared.tasks import TaskContext, TaskOutcome
from app.core.logging import log_extra
from app.integrations.llm_gateway import LLMResponse

if TYPE_CHECKING:
    from app.agents.orchestrator.scheduler import TaskView

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

RETRY_INSTRUCTION = (
    "Your previous response was not valid JSON for the required schema "
    "({error}). Respond again with ONLY a single JSON object that matches the "
    "requested keys exactly. No prose, no markdown fences."
)


class LlmClientProtocol(Protocol):
    """What agents are allowed to rely on. ``LlmGateway`` and the tracking
    wrapper both satisfy this; agents never see a concrete provider client."""

    provider: str
    default_model: str

    async def complete(
        self,
        messages: Sequence[Mapping[str, str]],
        *,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        json_mode: bool = False,
    ) -> LLMResponse: ...


class BaseAgent:
    """Common agent plumbing. Subclasses set ``name`` and build their graph.

    Specialists additionally implement :meth:`execute_task` — the seam the
    orchestrator dispatches through (``TaskOutcome``/``TaskContext`` in
    ``shared.tasks``); agents that are only driven directly (e.g. the Project
    Manager) leave the default raise in place."""

    name: ClassVar[str]

    def __init__(
        self,
        gateway: LlmClientProtocol,
        *,
        model: str | None = None,
        temperature: float = 0.2,
    ) -> None:
        self.gateway = gateway
        self.model = model or gateway.default_model
        self.temperature = temperature

    async def execute_task(self, task: TaskView, context: TaskContext) -> TaskOutcome:
        """Run one task attempt and return its structured outcome.

        Default: raise — only specialists may be dispatched by the
        orchestrator, and dispatch must fail loudly against an agent that
        does not implement the contract."""
        raise NotImplementedError(f"{type(self).__name__} does not implement execute_task")

    def with_tracking(self, tracking: LlmClientProtocol) -> Self:
        """Rebuild this agent around ``tracking`` (same model/temperature).

        The orchestrator wraps each agent's gateway in a TrackingGateway per
        attempt; agents never construct tracking themselves. Agents with
        extra injected dependencies preserve them via ``_extra_init_kwargs``.
        """
        return type(self)(
            tracking, model=self.model, temperature=self.temperature,
            **self._extra_init_kwargs(),
        )

    def _extra_init_kwargs(self) -> dict[str, Any]:
        """Constructor kwargs subclasses must carry through a rebuild."""
        return {}

    async def complete_structured(
        self,
        *,
        node: str,
        system: str,
        user: str,
        schema: type[T],
        max_tokens: int,
    ) -> T:
        """One JSON-mode LLM call validated against ``schema`` (one retry)."""
        messages: list[dict[str, str]] = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]
        response = await self._call(messages, max_tokens)
        try:
            return _validate_output(node, schema, response.content)
        except AgentOutputError as first_error:
            logger.warning(
                "agent output validation failed; retrying once",
                extra=log_extra(agent=self.name, node=node, error=str(first_error)),
            )
            retry_messages = [
                *messages,
                {"role": "assistant", "content": response.content},
                {"role": "user", "content": RETRY_INSTRUCTION.format(error=first_error)},
            ]
            retry_response = await self._call(retry_messages, max_tokens)
            try:
                return _validate_output(node, schema, retry_response.content)
            except AgentOutputError:
                raise first_error from None

    async def _call(self, messages: list[dict[str, str]], max_tokens: int) -> LLMResponse:
        return await self.gateway.complete(
            messages,
            model=self.model,
            temperature=self.temperature,
            max_tokens=max_tokens,
            json_mode=True,
        )


def _validate_output[T: BaseModel](node: str, schema: type[T], content: str) -> T:
    """Parse and validate one LLM response against the node schema."""
    try:
        payload = _extract_json(content)
    except (json.JSONDecodeError, TypeError) as exc:
        raise AgentOutputError(node, f"not valid JSON: {exc}") from exc
    try:
        return schema.model_validate(payload)
    except ValidationError as exc:
        raise AgentOutputError(node, str(exc)) from exc


def _extract_json(content: str) -> Any:
    """Parse the JSON object, tolerating a single markdown fence wrapper."""
    text = content.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1]
        if text.rstrip().endswith("```"):
            text = text.rstrip()[:-3]
    return json.loads(text)
