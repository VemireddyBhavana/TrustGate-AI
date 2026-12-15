from contextlib import asynccontextmanager

from anyio import Semaphore, to_thread
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from pymongo.errors import PyMongoError
from starlette.exceptions import HTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.analysis.scanner import Scanner
from app.api.routes import (
    accounts,
    audio,
    dashboard,
    explanations,
    financial,
    messages,
    risk,
    system,
    verification,
    video,
)
from app.core.config import Settings, load_settings
from app.core.errors import ApiError, safe_error
from app.core.logging import logger
from app.db.auth import AuthStore
from app.db.mongo import Database
from app.security.body_limit import AuthRequestLimits
from app.services.audio_analysis import AudioAnalyzer
from app.services.auth import AuthService
from app.services.financial import FinancialService
from app.services.gemini import GeminiExplanationService
from app.services.messages import MessageService
from app.services.risk import RiskService
from app.services.verification import VerificationService


def create_app(settings: Settings | None = None, *, auth_collection_prefix: str = "") -> FastAPI:
    config = settings if settings is not None else load_settings()
    if auth_collection_prefix and config.app_env != "test":
        raise ValueError("Custom authentication collection prefixes are for isolated tests.")
    prefix = f"/api/{config.api_version}"

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.database = None
        app.state.auth_service = None
        app.state.message_service = None
        app.state.financial_service = None
        app.state.risk_service = None
        app.state.verification_service = None
        app.state.audio_analyzer = None
        app.state.gemini_service = None
        app.state.audio_slots = Semaphore(1)
        app.state.video_slots = Semaphore(1)
        if config.mongodb_uri is not None:
            try:
                app.state.database = Database(config)
            except (PyMongoError, ValueError):
                logger.warning("database_configuration_unavailable")
        if config.auth_enabled and app.state.database is not None:
            app.state.auth_service = AuthService(
                AuthStore(app.state.database.database, auth_collection_prefix),
                config,
            )
            scanner = await to_thread.run_sync(Scanner, config.scam_model_path)
            app.state.message_service = MessageService(scanner, app.state.auth_service)
            app.state.financial_service = FinancialService(app.state.message_service)
            app.state.risk_service = RiskService(app.state.financial_service)
            app.state.verification_service = VerificationService(app.state.financial_service)
            app.state.gemini_service = GeminiExplanationService(
                config,
                app.state.auth_service,
                app.state.message_service,
                app.state.financial_service,
            )
            try:
                app.state.audio_analyzer = await to_thread.run_sync(AudioAnalyzer, config, scanner)
            except OSError:
                logger.warning("audio_storage_unavailable")
            if await app.state.database.is_ready():
                try:
                    await app.state.auth_service.initialize()
                    await app.state.verification_service.initialize()
                except (PyMongoError, RuntimeError):
                    logger.warning("auth_database_unavailable")
        logger.info("api_started")
        try:
            yield
        finally:
            if app.state.auth_service is not None:
                await app.state.auth_service.close()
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
    app.add_middleware(AuthRequestLimits, prefix=prefix)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=local_hosts)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.cors_allowed_origins,
        allow_credentials=config.auth_enabled and bool(config.cors_allowed_origins),
        allow_methods=["GET", "POST", "PATCH", "DELETE"] if config.auth_enabled else ["GET"],
        allow_headers=["Accept", "Content-Type", "Idempotency-Key", "X-CSRF-Token"],
    )

    @app.exception_handler(ApiError)
    async def api_error(_request: Request, exc: ApiError):
        return safe_error(exc.status, exc.code, exc.message, exc.headers, exc.correlation)

    @app.exception_handler(PyMongoError)
    async def database_error(request: Request, _exc: PyMongoError):
        return safe_error(
            503,
            "database_unavailable",
            "Please try again shortly.",
            correlation=getattr(request.state, "auth_correlation", None),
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

    app.include_router(system.router, prefix=prefix)
    app.include_router(accounts.router, prefix=prefix)
    app.include_router(messages.router, prefix=prefix)
    app.include_router(audio.router, prefix=prefix)
    app.include_router(dashboard.router, prefix=prefix)
    app.include_router(financial.router, prefix=prefix)
    app.include_router(explanations.router, prefix=prefix)
    app.include_router(risk.router, prefix=prefix)
    app.include_router(verification.router, prefix=prefix)
    app.include_router(video.router, prefix=prefix)
    return app
