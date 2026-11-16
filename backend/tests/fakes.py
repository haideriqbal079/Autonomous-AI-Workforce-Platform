"""Test doubles shared across unit and integration tests."""

import json
from typing import Any

from app.integrations.llm_gateway import LLMResponse


def research_responses() -> dict[str, dict[str, Any]]:
    """Schema-valid canned output per research node (dispatched via the
    prompts' ``Node: <name>`` marker)."""
    return {
        "understand": {
            "restated_goal": "Assess the pilot.",
            "scope": "Scope in and out.",
            "key_questions": ["What did the pilot show?"],
            "assumptions": ["Pilot data is representative."],
            "supplied_inputs": ["user-brief", "metrics-export"],
        },
        "plan": {
            "strategy": "Analyze supplied evidence.",
            "steps": [
                {
                    "title": "Review brief",
                    "purpose": "Ground claims",
                    "method": "supplied_context_analysis",
                }
            ],
            "planned_queries": ["What does the brief claim?"],
            "tool_support": "none_available",
        },
        "analyze": {
            "findings": [
                {
                    "claim": "The pilot hit its adoption target.",
                    "basis": "supplied_context",
                    "source_ref": "user-brief",
                    "confidence": "high",
                },
                {
                    "claim": "Costs likely decline at scale.",
                    "basis": "model_analysis",
                    "source_ref": None,
                    "confidence": "medium",
                },
            ],
            "gaps": ["No external benchmarks available."],
            "limitations": ["No external verification possible."],
        },
        "synthesize": {
            "synthesis": "Evidence supports the adoption claim; cost claims are weaker.",
            "gaps": ["External benchmarks missing."],
            "limitations": ["No external verification possible."],
        },
        "report": {
            "title": "Pilot assessment",
            "summary": "The pilot met adoption targets; cost conclusions are tentative.",
            "methodology_notes": "Supplied-context analysis with model reasoning; no tools.",
            "limitations": ["No external verification possible."],
            # Sabotage attempt: the model must NOT control the source list.
            "sources": ["https://fabricated.example.com"],
        },
    }


class FakeResearchGateway:
    """Records per-node calls and returns canned schema-valid JSON.

    ``fail_after`` simulates a worker crash: after N successful calls, the
    next call raises — used to prove checkpoint resume (nodes already done
    are not re-executed).
    """

    provider = "fake"
    default_model = "fake-model"

    def __init__(
        self,
        payload: dict[str, dict[str, Any]] | None = None,
        *,
        fail_after: int | None = None,
    ) -> None:
        self._payload = payload if payload is not None else research_responses()
        self._fail_after = fail_after
        self.calls: list[str] = []
        self.max_tokens: dict[str, int] = {}

    async def complete(
        self,
        messages: Any,
        *,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        json_mode: bool = False,
    ) -> LLMResponse:
        user = messages[-1]["content"]
        node = user.rsplit("Node: ", 1)[1].strip()
        if self._fail_after is not None and len(self.calls) >= self._fail_after:
            raise RuntimeError(f"simulated crash at node {node}")
        self.calls.append(node)
        self.max_tokens[node] = max_tokens or 0
        return LLMResponse(
            content=json.dumps(self._payload[node]), model=model or self.default_model
        )
