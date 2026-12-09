"""FastAPI application factory.

Run locally from `backend/`:
    uvicorn app.main:create_app --factory --no-access-log
"""

import logging

from fastapi import APIRouter, FastAPI

from app.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.health import router as health_router
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware

logger = logging.getLogger("app")


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the application. Raises a validation error for unsafe settings."""
    settings = settings or get_settings()
    configure_logging(debug=settings.debug)

    # `debug` is intentionally NOT passed to FastAPI: Starlette's debug mode renders
    # tracebacks in 500 responses, which would bypass the generic error envelope.
    app = FastAPI(title=settings.app_name, version="0.1.0")
    app.state.settings = settings

    app.add_middleware(RequestContextMiddleware)
    register_exception_handlers(app)

    api_v1 = APIRouter(prefix=settings.api_v1_prefix)
    api_v1.include_router(health_router)
    app.include_router(api_v1)

    if settings.has_placeholder_secret_key:
        logger.warning("SECRET_KEY is a placeholder; this is only permitted in development")
    return app
