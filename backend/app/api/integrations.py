"""Read-only integration inventory for the signed-in workforce UI."""

from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import PrincipalDep
from app.core.config import get_settings
from app.db.models import McpTool
from app.db.session import get_session_factory
from app.integrations.mcp_client import load_server_configs

router = APIRouter(prefix="/api/integrations", tags=["integrations"])


@router.get("/mcp")
async def mcp_inventory(_: PrincipalDep) -> dict[str, object]:
    """Return configured servers and the persisted agent tool policy.

    This is an inventory, not a live process health probe. Tool assignments come
    from the same database allowlist used by the worker's registry.
    """
    settings = get_settings()
    if not settings.mcp_enabled:
        return {"enabled": False, "servers": []}
    servers = load_server_configs(settings)
    async with get_session_factory()() as session:
        policies = list(
            (await session.execute(select(McpTool).order_by(McpTool.server, McpTool.tool_name)))
            .scalars()
        )

    policies_by_server: dict[str, list[dict[str, object]]] = {}
    for policy in policies:
        policies_by_server.setdefault(policy.server, []).append(
            {
                "name": policy.tool_name,
                "allowed_agents": policy.allowed_agents or [],
                "risk_class": policy.risk_class,
            }
        )

    inventory: list[dict[str, object]] = []
    server_names = set(servers)
    if "builtin" in policies_by_server:
        server_names.add("builtin")
    for name in sorted(server_names):
        config = servers.get(name)
        is_builtin = name == "builtin"
        enabled = True if is_builtin else bool(config and config.enabled)
        inventory.append(
            {
                "name": "sandbox-exec" if is_builtin else name,
                "enabled": enabled,
                "status": "built-in" if is_builtin else (
                    "configured" if enabled else "disabled"
                ),
                "tools": policies_by_server.get(name, []),
            }
        )
    return {
        "enabled": settings.mcp_enabled,
        "servers": inventory,
    }
