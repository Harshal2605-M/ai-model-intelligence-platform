"""Standard API response envelopes (docs/API_CONTRACTS.md sections 2 and 3)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ResponseMeta(BaseModel):
    model_config = ConfigDict(frozen=True)

    request_id: str = Field(description="Request correlation ID; also returned as X-Request-ID.")


class SuccessEnvelope[DataT](BaseModel):
    """Envelope for every successful JSON response."""

    model_config = ConfigDict(frozen=True)

    success: Literal[True] = True
    data: DataT
    meta: ResponseMeta


class ErrorDetail(BaseModel):
    """One machine-readable problem, e.g. a field that failed validation."""

    model_config = ConfigDict(frozen=True)

    field: str | None = Field(default=None, description="Dotted location, e.g. 'body.name'.")
    message: str
    type: str | None = Field(default=None, description="Machine-readable problem type.")


class ErrorBody(BaseModel):
    model_config = ConfigDict(frozen=True)

    code: str
    message: str
    details: list[ErrorDetail] = Field(default_factory=list)


class ErrorEnvelope(BaseModel):
    """Envelope for every error response."""

    model_config = ConfigDict(frozen=True)

    success: Literal[False] = False
    error: ErrorBody
    meta: ResponseMeta
