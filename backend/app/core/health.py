"""Liveness probe. It must not depend on external services (readiness is separate)."""

from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel

from app.core.responses import success_envelope
from app.shared.schemas import SuccessEnvelope

router = APIRouter(prefix="/health", tags=["health"])


class LivenessStatus(BaseModel):
    status: Literal["ok"] = "ok"


@router.get(
    "/live",
    operation_id="getLiveness",
    summary="Liveness probe",
    response_model=SuccessEnvelope[LivenessStatus],
)
async def get_liveness(request: Request) -> SuccessEnvelope[LivenessStatus]:
    """Report that the process is running and able to serve HTTP requests."""
    return success_envelope(LivenessStatus(), request)
