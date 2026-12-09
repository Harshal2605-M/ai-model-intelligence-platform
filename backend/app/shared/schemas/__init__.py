"""Shared API schemas."""

from app.shared.schemas.envelope import (
    ErrorBody,
    ErrorDetail,
    ErrorEnvelope,
    ResponseMeta,
    SuccessEnvelope,
)

__all__ = ["ErrorBody", "ErrorDetail", "ErrorEnvelope", "ResponseMeta", "SuccessEnvelope"]
