"""Health probes.

- Liveness: is the process able to serve HTTP? Never checks dependencies, so a
  database outage does not make the orchestrator restart healthy API containers.
- Readiness: can this instance serve real traffic? Checks PostgreSQL and Redis.
"""

from http import HTTPStatus
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel

from app.core.exceptions import AppError, ErrorCode
from app.core.responses import success_envelope
from app.infrastructure.cache import redis_is_available
from app.infrastructure.database import database_is_available
from app.shared.schemas import ErrorDetail, ErrorEnvelope, SuccessEnvelope

router = APIRouter(prefix="/health", tags=["health"])


class LivenessStatus(BaseModel):
    status: Literal["ok"] = "ok"


class ReadinessChecks(BaseModel):
    database: Literal["ok"] = "ok"
    redis: Literal["ok"] = "ok"


class ReadinessStatus(BaseModel):
    status: Literal["ready"] = "ready"
    checks: ReadinessChecks = ReadinessChecks()


@router.get(
    "/live",
    operation_id="getLiveness",
    summary="Liveness probe",
    response_model=SuccessEnvelope[LivenessStatus],
)
async def get_liveness(request: Request) -> SuccessEnvelope[LivenessStatus]:
    """Report that the process is running and able to serve HTTP requests."""
    return success_envelope(LivenessStatus(), request)


@router.get(
    "/ready",
    operation_id="getReadiness",
    summary="Readiness probe",
    response_model=SuccessEnvelope[ReadinessStatus],
    responses={HTTPStatus.SERVICE_UNAVAILABLE.value: {"model": ErrorEnvelope}},
)
def get_readiness(request: Request) -> SuccessEnvelope[ReadinessStatus]:
    """Report whether PostgreSQL and Redis are reachable.

    A plain `def`: the checks use blocking clients, so FastAPI runs this in a
    worker thread instead of blocking the event loop.
    """
    state = request.app.state
    available = {
        "database": database_is_available(state.db_engine),
        "redis": redis_is_available(state.redis),
    }
    unavailable = [name for name, ok in available.items() if not ok]
    if unavailable:
        # Only dependency names are disclosed; hosts, URLs and driver errors are
        # logged server-side by the checks, never returned.
        raise AppError(
            ErrorCode.DEPENDENCY_UNAVAILABLE,
            status_code=HTTPStatus.SERVICE_UNAVAILABLE,
            details=[
                ErrorDetail(
                    field=name, message="Dependency is unavailable.", type="dependency_unavailable"
                )
                for name in unavailable
            ],
        )
    return success_envelope(ReadinessStatus(), request)
