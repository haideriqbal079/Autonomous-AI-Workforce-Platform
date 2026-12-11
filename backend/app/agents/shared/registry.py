"""Agent registry: application-lifetime agent instances, built once in lifespan.

Per-agent model selection is configuration, not code (ARCHITECTURE.md): each
agent's model defaults to the provider default and can be overridden by its
``<agent>_model`` settings field (e.g. env ``SOFTWARE_ENGINEER_MODEL``).
Adding an agent = adding a build function + a model-field mapping entry.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from app.agents.shared.base import BaseAgent
from app.core.config import Settings, get_settings
from app.core.logging import log_extra
from app.integrations.llm_gateway import LLMConfigurationError, LlmGateway, get_llm_gateway

logger = logging.getLogger(__name__)

# agent name -> Settings field holding its optional model override.
AGENT_MODEL_FIELDS: dict[str, str] = {
    "project_manager": "project_manager_model",
    "research_analyst": "research_analyst_model",
    "software_engineer": "software_engineer_model",
    "data_analyst": "data_analyst_model",
    "code_reviewer": "code_reviewer_model",
    "qa_engineer": "qa_engineer_model",
}


class UnknownAgentError(KeyError):
    pass


class AgentRegistry:
    def __init__(self, agents: dict[str, BaseAgent]) -> None:
        self._agents = agents

    def get(self, name: str) -> BaseAgent:
        try:
            return self._agents[name]
        except KeyError:
            raise UnknownAgentError(name) from None

    def names(self) -> list[str]:
        return sorted(self._agents)


def _agent_model(settings: Settings, agent: str, default_model: str) -> str:
    field_name = AGENT_MODEL_FIELDS.get(agent)
    override: str | None = getattr(settings, field_name, None) if field_name else None
    return override or default_model


def build_registry(
    settings: Settings,
    gateway: LlmGateway,
    builders: dict[str, Callable[[str | None, LlmGateway], BaseAgent]] | None = None,
) -> AgentRegistry:
    """Build agents against the shared gateway with per-agent model overrides."""
    if builders is None:
        # Imported here to avoid a module-level agents->shared import cycle.
        from app.agents.code_reviewer.agent import build_code_reviewer
        from app.agents.data_analyst.agent import build_data_analyst
        from app.agents.project_manager.agent import build_project_manager
        from app.agents.qa_engineer.agent import build_qa_engineer
        from app.agents.research_analyst.agent import build_research_analyst
        from app.agents.software_engineer.agent import build_software_engineer

        builders = {
            "project_manager": build_project_manager,
            "research_analyst": build_research_analyst,
            "software_engineer": build_software_engineer,
            "data_analyst": build_data_analyst,
            "code_reviewer": build_code_reviewer,
            "qa_engineer": build_qa_engineer,
        }
    agents: dict[str, BaseAgent] = {}
    for name, builder in builders.items():
        agent = builder(_agent_model(settings, name, gateway.default_model), gateway)
        agents[name] = agent
        logger.info(
            "agent registered",
            extra=log_extra(agent=name, model=agent.model),
        )
    return AgentRegistry(agents)


# Module-lifetime registry, initialized in the app lifespan (and per-test).
_registry: AgentRegistry | None = None
_override: AgentRegistry | None = None


def set_override(registry: AgentRegistry) -> None:
    """Test seam: force the next ``init_agents`` to adopt this registry."""
    global _override, _registry
    _override = registry
    # Drop the current registry so the next get_agent_registry() re-inits and
    # actually adopts the override (a previous phase's registry must never
    # leak into a later test).
    _registry = None


def clear_override() -> None:
    global _override, _registry
    _override = None
    # Symmetric cleanup: the registry adopted from an override (typically a
    # test's fake-agent registry) must not leak into whatever runs next either.
    _registry = None


def init_agents() -> AgentRegistry:
    """Lifespan entry point: build (or adopt) the registry once.

    A missing/invalid gateway configuration must NOT take the whole API down:
    the registry is built empty and agent endpoints fail per-request with a
    configuration error instead (health, projects etc. keep working).
    """
    global _registry
    if _override is not None:
        _registry = _override
    elif _registry is None:
        try:
            gateway = get_llm_gateway()
        except LLMConfigurationError as exc:
            logger.warning(
                "llm gateway not configured; agent endpoints disabled until it is",
                extra=log_extra(reason=str(exc)),
            )
            _registry = AgentRegistry({})
        else:
            _registry = build_registry(get_settings(), gateway)
    return _registry


def get_agent_registry() -> AgentRegistry:
    if _registry is None:
        return init_agents()
    return _registry


async def close_agents() -> None:
    """Lifespan shutdown: drop the registry and close the gateway client."""
    global _registry
    _registry = None
    gateway = get_llm_gateway()
    await gateway.aclose()
    get_llm_gateway.cache_clear()
