"""Workflow lifecycle endpoints: create, detail, resume, and the live event
WebSocket. Thin controllers — all logic lives in ``services/workflows.py``.

WebSocket contract (docs/DATA_MODEL.md): replay ``audit_log`` rows for the
workflow, then forward live messages from ``wf:{id}:events``; dedupe by audit
row id so the snapshot→subscribe overlap emits each event exactly once. The
socket closes after the terminal event (``research_completed``/``research_failed``).
"""

from __future__ import annotations

import json
import logging
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from redis.asyncio import Redis

from app.api.deps import PrincipalDep, authenticate_websocket, require_permission
from app.core.logging import log_extra
from app.core.permissions import Permission
from app.integrations.events import TERMINAL_EVENTS, event_channel
from app.integrations.queue import QueueNotAvailableError
from app.integrations.redis import get_redis
from app.schemas.observability import WorkflowTrace
from app.schemas.workflow import (
    ArtifactContentResponse,
    ArtifactDiffResponse,
    WorkflowCreatedResponse,
    WorkflowCreateRequest,
    WorkflowDetailResponse,
    WorkflowListResponse,
)
from app.services.artifact_diff import build_artifact_diff
from app.services.datasets import DatasetAttachError
from app.services.observability import ObservabilityService
from app.services.workflows import (
    ArtifactNotFoundError,
    ArtifactUnreadableError,
    ProjectNotFoundError,
    WorkflowNotFoundError,
    WorkflowNotResumableError,
    WorkflowService,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/workflows", tags=["workflows"])


@router.get(
    "",
    response_model=WorkflowListResponse,
    dependencies=[Depends(require_permission(Permission.WORKFLOWS_READ))],
)
async def list_workflows(
    principal: PrincipalDep,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    project_id: UUID | None = Query(default=None),
) -> WorkflowListResponse:
    """List the caller's workflows so they can reopen active or past tasks."""
    return await WorkflowService().list_workflows(
        limit=limit,
        offset=offset,
        project_id=project_id,
        principal=principal,
    )


@router.post(
    "",
    response_model=WorkflowCreatedResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_permission(Permission.WORKFLOWS_CREATE))],
)
async def create_workflow(
    data: WorkflowCreateRequest, principal: PrincipalDep
) -> WorkflowCreatedResponse:
    """Create a research workflow and enqueue it for the worker (202-style:
    returns immediately; progress arrives on the events WebSocket)."""
    try:
        return await WorkflowService().create_workflow(data, principal=principal)
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except DatasetAttachError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    except QueueNotAvailableError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="workflow queue is unavailable; retry later",
        ) from None


@router.get(
    "/{workflow_id}",
    response_model=WorkflowDetailResponse,
    dependencies=[Depends(require_permission(Permission.WORKFLOWS_READ))],
)
async def get_workflow(
    workflow_id: UUID, principal: PrincipalDep
) -> WorkflowDetailResponse:
    try:
        return await WorkflowService().get_workflow(workflow_id, principal=principal)
    except WorkflowNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get(
    "/{workflow_id}/trace",
    response_model=WorkflowTrace,
    dependencies=[Depends(require_permission(Permission.TRACES_READ))],
)
async def get_workflow_trace(
    workflow_id: UUID, principal: PrincipalDep
) -> WorkflowTrace:
    """Every persisted LLM call, tool call and audit event for this workflow."""
    try:
        return await ObservabilityService().workflow_trace(
            workflow_id, principal=principal
        )
    except WorkflowNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get(
    "/{workflow_id}/artifacts/{artifact_id}",
    response_model=ArtifactContentResponse,
    dependencies=[Depends(require_permission(Permission.WORKFLOWS_READ))],
)
async def get_artifact_content(
    workflow_id: UUID, artifact_id: UUID, principal: PrincipalDep
) -> ArtifactContentResponse:
    """Serve one artifact payload (charts/reports/code) to the detail view."""
    try:
        return await WorkflowService().get_artifact_content(
            workflow_id, artifact_id, principal=principal
        )
    except WorkflowNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ArtifactNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ArtifactUnreadableError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.get(
    "/{workflow_id}/artifacts/{artifact_id}/diff",
    response_model=ArtifactDiffResponse,
    dependencies=[Depends(require_permission(Permission.WORKFLOWS_READ))],
)
async def get_artifact_diff(
    workflow_id: UUID, artifact_id: UUID, principal: PrincipalDep
) -> ArtifactDiffResponse:
    """Diff an artifact against the previous attempt of the same file.

    Returns 200 with ``unavailable_reason`` when there is no earlier version;
    that is a normal first-attempt state, not an error.
    """
    from app.db.session import get_session_factory

    try:
        await WorkflowService().assert_workflow_access(workflow_id, principal=principal)
    except WorkflowNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    async with get_session_factory()() as session:
        result = await build_artifact_diff(session, workflow_id, artifact_id)
    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="artifact not found for this workflow",
        )
    return result


@router.post(
    "/{workflow_id}/resume",
    response_model=WorkflowDetailResponse,
    dependencies=[Depends(require_permission(Permission.WORKFLOWS_RESUME))],
)
async def resume_workflow(
    workflow_id: UUID, principal: PrincipalDep
) -> WorkflowDetailResponse:
    try:
        return await WorkflowService().resume_workflow(workflow_id, principal=principal)
    except WorkflowNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except WorkflowNotResumableError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except QueueNotAvailableError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="workflow queue is unavailable; retry later",
        ) from None


@router.websocket("/{workflow_id}/events")
async def workflow_events(websocket: WebSocket, workflow_id: UUID) -> None:
    """Live workflow event stream: audit replay + Redis pub/sub, deduped."""
    await websocket.accept()
    principal = await authenticate_websocket(websocket)
    if principal is None:
        await websocket.close(code=4401, reason="authentication required")
        return
    try:
        await WorkflowService().assert_workflow_access(workflow_id, principal=principal)
    except WorkflowNotFoundError:
        await websocket.close(code=4404, reason="workflow not found")
        return

    redis: Redis[Any] = get_redis()
    pubsub = redis.pubsub()
    await pubsub.subscribe(event_channel(workflow_id))
    seen: set[str] = set()
    try:
        # Replay after subscribing: the dedupe set absorbs any event that lands
        # on the channel between subscribe and the audit snapshot.
        audits = await _list_audit_events(workflow_id)
        for audit in audits:
            seen.add(str(audit.id))
            await websocket.send_json(
                {
                    "id": str(audit.id),
                    "event_type": audit.event_type,
                    "payload": audit.payload,
                    "created_at": audit.created_at.isoformat(),
                }
            )
        if any(a.event_type in TERMINAL_EVENTS for a in audits):
            await websocket.close()
            return
        while True:
            message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=5.0)
            if message is None or message["type"] != "message":
                continue
            envelope = json.loads(message["data"])
            event_id = str(envelope.get("id"))
            if event_id in seen:
                continue
            seen.add(event_id)
            await websocket.send_json(envelope)
            if envelope.get("event_type") in TERMINAL_EVENTS:
                await websocket.close()
                return
    except WebSocketDisconnect:
        logger.info(
            "event stream client disconnected",
            extra=log_extra(workflow_id=str(workflow_id)),
        )
    finally:
        await pubsub.close()


async def _list_audit_events(workflow_id: UUID):  # type: ignore[no-untyped-def]
    from app.db.repositories.research import ResearchRunRepository
    from app.db.session import get_session_factory

    async with get_session_factory()() as session:
        return await ResearchRunRepository(session).list_audit_events(workflow_id)
