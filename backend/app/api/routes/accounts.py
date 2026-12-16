from fastapi import APIRouter, BackgroundTasks, Request, Response

from app.api.dependencies import Owner, RecentOwner, Service, WritableOwner, client_ip, correlation
from app.core.errors import ApiError
from app.schemas.accounts import (
    EmailInput,
    FirebaseIdentityInput,
    FirebaseMigrationInput,
    LoginInput,
    PasswordChangeInput,
    PasswordInput,
    PasswordResetInput,
    ProfileUpdate,
    RegistrationInput,
    ResendVerificationInput,
    ResetCompletionInput,
    TokenInput,
)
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
        "authenticationMethods": user.get("firebase_providers", ["password"]),
        "securityAlertsEnabled": user.get("security_alerts_enabled", False),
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


@router.get("/auth/firebase-config")
async def firebase_config(response: Response, service: Service):
    if service.firebase is None:
        raise ApiError(503, "authentication_provider_unavailable", "Authentication is unavailable.")
    response.headers["Cache-Control"] = "no-store"
    return service.firebase.browser_config()


@router.post("/auth/register", status_code=201)
async def register(data: RegistrationInput, request: Request, service: Service):
    service.require_preauth(
        request.headers.get("origin"),
        request.cookies.get(PREAUTH_COOKIE),
        request.headers.get("x-csrf-token"),
        correlation(request),
    )
    return await service.register(data, client_ip(request), correlation(request))


@router.post("/auth/email/verify")
async def verify_email(
    data: TokenInput, request: Request, service: Service
):
    service.require_preauth(
        request.headers.get("origin"),
        request.cookies.get(PREAUTH_COOKIE),
        request.headers.get("x-csrf-token"),
        correlation(request),
    )
    return await service.verify_email(
        (data.oobCode or data.token).get_secret_value(), client_ip(request), correlation(request)
    )


@router.post("/auth/email/resend")
async def resend_email(
    data: ResendVerificationInput,
    request: Request,
    background_tasks: BackgroundTasks,
    service: Service,
):
    service.require_preauth(
        request.headers.get("origin"),
        request.cookies.get(PREAUTH_COOKIE),
        request.headers.get("x-csrf-token"),
        correlation(request),
    )
    message = await service.request_email_verification(
        data.email,
        client_ip(request),
        correlation(request),
        data.password.get_secret_value() if data.password else None,
    )
    if message is not None and service.firebase is None:
        background_tasks.add_task(
            service.deliver_email_verification, message, correlation(request)
        )
    return {"status": "accepted"}


@router.post("/auth/password/forgot")
async def forgot_password(
    data: EmailInput,
    request: Request,
    background_tasks: BackgroundTasks,
    service: Service,
):
    service.require_preauth(
        request.headers.get("origin"),
        request.cookies.get(PREAUTH_COOKIE),
        request.headers.get("x-csrf-token"),
        correlation(request),
    )
    message = await service.request_password_reset(
        data.email, client_ip(request), correlation(request)
    )
    if message is not None and service.firebase is None:
        background_tasks.add_task(
            service.deliver_password_reset, message, correlation(request)
        )
    return {"status": "accepted"}


@router.post("/auth/password/reset")
async def reset_password(
    data: PasswordResetInput,
    request: Request,
    response: Response,
    service: Service,
):
    service.require_preauth(
        request.headers.get("origin"),
        request.cookies.get(PREAUTH_COOKIE),
        request.headers.get("x-csrf-token"),
        correlation(request),
    )
    result = await service.reset_password(
        (data.oobCode or data.token).get_secret_value(),
        data.newPassword.get_secret_value(),
        correlation(request),
    )
    clear_session(response)
    return result


@router.post("/auth/password/reset/complete")
async def complete_password_reset(
    data: ResetCompletionInput, request: Request, response: Response, service: Service
):
    service.require_preauth(
        request.headers.get("origin"),
        request.cookies.get(PREAUTH_COOKIE),
        request.headers.get("x-csrf-token"),
        correlation(request),
    )
    result = await service.complete_firebase_password_reset(
        data.state, client_ip(request), correlation(request)
    )
    clear_session(response)
    return result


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


@router.post("/auth/google")
async def login_google(
    data: FirebaseIdentityInput, request: Request, response: Response, service: Service
):
    service.require_preauth(
        request.headers.get("origin"),
        request.cookies.get(PREAUTH_COOKIE),
        request.headers.get("x-csrf-token"),
        correlation(request),
    )
    issued = await service.login_google(
        data.idToken.get_secret_value(), client_ip(request), correlation(request)
    )
    return browser_session(service, issued, response)


@router.post("/auth/google/migrate")
async def migrate_google_account(
    data: FirebaseMigrationInput, request: Request, response: Response, service: Service
):
    service.require_preauth(
        request.headers.get("origin"),
        request.cookies.get(PREAUTH_COOKIE),
        request.headers.get("x-csrf-token"),
        correlation(request),
    )
    issued = await service.migrate_google_account(
        data.idToken.get_secret_value(),
        data.existingPassword.get_secret_value() if data.existingPassword else None,
        client_ip(request),
        correlation(request),
    )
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


@router.post("/auth/reauthenticate/google")
async def reauthenticate_google(
    data: FirebaseIdentityInput, request: Request, service: Service, identity: WritableOwner
):
    until = await service.reauthenticate_google(
        identity,
        data.idToken.get_secret_value(),
        client_ip(request),
        correlation(request),
    )
    return {"recentUntil": until.isoformat().replace("+00:00", "Z")}


@router.post("/auth/password/change")
async def change_password(
    data: PasswordChangeInput,
    request: Request,
    response: Response,
    service: Service,
    identity: RecentOwner,
):
    result = await service.change_password(
        identity,
        data.newPassword.get_secret_value(),
        client_ip(request),
        correlation(request),
        data.currentPassword.get_secret_value() if data.currentPassword else None,
    )
    clear_session(response)
    return result


@router.get("/users/me")
async def me(identity: Owner):
    return profile(identity.user)


@router.get("/auth/session")
async def session(identity: Owner, service: Service):
    data = identity.session
    now = now_utc()
    recent = service.recent_until(data)
    return {
        "expiresAt": data["expires_at"],
        "recentUntil": recent if recent and recent > now else None,
    }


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
