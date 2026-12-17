"""Agent-level exceptions, distinct from provider-level ``LLMError``s.

Layering: provider problems surface as ``app.integrations.llm_gateway.LLMError``
subclasses; agent problems (unusable LLM output, graph failures) surface as
these. The API maps both to HTTP responses.
"""

from __future__ import annotations


class AgentError(Exception):
    """Base class for agent execution failures."""


class AgentConfigurationError(AgentError):
    """Required agents are unavailable because runtime configuration is incomplete."""


class AgentOutputError(AgentError):
    """The LLM output could not be parsed/validated against the node schema,
    even after the structured-output retry."""

    def __init__(self, node: str, detail: str) -> None:
        super().__init__(f"node '{node}' produced invalid output: {detail}")
        self.node = node


class AgentExecutionError(AgentError):
    """The agent graph failed for a non-provider reason."""
