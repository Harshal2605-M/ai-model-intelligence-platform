"""Builders for the standard success and error envelopes."""

from collections.abc import Mapping, Sequence

from pydantic import BaseModel
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.core.request_context import REQUEST_ID_HEADER, request_id_for
from app.shared.schemas import ErrorBody, ErrorDetail, ErrorEnvelope, ResponseMeta, SuccessEnvelope


def success_envelope[DataT: BaseModel](data: DataT, request: Request) -> SuccessEnvelope[DataT]:
    return SuccessEnvelope[DataT](data=data, meta=ResponseMeta(request_id=request_id_for(request)))


def error_response(
    request: Request,
    *,
    status_code: int,
    code: str,
    message: str,
    details: Sequence[ErrorDetail] = (),
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    """Render an ErrorEnvelope. `X-Request-ID` is set here as well as in the
    middleware because 500 responses are produced outside the middleware."""
    request_id = request_id_for(request)
    envelope = ErrorEnvelope(
        error=ErrorBody(code=code, message=message, details=list(details)),
        meta=ResponseMeta(request_id=request_id),
    )
    response_headers = {**(headers or {}), REQUEST_ID_HEADER: request_id}
    return JSONResponse(
        status_code=status_code,
        content=envelope.model_dump(mode="json"),
        headers=response_headers,
    )
