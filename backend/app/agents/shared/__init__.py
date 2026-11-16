"""Cross-agent shared code (REPO_STRUCTURE boundary rule).

Everything here may be imported by any agent package — and only from here,
``schemas/``, ``db/repositories/`` and ``integrations/``. Nothing here may
import from a specific agent package.
"""

from app.agents.shared.base import BaseAgent, LlmClientProtocol
from app.agents.shared.errors import AgentExecutionError, AgentOutputError

__all__ = [
    "AgentExecutionError",
    "AgentOutputError",
    "BaseAgent",
    "LlmClientProtocol",
]
