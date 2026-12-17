"""Read-only catalog of agents registered by the running backend."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.agents.shared.registry import get_agent_registry
from app.api.deps import PrincipalDep, require_permission
from app.core.permissions import Permission

router = APIRouter(prefix="/api/agents", tags=["agents"])


class AgentRead(BaseModel):
    name: str
    model: str
    status: str = "registered"


class AgentList(BaseModel):
    items: list[AgentRead]


@router.get(
    "",
    response_model=AgentList,
    dependencies=[Depends(require_permission(Permission.AGENTS_READ))],
)
async def list_agents(principal: PrincipalDep) -> AgentList:
    """Return configured agent instances without attempting provider calls."""
    registry = get_agent_registry()
    return AgentList(
        items=[
            AgentRead(name=name, model=registry.get(name).model)
            for name in registry.names()
        ]
    )
