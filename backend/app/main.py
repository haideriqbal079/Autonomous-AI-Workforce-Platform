"""FastAPI application factory.

Lifespan owns the engine/redis lifecycle so tests and workers can reuse the
same wiring. Middleware adds a correlation ID per request and logs requests
as structured JSON.
"""

import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from redis.exceptions import RedisError
from sqlalchemy.exc import InterfaceError, OperationalError, SQLAlchemyError

from app import __version__
from app.agents.shared.registry import close_agents, init_agents
from app.api import (
    agents,
    approvals,
    audit,
    auth,
    costs,
    datasets,
    health,
    integrations,
    projects,
    research,
    workflows,
)
from app.core.config import get_settings
from app.core.logging import correlation_id_var, log_extra, setup_logging
from app.core.security import get_jwt_secret
from app.db.session import dispose_engine, init_engine
from app.integrations.queue import close_queue, init_queue
from app.integrations.redis import close_redis, init_redis
from app.services.auth import AuthService

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    setup_logging()
    settings = get_settings()
    # Fail fast on an insecure production auth configuration (ephemeral dev
    # secret is allowed only outside production).
    get_jwt_secret(settings)
    init_engine()
    init_redis()
    init_agents()
    await init_queue()
    try:
        await AuthService().bootstrap_admin()
    except (SQLAlchemyError, OSError) as exc:
        # Startup must survive a temporarily unavailable database (readiness
        # reports it); the bootstrap is retried on the next start.
        logger.error(
            "bootstrap admin skipped: database unavailable",
            extra=log_extra(error=exc.__class__.__name__),
        )
    logger.info(
        "startup complete",
        extra=log_extra(environment=settings.environment, version=__version__),
    )
    yield
    await close_agents()
    await close_queue()
    await close_redis()
    await dispose_engine()
    logger.info("shutdown complete")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        lifespan=lifespan,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def correlation_and_logging(request: Request, call_next):  # type: ignore[no-untyped-def]
        correlation_id = request.headers.get("x-request-id", str(uuid.uuid4()))
        correlation_id_var.set(correlation_id)
        try:
            response = await call_next(request)
        except (SQLAlchemyError, RedisError, OSError) as exc:
            # Infrastructure unavailability is not a server bug: report it as
            # 503 (retryable) instead of a misleading 500. Narrow DB classes
            # only — programming errors still surface as 500 below.
            if isinstance(exc, (InterfaceError, OperationalError, RedisError, OSError)):
                logger.error(
                    "infrastructure unavailable",
                    extra=log_extra(method=request.method, path=request.url.path, error=str(exc)),
                )
                return JSONResponse(
                    status_code=503,
                    content={"detail": "a required service is temporarily unavailable"},
                )
            logger.exception(
                "database error", extra=log_extra(method=request.method, path=request.url.path)
            )
            return JSONResponse(status_code=500, content={"detail": "database error"})
        except Exception:
            logger.exception(
                "unhandled error", extra=log_extra(method=request.method, path=request.url.path)
            )
            return JSONResponse(status_code=500, content={"detail": "Internal server error"})
        response.headers["x-request-id"] = correlation_id
        logger.info(
            "request handled",
            extra=log_extra(
                method=request.method, path=request.url.path, status_code=response.status_code
            ),
        )
        return response

    app.include_router(health.router)
    app.include_router(agents.router)
    app.include_router(auth.router)
    app.include_router(projects.router)
    app.include_router(research.router)
    app.include_router(workflows.router)
    app.include_router(approvals.router)
    app.include_router(datasets.router)
    app.include_router(costs.router)
    app.include_router(audit.router)
    app.include_router(integrations.router)
    return app


app = create_app()
