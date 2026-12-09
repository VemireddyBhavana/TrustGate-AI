from collections.abc import Mapping
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pymongo.errors import PyMongoError
from starlette.exceptions import HTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.routes.system import router
from app.core.config import Settings, load_settings
from app.core.logging import logger
from app.db.mongo import Database


def safe_error(
    status: int, code: str, message: str, headers: Mapping[str, str] | None = None
) -> JSONResponse:
    correlation_id = uuid4().hex
    if status >= 500:
        logger.error("api_error", extra={"correlation_id": correlation_id})
    return JSONResponse(
        status_code=status,
        content={"error": {"code": code, "message": message, "correlationId": correlation_id}},
        headers={**(headers or {}), "Cache-Control": "no-store"},
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings if settings is not None else load_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.database = None
        if config.mongodb_uri is not None:
            try:
                app.state.database = Database(config)
            except (PyMongoError, ValueError):
                logger.warning("database_configuration_unavailable")
        logger.info("api_started")
        try:
            yield
        finally:
            if app.state.database is not None:
                await app.state.database.close()
            logger.info("api_stopped")

    app = FastAPI(
        title=config.app_name,
        version=config.api_version,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
    )
    local_hosts = ["127.0.0.1", "localhost"]
    if config.app_env == "test":
        local_hosts.append("testserver")
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=local_hosts)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.cors_allowed_origins,
        allow_credentials=False,
        allow_methods=["GET"],
        allow_headers=["Accept"],
    )

    @app.exception_handler(HTTPException)
    async def http_error(_request: Request, exc: HTTPException):
        return safe_error(
            exc.status_code, "request_error", "Request could not be served.", exc.headers
        )

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request: Request, _exc: RequestValidationError):
        return safe_error(422, "invalid_request", "Check the request format.")

    @app.exception_handler(Exception)
    async def internal_error(_request: Request, _exc: Exception):
        return safe_error(500, "service_error", "The service encountered an error.")

    app.include_router(router, prefix=f"/api/{config.api_version}")
    return app
