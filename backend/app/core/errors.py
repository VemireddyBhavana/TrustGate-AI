from collections.abc import Mapping
from uuid import uuid4

from fastapi.responses import JSONResponse

from app.core.logging import logger


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, *, headers=None, correlation=None):
        super().__init__(code)
        self.status = status
        self.code = code
        self.message = message
        self.headers = headers
        self.correlation = correlation


def safe_error(
    status: int,
    code: str,
    message: str,
    headers: Mapping[str, str] | None = None,
    correlation: str | None = None,
) -> JSONResponse:
    correlation_id = correlation or uuid4().hex
    if status >= 500:
        logger.error("api_error", extra={"correlation_id": correlation_id})
    return JSONResponse(
        status_code=status,
        content={"error": {"code": code, "message": message, "correlationId": correlation_id}},
        headers={**(headers or {}), "Cache-Control": "no-store"},
    )
