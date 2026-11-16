"""Project Manager agent: planning behind the shared agent contract."""

from __future__ import annotations

from app.agents.project_manager.graph import ProjectManagerAgent, build_plan_graph
from app.agents.shared.base import LlmClientProtocol

__all__ = ["ProjectManagerAgent", "build_plan_graph"]


def build_project_manager(
    model: str | None = None, gateway: LlmClientProtocol | None = None
) -> ProjectManagerAgent:
    """Registry builder: receives the per-agent model and the shared gateway.

    ``gateway`` comes from the registry (application lifespan); tests may pass
    a fake directly.
    """
    if gateway is None:
        from app.integrations.llm_gateway import get_llm_gateway

        gateway = get_llm_gateway()
    return ProjectManagerAgent(gateway, model=model)
