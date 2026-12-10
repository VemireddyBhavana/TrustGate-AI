from typing import Annotated
from uuid import uuid4

from fastapi import Depends, Request

from app.core.errors import ApiError
from app.security.tokens import ACCESS_COOKIE, CSRF_COOKIE
from app.services.auth import AuthService, Identity
from app.services.gemini import GeminiExplanationService


def correlation(request: Request) -> str:
    if not hasattr(request.state, "auth_correlation"):
        request.state.auth_correlation = uuid4().hex
    return request.state.auth_correlation


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


async def auth_service(request: Request) -> AuthService:
    service = request.app.state.auth_service
    if service is None:
        raise ApiError(
            503,
            "auth_unavailable",
            "Authentication is unavailable.",
            correlation=correlation(request),
        )
    try:
        await service.initialize()
    except RuntimeError:
        raise ApiError(
            503,
            "auth_unavailable",
            "Authentication is unavailable.",
            correlation=correlation(request),
        ) from None
    return service


Service = Annotated[AuthService, Depends(auth_service)]


async def explanation_service(request: Request) -> GeminiExplanationService:
    service = request.app.state.gemini_service
    if service is None:
        raise ApiError(
            503,
            "analysis_unavailable",
            "Analysis explanations are unavailable.",
            correlation=correlation(request),
        )
    return service


Explanation = Annotated[GeminiExplanationService, Depends(explanation_service)]


async def authenticated(request: Request, service: Service) -> Identity:
    return await service.require_owner(
        request.cookies.get(ACCESS_COOKIE), client_ip(request), correlation(request)
    )


Owner = Annotated[Identity, Depends(authenticated)]


async def owner_write(request: Request, service: Service, identity: Owner) -> Identity:
    request_id = correlation(request)
    service.require_origin(request.headers.get("origin"), request_id)
    service.require_session_csrf(
        identity.session,
        request.cookies.get(CSRF_COOKIE),
        request.headers.get("x-csrf-token"),
        request_id,
    )
    return identity


WritableOwner = Annotated[Identity, Depends(owner_write)]


async def require_recent_owner(
    request: Request, service: Service, identity: WritableOwner
) -> Identity:
    service.require_recent(identity.session, correlation(request))
    return identity


RecentOwner = Annotated[Identity, Depends(require_recent_owner)]
