import pytest

from app.agents.shared.errors import AgentConfigurationError
from app.agents.shared.registry import AgentRegistry
from app.services.workflow_runner import WorkflowRunner


def test_missing_llm_agents_explain_how_to_restore_workflow_execution(monkeypatch) -> None:
    from app.agents.shared import registry

    monkeypatch.setattr(registry, "get_agent_registry", lambda: AgentRegistry({}))

    with pytest.raises(AgentConfigurationError) as exc_info:
        WorkflowRunner.__new__(WorkflowRunner)._resolve_registry()

    message = str(exc_info.value)
    assert "selected LLM provider API key" in message
    assert "restart the API and worker" in message
