"""FastAPI application factory.

Run locally from `backend/`:
    uvicorn app.main:create_app --factory --no-access-log
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI

from app.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.health import router as health_router
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware
from app.core.openapi import install_openapi_customization
from app.core.security import PasswordHasher
from app.infrastructure.cache import create_redis_client
from app.infrastructure.database import create_db_engine, create_session_factory
from app.infrastructure.email import create_email_sender
from app.infrastructure.rate_limit import RateLimiter
from app.modules.identity.router import auth_router, platform_role_router

logger = logging.getLogger("app")


def close_app_resources(app: FastAPI) -> None:
    """Release pooled database connections and Redis connections."""
    app.state.redis.close()
    app.state.db_engine.dispose()


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    yield
    close_app_resources(app)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the application. Raises a validation error for unsafe settings."""
    settings = settings or get_settings()
    configure_logging(debug=settings.debug)

    # `debug` is intentionally NOT passed to FastAPI: Starlette's debug mode renders
    # tracebacks in 500 responses, which would bypass the generic error envelope.
    app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=_lifespan)
    app.state.settings = settings

    # Clients are created eagerly but connect lazily, so startup does not depend
    # on PostgreSQL or Redis being up; readiness reports their availability.
    app.state.db_engine = create_db_engine(settings)
    app.state.session_factory = create_session_factory(app.state.db_engine)
    app.state.redis = create_redis_client(settings)
    # Shared, stateless collaborators for request services. Tests replace these
    # (for example with an in-memory email sender or a cheaper password hasher).
    app.state.password_hasher = PasswordHasher()
    app.state.rate_limiter = RateLimiter(app.state.redis)
    app.state.email_sender = create_email_sender(settings)

    app.add_middleware(RequestContextMiddleware)
    register_exception_handlers(app)

    api_v1 = APIRouter(prefix=settings.api_v1_prefix)
    api_v1.include_router(health_router)
    api_v1.include_router(auth_router)
    api_v1.include_router(platform_role_router)
    app.include_router(api_v1)
    install_openapi_customization(app)

    if settings.has_placeholder_secret_key:
        logger.warning("SECRET_KEY is a placeholder; this is only permitted in development")
    if app.state.email_sender is None:
        logger.warning("EMAIL_BACKEND is not set; registration and resend will return 503")
    return app
