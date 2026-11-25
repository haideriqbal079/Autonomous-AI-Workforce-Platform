"""Research endpoints. Thin controllers: delegate to ResearchService."""

from fastapi import APIRouter, Depends, HTTPException, status

from app.agents.shared.errors import AgentError
from app.agents.shared.registry import UnknownAgentError
from app.api.deps import PrincipalDep, require_permission
from app.core.permissions import Permission
from app.integrations.llm_gateway import (
    LLMAuthError,
    LLMBadRequestError,
    LLMConfigurationError,
    LLMConnectionError,
    LLMError,
    LLMModelUnavailableError,
    LLMRateLimitError,
    LLMResponseError,
    LLMServiceUnavailableError,
)
from app.schemas.research import ResearchRequest, ResearchResult
from app.services.research import ProjectNotFoundError, ResearchService

router = APIRouter(prefix="/api/research", tags=["research"])


@router.post(
    "",
    response_model=ResearchResult,
    dependencies=[Depends(require_permission(Permission.RESEARCH_RUN))],
)
async def run_research(data: ResearchRequest, principal: PrincipalDep) -> ResearchResult:
    """Submit a research task and block until the report is ready.

    Synchronous in this Phase 1 slice; moves to the arq worker with the
    workflow lifecycle (ROADMAP Phase 1).
    """
    try:
        return await ResearchService().run_research(data, principal=principal)
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except UnknownAgentError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="LLM gateway is not configured; set the provider API key",
        ) from None
    except LLMError as exc:
        raise _llm_http_error(exc) from exc
    except AgentError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail=f"agent failure: {exc}"
        ) from exc


def _llm_http_error(exc: LLMError) -> HTTPException:
    """Map provider errors to honest HTTP responses (never leak secrets)."""
    if isinstance(exc, LLMConfigurationError):
        return HTTPException(status_code=500, detail="LLM gateway is not configured")
    if isinstance(exc, LLMAuthError):
        return HTTPException(status_code=502, detail="LLM provider rejected the credentials")
    if isinstance(exc, LLMRateLimitError):
        retry_after = getattr(exc, "retry_after", None)
        headers = {"retry-after": str(int(retry_after)) if retry_after else None}
        return HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="LLM provider rate limit reached; retry later",
            headers={k: v for k, v in headers.items() if v},
        )
    if isinstance(exc, (LLMServiceUnavailableError, LLMConnectionError)):
        return HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="LLM provider is unavailable; retry later",
        )
    if isinstance(exc, LLMModelUnavailableError):
        return HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail="configured LLM model is unavailable"
        )
    if isinstance(exc, (LLMBadRequestError, LLMResponseError)):
        return HTTPException(status_code=502, detail="LLM provider returned an invalid response")
    return HTTPException(status_code=502, detail="LLM provider error")
