from __future__ import annotations

from functools import partial
from time import time
from typing import Any

import httpx
from anyio import to_thread
from email_validator import validate_email
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2.id_token import verify_firebase_token

from app.core.config import Settings
from app.core.errors import ApiError
from app.core.logging import logger

FIREBASE_AUTH_ORIGIN = "https://identitytoolkit.googleapis.com/v1"


class FirebaseAuthService:
    """Small server-side adapter for Firebase Authentication's REST API."""

    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None):
        if (
            settings.firebase_project_id is None
            or settings.firebase_web_api_key is None
            or settings.firebase_web_app_id is None
        ):
            raise ValueError("Firebase Authentication configuration is incomplete.")
        self.project_id = settings.firebase_project_id
        self.api_key = settings.firebase_web_api_key.get_secret_value()
        self.app_id = settings.firebase_web_app_id
        self.auth_domain = f"{self.project_id}.firebaseapp.com"
        self.public_app_url = settings.public_app_url
        self.recent_seconds = settings.auth_recent_seconds
        self.client = client or httpx.AsyncClient(timeout=httpx.Timeout(8.0))
        self._owns_client = client is None

    async def close(self) -> None:
        if self._owns_client:
            await self.client.aclose()

    def browser_config(self) -> dict[str, str]:
        return {
            "apiKey": self.api_key,
            "authDomain": self.auth_domain,
            "projectId": self.project_id,
            "appId": self.app_id,
        }

    async def _post(self, endpoint: str, payload: dict[str, Any], correlation: str) -> dict:
        try:
            response = await self.client.post(
                f"{FIREBASE_AUTH_ORIGIN}/{endpoint}",
                params={"key": self.api_key},
                json=payload,
            )
        except httpx.HTTPError:
            logger.warning("firebase_auth_unavailable", extra={"correlation_id": correlation})
            raise ApiError(
                503,
                "authentication_provider_unavailable",
                "Authentication is temporarily unavailable.",
                correlation=correlation,
            ) from None

        try:
            result = response.json()
        except ValueError:
            result = {}
        if response.is_success and isinstance(result, dict):
            if endpoint == "accounts:sendOobCode" and payload.get("requestType") in {
                "VERIFY_EMAIL",
                "PASSWORD_RESET",
            }:
                logger.info(
                    "firebase_email_action_accepted",
                    extra={
                        "correlation_id": correlation,
                        "request_type": payload["requestType"],
                    },
                )
            return result

        detail = result.get("error", {}) if isinstance(result, dict) else {}
        raw_code = detail.get("message", "") if isinstance(detail, dict) else ""
        code = raw_code.split(":", 1)[0].strip().upper()
        logger.warning(
            "firebase_auth_request_rejected",
            extra={"correlation_id": correlation, "provider_code": code[:48] or "unknown"},
        )
        if code in {
            "INVALID_PASSWORD",
            "EMAIL_NOT_FOUND",
            "INVALID_LOGIN_CREDENTIALS",
            "INVALID_ID_TOKEN",
            "USER_DISABLED",
            "USER_NOT_FOUND",
        }:
            raise ApiError(
                401,
                "invalid_credentials",
                "Email or password is incorrect.",
                correlation=correlation,
            )
        if code == "EMAIL_EXISTS":
            raise ApiError(
                409,
                "registration_unavailable",
                "Registration could not be completed.",
                correlation=correlation,
            )
        if code == "WEAK_PASSWORD":
            raise ApiError(
                422,
                "password_policy_rejected",
                "Choose a stronger passphrase.",
                correlation=correlation,
            )
        if code == "EMAIL_NOT_VERIFIED":
            raise ApiError(
                403,
                "email_unverified",
                "Verify your email address before signing in.",
                correlation=correlation,
            )
        if code in {"TOO_MANY_ATTEMPTS_TRY_LATER", "QUOTA_EXCEEDED"}:
            raise ApiError(
                429,
                "rate_limited",
                "Too many attempts. Wait before trying again.",
                correlation=correlation,
            )
        if code in {"INVALID_OOB_CODE", "EXPIRED_OOB_CODE", "EMAIL_ACTION_EXPIRED"}:
            raise ApiError(
                404,
                "authentication_action_unavailable",
                "This email action is invalid, expired, or already used.",
                correlation=correlation,
            )
        if code == "OPERATION_NOT_ALLOWED":
            raise ApiError(
                503,
                "authentication_provider_not_configured",
                "Email and password sign-in is not enabled for this Firebase project.",
                correlation=correlation,
            )
        raise ApiError(
            503,
            "authentication_provider_unavailable",
            "Authentication is temporarily unavailable.",
            correlation=correlation,
        )

    async def verify_id_token(self, token: str, correlation: str) -> dict:
        if not isinstance(token, str) or not token or len(token) > 8192:
            raise ApiError(
                401,
                "invalid_credentials",
                "Email or password is incorrect.",
                correlation=correlation,
            )

        try:
            claims = await to_thread.run_sync(
                partial(
                    verify_firebase_token,
                    token,
                    GoogleRequest(),
                    audience=self.project_id,
                    clock_skew_in_seconds=30,
                )
            )
        except (GoogleAuthError, ValueError, TypeError):
            logger.warning("firebase_token_rejected", extra={"correlation_id": correlation})
            raise ApiError(
                401,
                "invalid_credentials",
                "Email or password is incorrect.",
                correlation=correlation,
            ) from None

        uid = claims.get("sub")
        email = claims.get("email")
        expires = claims.get("exp")
        issued = claims.get("iat")
        authenticated = claims.get("auth_time")
        now = int(time())
        if (
            claims.get("iss") != f"https://securetoken.google.com/{self.project_id}"
            or claims.get("aud") != self.project_id
            or not isinstance(uid, str)
            or not uid
            or len(uid) > 128
            or not isinstance(email, str)
            or not isinstance(expires, int)
            or not isinstance(issued, int)
            or not isinstance(authenticated, int)
            or expires <= now - 30
            or issued > now + 30
            or authenticated > now + 30
            or type(claims.get("email_verified")) is not bool
        ):
            raise ApiError(
                401,
                "invalid_credentials",
                "Email or password is incorrect.",
                correlation=correlation,
            )
        try:
            claims["email"] = validate_email(email, check_deliverability=False).normalized
        except ValueError:
            raise ApiError(
                401,
                "invalid_credentials",
                "Email or password is incorrect.",
                correlation=correlation,
            ) from None
        return claims

    @staticmethod
    def provider_ids(claims: dict) -> list[str]:
        firebase = claims.get("firebase")
        identities = firebase.get("identities", {}) if isinstance(firebase, dict) else {}
        providers = set()
        if isinstance(firebase, dict) and firebase.get("sign_in_provider") == "password":
            providers.add("password")
        if isinstance(identities, dict) and "email" in identities:
            providers.add("password")
        if isinstance(firebase, dict) and firebase.get("sign_in_provider") == "google.com":
            providers.add("google.com")
        if isinstance(identities, dict) and "google.com" in identities:
            providers.add("google.com")
        return sorted(providers)

    async def verify_google_identity_token(
        self, token: str, correlation: str, *, require_recent: bool = False
    ) -> dict:
        claims = await self.verify_id_token(token, correlation)
        firebase = claims.get("firebase")
        identities = firebase.get("identities", {}) if isinstance(firebase, dict) else {}
        if (
            claims.get("email_verified") is not True
            or not isinstance(firebase, dict)
            or not (
                firebase.get("sign_in_provider") == "google.com"
                or (isinstance(identities, dict) and "google.com" in identities)
            )
            or (
                require_recent
                and claims["auth_time"] < int(time()) - self.recent_seconds
            )
        ):
            raise ApiError(
                401,
                "invalid_credentials",
                "Google sign-in could not be verified.",
                correlation=correlation,
            )
        return claims

    async def sign_up(self, email: str, password: str, correlation: str) -> dict:
        result = await self._post(
            "accounts:signUp",
            {"email": email, "password": password, "returnSecureToken": True},
            correlation,
        )
        result["claims"] = await self.verify_id_token(result.get("idToken", ""), correlation)
        return result

    async def sign_in(self, email: str, password: str, correlation: str) -> dict:
        result = await self._post(
            "accounts:signInWithPassword",
            {"email": email, "password": password, "returnSecureToken": True},
            correlation,
        )
        claims = await self.verify_id_token(result.get("idToken", ""), correlation)
        if claims.get("user_id", claims.get("sub")) != result.get("localId"):
            raise ApiError(
                401,
                "invalid_credentials",
                "Email or password is incorrect.",
                correlation=correlation,
            )
        result["claims"] = claims
        return result

    async def send_verification(self, id_token: str, correlation: str) -> None:
        await self._post(
            "accounts:sendOobCode",
            {
                "requestType": "VERIFY_EMAIL",
                "idToken": id_token,
                "continueUrl": f"{self.public_app_url}/login?emailVerified=1",
            },
            correlation,
        )

    async def resend_verification(self, email: str, password: str, correlation: str) -> bool:
        result = await self.sign_in(email, password, correlation)
        if result["claims"].get("email_verified"):
            return False
        await self.send_verification(result["idToken"], correlation)
        return True

    async def send_password_reset(self, email: str, state: str, correlation: str) -> None:
        await self._post(
            "accounts:sendOobCode",
            {
                "requestType": "PASSWORD_RESET",
                "email": email,
                "continueUrl": f"{self.public_app_url}/login?passwordReset=1#state={state}",
            },
            correlation,
        )

    async def change_password(
        self, id_token: str, new_password: str, correlation: str
    ) -> dict:
        return await self._post(
            "accounts:update",
            {"idToken": id_token, "password": new_password, "returnSecureToken": True},
            correlation,
        )
