from fastapi import APIRouter, Request, Response

from app.api.dependencies import Owner, RecentOwner, Service, WritableOwner, client_ip, correlation
from app.schemas.accounts import LoginInput, PasswordInput, ProfileUpdate, RegistrationInput
from app.security.tokens import (
    ACCESS_COOKIE,
    CSRF_COOKIE,
    PREAUTH_COOKIE,
    PREAUTH_SECONDS,
    REFRESH_COOKIE,
    now_utc,
)
from app.services.auth import AuthService, IssuedSession

router = APIRouter(tags=["accounts"])


def set_cookie(response: Response, name: str, value: str, max_age: int, *, http_only=True):
    response.set_cookie(
        name, value, max_age=max_age, path="/", httponly=http_only, secure=True, samesite="strict"
    )


def clear_cookie(response: Response, name: str, *, http_only=True):
    response.delete_cookie(name, path="/", secure=True, httponly=http_only, samesite="strict")


def clear_session(response: Response):
    for name in (ACCESS_COOKIE, REFRESH_COOKIE, CSRF_COOKIE):
        clear_cookie(response, name, http_only=name != CSRF_COOKIE)


def profile(user: dict) -> dict:
    return {
        "id": str(user["_id"]),
        "email": user["email_normalized"],
        "displayName": user["display_name"],
        "locale": user["locale"],
        "emailVerified": user["email_verified"],
        "createdAt": user["created_at"].isoformat().replace("+00:00", "Z"),
    }


def browser_session(service: AuthService, issued: IssuedSession, response: Response) -> dict:
    now = now_utc()
    access, ends = service.tokens.access(issued.user, issued.session, now)
    expires = issued.session["expires_at"]
    remaining = max(0, int((expires - now).total_seconds()))
    set_cookie(response, ACCESS_COOKIE, access, max(0, int((ends - now).total_seconds())))
    set_cookie(response, REFRESH_COOKIE, issued.refresh, remaining)
    set_cookie(response, CSRF_COOKIE, issued.csrf, remaining, http_only=False)
    clear_cookie(response, PREAUTH_COOKIE)
    return {
        "profile": profile(issued.user),
        "accessExpiresAt": ends.isoformat().replace("+00:00", "Z"),
        "sessionExpiresAt": expires.isoformat().replace("+00:00", "Z"),
    }


@router.get("/auth/csrf")
async def csrf(request: Request, response: Response, service: Service):
    origin = request.headers.get("origin")
    if origin is not None:
        service.require_origin(origin, correlation(request))
    existing = request.cookies.get(PREAUTH_COOKIE)
    token = existing if service.tokens.valid_preauth(existing) else service.tokens.preauth()
    set_cookie(response, PREAUTH_COOKIE, token, PREAUTH_SECONDS)
    return {"csrfToken": token}


@router.post("/auth/register", status_code=201)
async def register(data: RegistrationInput, request: Request, service: Service):
    service.require_preauth(
        request.headers.get("origin"),
        request.cookies.get(PREAUTH_COOKIE),
        request.headers.get("x-csrf-token"),
        correlation(request),
    )
    await service.register(data, client_ip(request), correlation(request))
    return {"status": "registered"}


@router.post("/auth/login")
async def login(data: LoginInput, request: Request, response: Response, service: Service):
    service.require_preauth(
        request.headers.get("origin"),
        request.cookies.get(PREAUTH_COOKIE),
        request.headers.get("x-csrf-token"),
        correlation(request),
    )
    issued = await service.login(data, client_ip(request), correlation(request))
    return browser_session(service, issued, response)


@router.post("/auth/refresh")
async def refresh(request: Request, response: Response, service: Service):
    service.require_origin(request.headers.get("origin"), correlation(request))
    issued = await service.refresh(
        request.cookies.get(REFRESH_COOKIE),
        request.cookies.get(CSRF_COOKIE),
        request.headers.get("x-csrf-token"),
        client_ip(request),
        correlation(request),
    )
    return browser_session(service, issued, response)


@router.post("/auth/logout", status_code=204)
async def logout(request: Request, service: Service):
    service.require_origin(request.headers.get("origin"), correlation(request))
    await service.logout(
        request.cookies.get(ACCESS_COOKIE),
        request.cookies.get(REFRESH_COOKIE),
        request.cookies.get(CSRF_COOKIE),
        request.headers.get("x-csrf-token"),
        correlation(request),
    )
    response = Response(status_code=204)
    clear_session(response)
    return response


@router.post("/auth/reauthenticate")
async def reauthenticate(
    data: PasswordInput, request: Request, service: Service, identity: WritableOwner
):
    until = await service.reauthenticate(
        identity, data.password.get_secret_value(), client_ip(request), correlation(request)
    )
    return {"recentUntil": until.isoformat().replace("+00:00", "Z")}


@router.get("/users/me")
async def me(identity: Owner):
    return profile(identity.user)


@router.patch("/users/me")
async def update_profile(
    data: ProfileUpdate, request: Request, service: Service, identity: WritableOwner
):
    user = await service.change_account(identity, correlation(request), data)
    return profile(user)


@router.delete("/users/me", status_code=202)
async def delete_profile(
    request: Request, response: Response, service: Service, identity: RecentOwner
):
    await service.change_account(identity, correlation(request), None)
    clear_session(response)
    return {"status": "deleting"}
