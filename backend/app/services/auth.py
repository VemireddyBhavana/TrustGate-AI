import hmac
from dataclasses import dataclass
from datetime import datetime, timedelta
from secrets import token_urlsafe

from bson import ObjectId
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.core.config import Settings
from app.core.errors import ApiError
from app.db.auth import AuthStore, active_session
from app.schemas.accounts import LoginInput, ProfileUpdate, RegistrationInput
from app.security.passwords import Passwords
from app.security.tokens import MAX_ROTATIONS, OPAQUE, Tokens, now_utc, read_refresh, same_csrf
from app.services.email import DeliveryStatus, UnavailableEmailService
from app.services.firebase_auth import FirebaseAuthService

EMAIL_VERIFICATION_LIFETIME = timedelta(hours=24)
PASSWORD_RESET_LIFETIME = timedelta(minutes=30)
PASSWORD_RESET_STATE_LIFETIME = timedelta(days=1)
FIREBASE_LEGACY_RECOVERY_LIFETIME = timedelta(minutes=15)
AUTH_TOKEN_RETENTION = timedelta(days=2)


class _AuthTransitionAborted(Exception):
    """Abort a transaction when a single-use credential loses a race."""


@dataclass(frozen=True)
class Identity:
    user: dict
    session: dict

    def owned(self, criteria: dict) -> dict:
        """Add the verified owner ID to a fixed repository query."""
        return {**criteria, "owner_id": self.user["_id"]}


@dataclass(frozen=True)
class IssuedSession:
    user: dict
    session: dict
    refresh: str
    csrf: str


def unauthorized(correlation, *, login=False):
    if login:
        return ApiError(
            401, "invalid_credentials", "Email or password is incorrect.", correlation=correlation
        )
    return ApiError(401, "authentication_required", "Sign in to continue.", correlation=correlation)


def csrf_error(correlation):
    return ApiError(403, "csrf_failed", "Refresh the page and try again.", correlation=correlation)


class AuthService:
    def __init__(
        self, store: AuthStore, settings: Settings, email: UnavailableEmailService | None = None
    ):
        self.store = store
        self.settings = settings
        self.tokens = Tokens(settings)
        self.passwords = Passwords()
        self.email = email or UnavailableEmailService()
        self.firebase = (
            FirebaseAuthService(settings) if settings.auth_provider == "firebase" else None
        )
        self.dummy_hash: str | None = None

    async def initialize(self):
        await self.store.initialize()
        if self.dummy_hash is None:
            self.dummy_hash = await self.passwords.hash(token_urlsafe(32))

    async def close(self):
        if self.firebase is not None:
            await self.firebase.close()

    def require_origin(self, origin, correlation):
        if origin not in self.settings.auth_browser_origins:
            raise csrf_error(correlation)

    def require_preauth(self, origin, cookie, header, correlation):
        self.require_origin(origin, correlation)
        if not same_csrf(cookie, header) or not self.tokens.valid_preauth(cookie):
            raise csrf_error(correlation)

    def require_session_csrf(self, session, cookie, header, correlation):
        if (
            not same_csrf(cookie, header)
            or not OPAQUE.fullmatch(cookie)
            or not hmac.compare_digest(
                session["csrf_digest"],
                self.tokens.digest("csrf", cookie),
            )
        ):
            raise csrf_error(correlation)

    async def throttle(self, action, dimension, value, maximum, correlation, *, owner=None):
        now = int(now_utc().timestamp())
        window = self.settings.auth_rate_window
        expires = (now // window + 1) * window
        key = self.tokens.digest("rate", f"{action}:{dimension}:{value}:{expires}")
        hits = await self.store.rate_count(key, expires)
        if hits > maximum:
            if hits == maximum + 1:
                await self.store.audit(
                    "rate_limited", correlation, owner=owner, outcome="failure", reason=action
                )
            raise ApiError(
                429,
                "rate_limited",
                "Too many attempts. Wait and try again.",
                headers={"Retry-After": str(max(1, expires - now))},
                correlation=correlation,
            )

    async def register(self, data: RegistrationInput, ip, correlation):
        if self.firebase is not None:
            return await self._register_firebase(data, ip, correlation)
        await self.throttle("register", "ip", ip, self.settings.auth_register_limit, correlation)
        now = now_utc()
        user = {
            "_id": ObjectId(),
            "email_normalized": data.email,
            "display_name": data.displayName,
            "locale": data.locale,
            "email_verified": False,
            "security_alerts_enabled": False,
            "status": "active",
            "auth_version": 1,
            "guard_version": 0,
            "schema_version": 1,
            "created_at": now,
            "updated_at": now,
            "password_hash": await self.passwords.hash(data.password.get_secret_value()),
        }
        token, token_record = self._new_auth_token(user, "email_verification", now)

        async def create(tx):
            await self.store.users.insert_one(user, session=tx)
            await self.store.tokens.insert_one(token_record, session=tx)
            await self.store.audit(
                "account_registered",
                correlation,
                owner=user["_id"],
                target=user["_id"],
                target_type="user",
                tx=tx,
            )
            await self.store.audit(
                "email_verification_requested",
                correlation,
                owner=user["_id"],
                target=user["_id"],
                target_type="user",
                tx=tx,
            )

        try:
            await self.store.transaction(create)
        except DuplicateKeyError:
            await self.store.audit(
                "registration_failed", correlation, outcome="failure", reason="duplicate"
            )
            raise ApiError(
                409,
                "registration_unavailable",
                "Registration could not be completed.",
                correlation=correlation,
            ) from None
        delivery = await self.email.send_verification(
            user["email_normalized"],
            user["display_name"],
            token,
            f"verify/{token_record['_id']}",
            correlation,
        )
        return {"status": "registered", "verificationEmail": delivery}

    async def _register_firebase(self, data: RegistrationInput, ip, correlation):
        await self.throttle("register", "ip", ip, self.settings.auth_register_limit, correlation)
        if await self.store.users.find_one({"email_normalized": data.email}) is not None:
            raise ApiError(
                409,
                "account_linking_required",
                (
                    "An account already uses this address. Sign in with its existing credentials "
                    "to link it securely."
                ),
                correlation=correlation,
            )
        result = await self.firebase.sign_up(
            data.email, data.password.get_secret_value(), correlation
        )
        claims = result["claims"]
        uid = claims["sub"]
        try:
            await self.firebase.send_verification(result["idToken"], correlation)
            delivery = "requested"
        except ApiError:
            delivery = "failed"

        now = now_utc()
        user = {
            "_id": ObjectId(),
            "email_normalized": data.email,
            "display_name": data.displayName,
            "locale": data.locale,
            "email_verified": False,
            "security_alerts_enabled": False,
            "status": "active",
            "auth_version": 1,
            "guard_version": 0,
            "schema_version": 1,
            "created_at": now,
            "updated_at": now,
            "auth_provider": "firebase",
            "firebase_uid": uid,
            "firebase_providers": self.firebase.provider_ids(claims),
        }
        existing = await self.store.users.find_one({"email_normalized": data.email})
        if existing is None:

            async def create(tx):
                await self.store.users.insert_one(user, session=tx)
                await self.store.audit(
                    "account_registered",
                    correlation,
                    owner=user["_id"],
                    target=user["_id"],
                    target_type="user",
                    tx=tx,
                )
                await self.store.audit(
                    "email_verification_requested",
                    correlation,
                    owner=user["_id"],
                    target=user["_id"],
                    target_type="user",
                    tx=tx,
                )

            try:
                await self.store.transaction(create)
            except DuplicateKeyError:
                # A concurrent registration may have inserted the local profile.
                pass
        return {"status": "registered", "verificationEmail": delivery}

    async def login(self, data: LoginInput, ip, correlation) -> IssuedSession:
        if self.firebase is not None:
            return await self._login_firebase(data, ip, correlation)
        await self.throttle("login", "ip", ip, self.settings.auth_ip_limit, correlation)
        await self.throttle(
            "login", "account", data.email, self.settings.auth_login_limit, correlation
        )
        user = await self.store.users.find_one({"email_normalized": data.email})
        password = data.password.get_secret_value()
        ok, rehash = await self.passwords.verify(
            user.get("password_hash", self.dummy_hash) if user else self.dummy_hash, password
        )
        if not user or not ok or user["status"] != "active":
            await self.store.audit(
                "login_failed",
                correlation,
                owner=user["_id"] if user else None,
                outcome="failure",
                reason="credentials",
            )
            raise unauthorized(correlation, login=True)
        if self.email.configured and not user["email_verified"]:
            await self.store.audit(
                "login_blocked",
                correlation,
                owner=user["_id"],
                target=user["_id"],
                target_type="user",
                outcome="failure",
                reason="email_unverified",
            )
            raise unauthorized(correlation, login=True)
        new_hash = await self.passwords.hash(password) if rehash else None
        sid, secret, csrf = ObjectId(), token_urlsafe(32), token_urlsafe(32)

        async def create(tx):
            now = now_utc()
            updates = {"last_login_at": now, "updated_at": now}
            if new_hash:
                updates["password_hash"] = new_hash
            current = await self.store.fence_account(user, tx, updates)
            if current is None:
                return None
            older = (
                await self.store.sessions.find(
                    {"owner_id": user["_id"], **active_session(now)},
                    session=tx,
                )
                .sort([("last_activity_at", -1), ("_id", -1)])
                .skip(4)
                .to_list()
            )
            for row in older:
                await self._revoke(current["_id"], row["_id"], now, "session_cap", correlation, tx)
            session = {
                "_id": sid,
                "owner_id": current["_id"],
                "auth_version": current["auth_version"],
                "schema_version": 1,
                "expires_at": now + timedelta(seconds=self.settings.auth_session_seconds),
                "created_at": now,
                "last_activity_at": now,
                "generation": 0,
                "spent_digests": [],
                "refresh_digest": self.tokens.digest("refresh", secret),
                "csrf_digest": self.tokens.digest("csrf", csrf),
            }
            await self.store.sessions.insert_one(session, session=tx)
            for event in ("login_succeeded", "session_created"):
                await self.store.audit(
                    event,
                    correlation,
                    owner=current["_id"],
                    target=sid,
                    target_type="session",
                    tx=tx,
                )
            return IssuedSession(current, session, f"{sid}.{secret}", csrf)

        result = await self.store.transaction(create)
        if result is None:
            await self.store.audit(
                "login_failed",
                correlation,
                owner=user["_id"],
                outcome="failure",
                reason="account_changed",
            )
            raise unauthorized(correlation, login=True)
        return result

    async def _login_firebase(self, data: LoginInput, ip, correlation) -> IssuedSession:
        await self.throttle("login", "ip", ip, self.settings.auth_ip_limit, correlation)
        await self.throttle(
            "login", "account", data.email, self.settings.auth_login_limit, correlation
        )
        password = data.password.get_secret_value()
        try:
            result = await self.firebase.sign_in(data.email, password, correlation)
        except ApiError as error:
            if error.status != 401:
                raise
            migrated = await self._migrate_legacy_firebase_account(
                data.email, password, correlation
            )
            if migrated:
                raise ApiError(
                    403,
                    "email_unverified",
                    "A verification message may have been sent. "
                    "Verify your address before signing in.",
                    correlation=correlation,
                ) from None
            raise unauthorized(correlation, login=True) from None

        claims = result["claims"]
        if not claims.get("email_verified"):
            try:
                await self.firebase.send_verification(result["idToken"], correlation)
            except ApiError:
                pass
            await self.store.audit(
                "login_blocked",
                correlation,
                outcome="failure",
                reason="email_unverified",
            )
            raise ApiError(
                403,
                "email_unverified",
                "Verify your email address before signing in. "
                "A verification message may have been sent.",
                correlation=correlation,
            )

        try:
            user = await self._ensure_firebase_user(claims, correlation)
        except ApiError as error:
            if error.code != "account_linking_required":
                raise
            user = await self._migrate_firebase_identity(
                data.email, password, claims, correlation
            )
            if user is None:
                raise error from None
        return await self._create_firebase_session(user, correlation)

    async def login_google(self, id_token: str, ip: str, correlation: str) -> IssuedSession:
        await self.throttle("login", "ip", ip, self.settings.auth_ip_limit, correlation)
        claims = await self.firebase.verify_google_identity_token(
            id_token, correlation, require_recent=True
        )
        user = await self._ensure_firebase_user(claims, correlation)
        return await self._create_firebase_session(user, correlation)

    async def migrate_google_account(
        self, id_token: str, existing_password: str | None, ip: str, correlation: str
    ) -> IssuedSession:
        await self.throttle("login", "ip", ip, self.settings.auth_ip_limit, correlation)
        claims = await self.firebase.verify_google_identity_token(
            id_token, correlation, require_recent=True
        )
        user = await self._migrate_firebase_identity(
            claims["email"], existing_password, claims, correlation
        )
        if user is None:
            raise unauthorized(correlation, login=True)
        return await self._create_firebase_session(user, correlation)

    async def _migrate_legacy_firebase_account(
        self, email: str, password: str, correlation: str
    ) -> bool:
        user = await self.store.users.find_one({"email_normalized": email})
        if (
            user is None
            or user.get("auth_provider") == "firebase"
            or "password_hash" not in user
            or user.get("status") != "active"
        ):
            return False
        valid, _ = await self.passwords.verify(user["password_hash"], password)
        if not valid:
            return False

        try:
            result = await self.firebase.sign_up(email, password, correlation)
        except ApiError as error:
            if error.status == 409:
                return False
            raise
        uid = result["claims"]["sub"]
        try:
            await self.firebase.send_verification(result["idToken"], correlation)
        except ApiError:
            pass

        async def migrate(tx):
            now = now_utc()
            updated = await self.store.users.find_one_and_update(
                {
                    "_id": user["_id"],
                    "status": "active",
                    "auth_version": user["auth_version"],
                    "password_hash": user["password_hash"],
                    "firebase_uid": {"$exists": False},
                },
                {
                    "$set": {
                        "firebase_uid": uid,
                        "auth_provider": "firebase",
                        "firebase_providers": self.firebase.provider_ids(result["claims"]),
                        "email_verified": False,
                        "updated_at": now,
                    },
                    "$unset": {"password_hash": ""},
                    "$inc": {"auth_version": 1, "guard_version": 1},
                },
                session=tx,
                return_document=ReturnDocument.AFTER,
            )
            if updated is None:
                return False
            sessions = await self.store.sessions.find(
                {"owner_id": user["_id"], **active_session(now)}, session=tx
            ).to_list()
            for session in sessions:
                await self._revoke(
                    user["_id"], session["_id"], now, "firebase_migration", correlation, tx
                )
            await self.store.tokens.update_many(
                {"owner_id": user["_id"], "status": "pending"},
                {"$set": {"status": "revoked"}},
                session=tx,
            )
            await self.store.audit(
                "firebase_identity_migration_started",
                correlation,
                owner=user["_id"],
                target=user["_id"],
                target_type="user",
                tx=tx,
            )
            return True

        return await self.store.transaction(migrate)

    async def _migrate_firebase_identity(
        self, email: str, password: str | None, claims: dict, correlation: str
    ) -> dict | None:
        user = await self.store.users.find_one({"email_normalized": email, "status": "active"})
        if (
            user is None
            or user.get("auth_provider") == "firebase"
            or "password_hash" not in user
            or user.get("firebase_uid")
            or claims.get("email") != email
            or claims.get("email_verified") is not True
        ):
            return None
        valid = False
        if password is not None:
            valid, _ = await self.passwords.verify(user["password_hash"], password)
        recovery_grant = None
        if not valid:
            recovery_grant = await self.store.tokens.find_one(
                {
                    "owner_id": user["_id"],
                    "auth_version": user["auth_version"],
                    "purpose": "firebase_legacy_recovery",
                    "status": "pending",
                    "expires_at": {"$gt": now_utc()},
                }
            )
        if not valid and recovery_grant is None:
            return None
        uid = claims["sub"]

        async def migrate(tx):
            now = now_utc()
            updated = await self.store.users.find_one_and_update(
                {
                    "_id": user["_id"],
                    "status": "active",
                    "auth_version": user["auth_version"],
                    "password_hash": user["password_hash"],
                    "firebase_uid": {"$exists": False},
                },
                {
                    "$set": {
                        "firebase_uid": uid,
                        "auth_provider": "firebase",
                        "firebase_providers": self.firebase.provider_ids(claims),
                        "email_verified": True,
                        "updated_at": now,
                    },
                    "$unset": {"password_hash": ""},
                    "$inc": {"auth_version": 1, "guard_version": 1},
                },
                session=tx,
                return_document=ReturnDocument.AFTER,
            )
            if updated is None:
                return None
            if recovery_grant is not None:
                consumed = await self.store.tokens.update_one(
                    {
                        "_id": recovery_grant["_id"],
                        "owner_id": user["_id"],
                        "auth_version": user["auth_version"],
                        "purpose": "firebase_legacy_recovery",
                        "status": "pending",
                        "expires_at": {"$gt": now},
                    },
                    {"$set": {"status": "consumed"}},
                    session=tx,
                )
                if consumed.modified_count != 1:
                    raise _AuthTransitionAborted
            sessions = await self.store.sessions.find(
                {"owner_id": user["_id"], **active_session(now)}, session=tx
            ).to_list()
            for session in sessions:
                await self._revoke(
                    user["_id"], session["_id"], now, "firebase_identity_migrated", correlation, tx
                )
            await self.store.tokens.update_many(
                {"owner_id": user["_id"], "status": "pending"},
                {"$set": {"status": "revoked"}},
                session=tx,
            )
            await self.store.audit(
                "firebase_identity_migrated",
                correlation,
                owner=user["_id"],
                target=user["_id"],
                target_type="user",
                tx=tx,
            )
            return updated

        try:
            return await self.store.transaction(migrate)
        except _AuthTransitionAborted:
            return None
        except DuplicateKeyError:
            return None

    async def _ensure_firebase_user(self, claims: dict, correlation: str) -> dict:
        email = claims["email"]
        uid = claims["sub"]
        existing = await self.store.users.find_one(
            {"firebase_uid": uid, "status": "active"}
        )
        if existing is None:
            existing = await self.store.users.find_one({"email_normalized": email})
            if existing is not None:
                legacy_password_account = (
                    existing.get("status") == "active"
                    and existing.get("auth_provider", "local") == "local"
                    and not existing.get("firebase_uid")
                    and isinstance(existing.get("password_hash"), str)
                )
                code = (
                    "account_linking_required"
                    if legacy_password_account
                    else "firebase_identity_conflict"
                )
                message = (
                    "Verify the existing TrustGate account once to link this Google identity."
                    if legacy_password_account
                    else "This TrustGate account is associated with a different identity. "
                    "Use its existing sign-in method or account recovery."
                )
                raise ApiError(
                    409,
                    code,
                    message,
                    correlation=correlation,
                )
        if existing is not None:
            if (
                existing.get("auth_provider") != "firebase"
                or existing.get("firebase_uid") != uid
                or existing.get("status") != "active"
                or claims.get("email_verified") is not True
            ):
                raise unauthorized(correlation, login=True)
            provider_ids = self.firebase.provider_ids(claims)
            email_changed = existing.get("email_normalized") != email
            if (
                not existing.get("email_verified")
                or existing.get("firebase_providers", []) != provider_ids
                or email_changed
            ):
                now = now_utc()
                changed_verification = not existing.get("email_verified")
                async def synchronize(tx):
                    increments = {"guard_version": 1}
                    if email_changed:
                        increments["auth_version"] = 1
                    verified = await self.store.users.find_one_and_update(
                        {
                            "_id": existing["_id"],
                            "firebase_uid": uid,
                            "auth_provider": "firebase",
                            "status": "active",
                            "auth_version": existing["auth_version"],
                        },
                        {
                            "$set": {
                                "email_normalized": email,
                                "email_verified": True,
                                "firebase_providers": provider_ids,
                                "updated_at": now,
                            },
                            "$inc": increments,
                        },
                        session=tx,
                        return_document=ReturnDocument.AFTER,
                    )
                    if verified is None:
                        return None
                    if email_changed:
                        sessions = await self.store.sessions.find(
                            {"owner_id": existing["_id"], **active_session(now)}, session=tx
                        ).to_list()
                        for session in sessions:
                            await self._revoke(
                                existing["_id"],
                                session["_id"],
                                now,
                                "firebase_email_changed",
                                correlation,
                                tx,
                            )
                        await self.store.tokens.update_many(
                            {"owner_id": existing["_id"], "status": "pending"},
                            {"$set": {"status": "revoked"}},
                            session=tx,
                        )
                    if changed_verification:
                        await self.store.audit(
                            "email_verification_succeeded",
                            correlation,
                            owner=existing["_id"],
                            target=existing["_id"],
                            target_type="user",
                            tx=tx,
                        )
                    await self.store.audit(
                        "firebase_profile_synchronized",
                        correlation,
                        owner=existing["_id"],
                        target=existing["_id"],
                        target_type="user",
                        tx=tx,
                    )
                    return verified

                try:
                    verified = await self.store.transaction(synchronize)
                except DuplicateKeyError:
                    raise unauthorized(correlation, login=True) from None
                if verified is None:
                    raise unauthorized(correlation, login=True)
                return verified
            return existing
        now = now_utc()
        user = {
            "_id": ObjectId(),
            "email_normalized": email,
            "display_name": (claims.get("name") or email.partition("@")[0])[:80],
            "locale": "en",
            "email_verified": True,
            "security_alerts_enabled": False,
            "status": "active",
            "auth_version": 1,
            "guard_version": 0,
            "schema_version": 1,
            "created_at": now,
            "updated_at": now,
            "auth_provider": "firebase",
            "firebase_uid": uid,
            "firebase_providers": self.firebase.provider_ids(claims),
        }
        async def sync(tx):
            await self.store.users.insert_one(user, session=tx)
            await self.store.audit(
                "firebase_identity_registered",
                correlation,
                owner=user["_id"],
                target=user["_id"],
                target_type="user",
                tx=tx,
            )
            return user

        try:
            result = await self.store.transaction(sync)
        except DuplicateKeyError:
            result = None
        if result is None:
            raise unauthorized(correlation, login=True)
        return result

    async def _create_firebase_session(self, user: dict, correlation: str) -> IssuedSession:
        sid, secret, csrf = ObjectId(), token_urlsafe(32), token_urlsafe(32)

        async def create(tx):
            now = now_utc()
            current = await self.store.fence_account(
                user, tx, {"last_login_at": now, "updated_at": now}
            )
            if current is None:
                return None
            older = (
                await self.store.sessions.find(
                    {"owner_id": current["_id"], **active_session(now)}, session=tx
                )
                .sort([("last_activity_at", -1), ("_id", -1)])
                .skip(4)
                .to_list()
            )
            for row in older:
                await self._revoke(
                    current["_id"], row["_id"], now, "session_cap", correlation, tx
                )
            session = {
                "_id": sid,
                "owner_id": current["_id"],
                "auth_version": current["auth_version"],
                "schema_version": 1,
                "expires_at": now + timedelta(seconds=self.settings.auth_session_seconds),
                "created_at": now,
                "last_activity_at": now,
                "generation": 0,
                "spent_digests": [],
                "refresh_digest": self.tokens.digest("refresh", secret),
                "csrf_digest": self.tokens.digest("csrf", csrf),
            }
            await self.store.sessions.insert_one(session, session=tx)
            for event in ("login_succeeded", "session_created"):
                await self.store.audit(
                    event,
                    correlation,
                    owner=current["_id"],
                    target=sid,
                    target_type="session",
                    tx=tx,
                )
            return IssuedSession(current, session, f"{sid}.{secret}", csrf)

        result = await self.store.transaction(create)
        if result is None:
            raise unauthorized(correlation, login=True)
        return result

    def _new_auth_token(
        self, user: dict, purpose: str, now, *, raw_token: str | None = None
    ) -> tuple[str, dict]:
        lifetime = (
            EMAIL_VERIFICATION_LIFETIME
            if purpose == "email_verification"
            else PASSWORD_RESET_STATE_LIFETIME
            if purpose == "password_reset_completion"
            else FIREBASE_LEGACY_RECOVERY_LIFETIME
            if purpose == "firebase_legacy_recovery"
            else PASSWORD_RESET_LIFETIME
        )
        token = raw_token or token_urlsafe(32)
        expires = now + lifetime
        row = {
            "_id": ObjectId(),
            "owner_id": user["_id"],
            "auth_version": user["auth_version"],
            "purpose": purpose,
            "token_digest": self.tokens.digest(purpose, token),
            "status": "pending",
            "created_at": now,
            "expires_at": expires,
            "purge_at": expires + AUTH_TOKEN_RETENTION,
            "schema_version": 1,
        }
        return token, row

    async def request_email_verification(
        self, email: str, ip: str, correlation: str, password: str | None = None
    ):
        await self.throttle(
            "email_verify_request", "ip", ip, self.settings.auth_email_limit, correlation
        )
        await self.throttle(
            "email_verify_request", "email", email, self.settings.auth_email_limit, correlation
        )
        if self.firebase is not None:
            if password is None:
                raise ApiError(
                    422,
                    "password_required",
                    "Enter the account password to request another verification email.",
                    correlation=correlation,
                )
            await self.firebase.resend_verification(email, password, correlation)
            return {"provider": "firebase"}
        user = await self.store.users.find_one(
            {"email_normalized": email, "status": "active", "email_verified": False}
        )
        if user is None:
            return None
        now = now_utc()
        token, row = self._new_auth_token(user, "email_verification", now)

        async def issue(tx):
            current = await self.store.users.find_one(
                {
                    "_id": user["_id"],
                    "status": "active",
                    "auth_version": user["auth_version"],
                    "email_verified": False,
                },
                session=tx,
            )
            if current is None or await self.store.fence_account(user, tx) is None:
                return None
            await self.store.tokens.update_many(
                {
                    "owner_id": user["_id"],
                    "purpose": "email_verification",
                    "status": "pending",
                },
                {"$set": {"status": "revoked"}},
                session=tx,
            )
            await self.store.tokens.insert_one(row, session=tx)
            await self.store.audit(
                "email_verification_requested",
                correlation,
                owner=user["_id"],
                target=user["_id"],
                target_type="user",
                tx=tx,
            )
            return {
                "email": current["email_normalized"],
                "displayName": current["display_name"],
                "token": token,
                "idempotencyKey": f"verify/{row['_id']}",
            }

        return await self.store.transaction(issue)

    async def deliver_email_verification(self, message: dict, correlation: str) -> DeliveryStatus:
        return await self.email.send_verification(
            message["email"],
            message["displayName"],
            message["token"],
            message["idempotencyKey"],
            correlation,
        )

    async def verify_email(self, raw_token: str, ip: str, correlation: str) -> dict[str, str]:
        await self.throttle("email_verify_confirm", "ip", ip, 10, correlation)
        if self.firebase is not None:
            raise ApiError(
                410,
                "firebase_hosted_action_required",
                "Complete email verification on Firebase's hosted action page, then sign in.",
                correlation=correlation,
            )

        token_digest = self.tokens.digest("email_verification", raw_token)

        async def consume(tx):
            now = now_utc()
            token = await self.store.tokens.find_one(
                {
                    "token_digest": token_digest,
                    "purpose": "email_verification",
                    "status": "pending",
                    "expires_at": {"$gt": now},
                },
                session=tx,
            )
            if token is None:
                return None
            user = await self.store.users.find_one(
                {
                    "_id": token["owner_id"],
                    "status": "active",
                    "auth_version": token["auth_version"],
                    "email_verified": False,
                },
                session=tx,
            )
            if user is None:
                return None
            consumed = await self.store.tokens.update_one(
                {
                    "_id": token["_id"],
                    "token_digest": token_digest,
                    "status": "pending",
                    "expires_at": {"$gt": now},
                },
                {"$set": {"status": "consumed"}},
                session=tx,
            )
            if consumed.modified_count != 1:
                raise ApiError(
                    404,
                    "email_verification_unavailable",
                    "This verification link is unavailable or expired.",
                    correlation=correlation,
                )
            updated = await self.store.users.find_one_and_update(
                {
                    "_id": user["_id"],
                    "status": "active",
                    "auth_version": token["auth_version"],
                    "password_hash": user["password_hash"],
                    "email_verified": False,
                },
                {
                    "$set": {"email_verified": True, "updated_at": now},
                    "$inc": {"guard_version": 1},
                },
                session=tx,
                return_document=ReturnDocument.AFTER,
            )
            if updated is None:
                raise ApiError(
                    404,
                    "email_verification_unavailable",
                    "This verification link is unavailable or expired.",
                    correlation=correlation,
                )
            await self.store.audit(
                "email_verification_succeeded",
                correlation,
                owner=user["_id"],
                target=user["_id"],
                target_type="user",
                tx=tx,
            )
            return updated, token["_id"]

        result = await self.store.transaction(consume)
        if result is None:
            raise ApiError(
                404,
                "email_verification_unavailable",
                "This verification link is unavailable or expired.",
                correlation=correlation,
            )
        user, token_id = result
        welcome = await self.email.send_welcome(
            user["email_normalized"],
            user["display_name"],
            f"welcome/{user['_id']}/{token_id}",
            correlation,
        )
        return {"status": "verified", "welcomeEmail": welcome}

    async def request_password_reset(self, email: str, ip: str, correlation: str):
        await self.throttle("password_reset", "ip", ip, self.settings.auth_email_limit, correlation)
        await self.throttle(
            "password_reset", "email", email, self.settings.auth_email_limit, correlation
        )
        if self.firebase is not None:
            user = await self.store.users.find_one(
                {
                    "email_normalized": email,
                    "status": "active",
                }
            )
            if user is None:
                await self.store.audit(
                    "password_reset_requested",
                    correlation,
                    outcome="success",
                    reason="no_account",
                )
                return None
            state = token_urlsafe(32)
            _, state_row = self._new_auth_token(
                user, "password_reset_completion", now_utc(), raw_token=state
            )

            async def issue_state(tx):
                current = await self.store.users.find_one(
                    {
                        "_id": user["_id"],
                        "email_normalized": email,
                        "status": "active",
                        "auth_version": user["auth_version"],
                    },
                    session=tx,
                )
                if current is None:
                    return False
                await self.store.tokens.update_many(
                    {
                        "owner_id": user["_id"],
                        "purpose": {
                            "$in": ["password_reset_completion", "firebase_legacy_recovery"]
                        },
                        "status": "pending",
                    },
                    {"$set": {"status": "revoked"}},
                    session=tx,
                )
                await self.store.tokens.insert_one(state_row, session=tx)
                await self.store.audit(
                    "password_reset_requested",
                    correlation,
                    owner=user["_id"],
                    target=user["_id"],
                    target_type="user",
                    tx=tx,
                )
                return True

            if not await self.store.transaction(issue_state):
                return None
            try:
                await self.firebase.send_password_reset(email, state, correlation)
            except ApiError as error:
                await self.store.tokens.update_one(
                    {
                        "_id": state_row["_id"],
                        "status": "pending",
                    },
                    {"$set": {"status": "revoked"}},
                )
                if error.status not in {401, 404}:
                    raise
                await self.store.audit(
                    "password_reset_requested",
                    correlation,
                    outcome="success",
                    reason="no_account",
                )
                return None
            return {"provider": "firebase"}
        user = await self.store.users.find_one({"email_normalized": email, "status": "active"})
        if user is None:
            await self.store.audit(
                "password_reset_requested", correlation, outcome="success", reason="no_account"
            )
            return None
        now = now_utc()
        token, row = self._new_auth_token(user, "password_reset", now)

        async def issue(tx):
            current = await self.store.users.find_one(
                {
                    "_id": user["_id"],
                    "status": "active",
                    "auth_version": user["auth_version"],
                },
                session=tx,
            )
            if current is None:
                return None
            await self.store.tokens.update_many(
                {"owner_id": user["_id"], "purpose": "password_reset", "status": "pending"},
                {"$set": {"status": "revoked"}},
                session=tx,
            )
            await self.store.tokens.insert_one(row, session=tx)
            await self.store.audit(
                "password_reset_requested",
                correlation,
                owner=user["_id"],
                target=user["_id"],
                target_type="user",
                tx=tx,
            )
            return {
                "email": current["email_normalized"],
                "displayName": current["display_name"],
                "token": token,
                "idempotencyKey": f"reset/{row['_id']}",
            }

        return await self.store.transaction(issue)

    async def deliver_password_reset(self, message: dict, correlation: str) -> DeliveryStatus:
        return await self.email.send_password_reset(
            message["email"],
            message["displayName"],
            message["token"],
            message["idempotencyKey"],
            correlation,
        )

    async def reset_password(
        self, raw_token: str, new_password: str, correlation: str
    ) -> dict[str, str]:
        if self.firebase is not None:
            raise ApiError(
                410,
                "firebase_hosted_action_required",
                "Use the password reset page opened from Firebase's email link.",
                correlation=correlation,
            )
        await self.throttle("password_reset_confirm", "token", raw_token, 10, correlation)
        password_hash = await self.passwords.hash(new_password)
        token_digest = self.tokens.digest("password_reset", raw_token)

        async def reset(tx):
            now = now_utc()
            token = await self.store.tokens.find_one(
                {
                    "token_digest": token_digest,
                    "purpose": "password_reset",
                    "status": "pending",
                    "expires_at": {"$gt": now},
                },
                session=tx,
            )
            if token is None:
                return None
            user = await self.store.users.find_one(
                {
                    "_id": token["owner_id"],
                    "status": "active",
                    "auth_version": token["auth_version"],
                },
                session=tx,
            )
            if user is None:
                return None
            updated = await self.store.users.find_one_and_update(
                {
                    "_id": user["_id"],
                    "status": "active",
                    "auth_version": token["auth_version"],
                    "password_hash": user["password_hash"],
                },
                {
                    "$set": {
                        "password_hash": password_hash,
                        "auth_version": token["auth_version"] + 1,
                        "updated_at": now,
                    },
                    "$inc": {"guard_version": 1},
                },
                session=tx,
                return_document=ReturnDocument.AFTER,
            )
            if updated is None:
                return None
            consumed = await self.store.tokens.update_one(
                {
                    "_id": token["_id"],
                    "token_digest": token_digest,
                    "status": "pending",
                    "expires_at": {"$gt": now},
                },
                {"$set": {"status": "consumed"}},
                session=tx,
            )
            if consumed.modified_count != 1:
                raise ApiError(
                    404,
                    "password_reset_unavailable",
                    "This reset link is unavailable or expired.",
                    correlation=correlation,
                )
            await self.store.tokens.update_many(
                {
                    "owner_id": user["_id"],
                    "status": "pending",
                    "_id": {"$ne": token["_id"]},
                },
                {"$set": {"status": "revoked"}},
                session=tx,
            )
            sessions = await self.store.sessions.find(
                {"owner_id": user["_id"], **active_session(now)}, session=tx
            ).to_list()
            for session in sessions:
                await self._revoke(
                    user["_id"], session["_id"], now, "password_reset", correlation, tx
                )
            await self.store.audit(
                "password_reset_completed",
                correlation,
                owner=user["_id"],
                target=user["_id"],
                target_type="user",
                tx=tx,
            )
            return updated, token["_id"]

        result = await self.store.transaction(reset)
        if result is None:
            raise ApiError(
                404,
                "password_reset_unavailable",
                "This reset link is unavailable or expired.",
                correlation=correlation,
            )
        user, token_id = result
        notification = await self.email.send_security_notice(
            user["email_normalized"],
            user["display_name"],
            "password_reset",
            f"password-reset-notice/{token_id}",
            correlation,
        )
        return {"status": "password_changed", "notificationStatus": notification}

    async def complete_firebase_password_reset(
        self, state: str, ip: str, correlation: str
    ) -> dict[str, str]:
        await self.throttle("password_reset_complete", "ip", ip, 10, correlation)
        token_digest = self.tokens.digest("password_reset_completion", state)

        async def consume(tx):
            now = now_utc()
            token = await self.store.tokens.find_one(
                {
                    "token_digest": token_digest,
                    "purpose": "password_reset_completion",
                    "status": "pending",
                    "expires_at": {"$gt": now},
                },
                session=tx,
            )
            if token is None:
                return None
            user = await self.store.users.find_one(
                {
                    "_id": token["owner_id"],
                    "status": "active",
                    "auth_version": token["auth_version"],
                },
                session=tx,
            )
            if user is None:
                return None
            is_firebase_user = (
                user.get("auth_provider") == "firebase" and bool(user.get("firebase_uid"))
            )
            is_legacy_user = (
                user.get("auth_provider", "local") == "local"
                and "password_hash" in user
                and not user.get("firebase_uid")
            )
            if not (is_firebase_user or is_legacy_user):
                return None
            user_filter = {
                "_id": user["_id"],
                "status": "active",
                "auth_version": token["auth_version"],
                "firebase_uid": user["firebase_uid"]
                if is_firebase_user
                else {"$exists": False},
            }
            if "auth_provider" in user:
                user_filter["auth_provider"] = user["auth_provider"]
            else:
                user_filter["auth_provider"] = {"$exists": False}
            if is_legacy_user:
                user_filter["password_hash"] = user["password_hash"]
            updated = await self.store.users.find_one_and_update(
                user_filter,
                {
                    "$set": {
                        "auth_version": token["auth_version"] + 1,
                        "updated_at": now,
                    },
                    "$inc": {"guard_version": 1},
                },
                session=tx,
                return_document=ReturnDocument.AFTER,
            )
            if updated is None:
                return None
            consumed = await self.store.tokens.update_one(
                {
                    "_id": token["_id"],
                    "token_digest": token_digest,
                    "status": "pending",
                    "expires_at": {"$gt": now},
                },
                {"$set": {"status": "consumed"}},
                session=tx,
            )
            if consumed.modified_count != 1:
                raise _AuthTransitionAborted
            await self.store.tokens.update_many(
                {
                    "owner_id": user["_id"],
                    "status": "pending",
                    "_id": {"$ne": token["_id"]},
                },
                {"$set": {"status": "revoked"}},
                session=tx,
            )
            if is_legacy_user:
                _, recovery_grant = self._new_auth_token(
                    updated, "firebase_legacy_recovery", now
                )
                await self.store.tokens.insert_one(recovery_grant, session=tx)
            sessions = await self.store.sessions.find(
                {"owner_id": user["_id"], **active_session(now)}, session=tx
            ).to_list()
            for session in sessions:
                await self._revoke(
                    user["_id"], session["_id"], now, "password_reset", correlation, tx
                )
            await self.store.audit(
                "password_reset_completed",
                correlation,
                owner=user["_id"],
                target=user["_id"],
                target_type="user",
                tx=tx,
            )
            return True

        try:
            completed = await self.store.transaction(consume)
        except _AuthTransitionAborted:
            completed = None
        if not completed:
            raise ApiError(
                404,
                "password_reset_unavailable",
                "This reset link is invalid, expired, or already used.",
                correlation=correlation,
            )
        return {"status": "password_reset_completed", "externalNotification": "unavailable"}

    async def change_password(
        self,
        identity: Identity,
        new_password: str,
        ip: str,
        correlation: str,
        current_password: str | None = None,
    ) -> dict[str, str]:
        if self.firebase is not None:
            return await self._change_firebase_password(
                identity, new_password, current_password, ip, correlation
            )
        owner_id = identity.user["_id"]
        await self.throttle(
            "password_change", "ip", ip, self.settings.auth_email_limit, correlation
        )
        await self.throttle(
            "password_change",
            "owner",
            str(owner_id),
            self.settings.auth_email_limit,
            correlation,
            owner=owner_id,
        )
        password_hash = await self.passwords.hash(new_password)

        async def change(tx):
            now = now_utc()
            session = await self.store.live_session(
                identity.session["_id"], now, tx, owner=owner_id
            )
            if session is None:
                return None
            self.require_recent(session, correlation)
            if await self.store.fence_account(
                identity.user,
                tx,
                {
                    "password_hash": password_hash,
                    "auth_version": identity.user["auth_version"] + 1,
                    "updated_at": now,
                },
            ) is None:
                return None
            sessions = await self.store.sessions.find(
                {"owner_id": owner_id, **active_session(now)}, session=tx
            ).to_list()
            for item in sessions:
                await self._revoke(
                    owner_id, item["_id"], now, "password_changed", correlation, tx
                )
            await self.store.tokens.update_many(
                {"owner_id": owner_id, "status": "pending"},
                {"$set": {"status": "revoked"}},
                session=tx,
            )
            await self.store.audit(
                "password_changed",
                correlation,
                owner=owner_id,
                target=owner_id,
                target_type="user",
                tx=tx,
            )
            return identity.user | {"password_hash": password_hash}

        user = await self.store.transaction(change)
        if user is None:
            raise unauthorized(correlation)
        notification = await self.email.send_security_notice(
            user["email_normalized"],
            user["display_name"],
            "password_changed",
            f"password-change/{owner_id}/{correlation}",
            correlation,
        )
        return {"status": "password_changed", "notificationStatus": notification}

    async def _change_firebase_password(
        self,
        identity: Identity,
        new_password: str,
        current_password: str | None,
        ip: str,
        correlation: str,
    ) -> dict[str, str]:
        owner_id = identity.user["_id"]
        await self.throttle(
            "password_change", "ip", ip, self.settings.auth_email_limit, correlation
        )
        await self.throttle(
            "password_change",
            "owner",
            str(owner_id),
            self.settings.auth_email_limit,
            correlation,
            owner=owner_id,
        )
        if current_password is None or not identity.user.get("firebase_uid"):
            raise ApiError(
                422,
                "current_password_required",
                "Confirm your current password to change it.",
                correlation=correlation,
            )
        if "password" not in identity.user.get("firebase_providers", []):
            raise ApiError(
                403,
                "password_provider_required",
                "This account does not have a Firebase password to change.",
                correlation=correlation,
            )
        auth_result = await self.firebase.sign_in(
            identity.user["email_normalized"], current_password, correlation
        )
        claims = auth_result["claims"]
        if (
            claims.get("sub") != identity.user["firebase_uid"]
            or not claims.get("email_verified")
        ):
            raise unauthorized(correlation, login=True)

        async def revoke(tx):
            now = now_utc()
            current = await self.store.users.find_one_and_update(
                {
                    "_id": owner_id,
                    "status": "active",
                    "auth_version": identity.user["auth_version"],
                    "firebase_uid": identity.user["firebase_uid"],
                },
                {
                    "$inc": {"auth_version": 1, "guard_version": 1},
                    "$set": {"updated_at": now},
                    "$unset": {"password_hash": ""},
                },
                session=tx,
                return_document=ReturnDocument.AFTER,
            )
            if current is None:
                return False
            sessions = await self.store.sessions.find(
                {"owner_id": owner_id, **active_session(now)}, session=tx
            ).to_list()
            for item in sessions:
                await self._revoke(
                    owner_id, item["_id"], now, "password_changed", correlation, tx
                )
            await self.store.tokens.update_many(
                {"owner_id": owner_id, "status": "pending"},
                {"$set": {"status": "revoked"}},
                session=tx,
            )
            await self.store.audit(
                "password_change_started",
                correlation,
                owner=owner_id,
                target=owner_id,
                target_type="user",
                tx=tx,
            )
            return True

        if not await self.store.transaction(revoke):
            raise unauthorized(correlation)
        try:
            await self.firebase.change_password(
                auth_result["idToken"], new_password, correlation
            )
        except ApiError:
            await self.store.audit(
                "password_change_failed",
                correlation,
                owner=owner_id,
                target=owner_id,
                target_type="user",
                outcome="failure",
                reason="provider_rejected",
            )
            raise

        await self.store.audit(
            "password_changed",
            correlation,
            owner=owner_id,
            target=owner_id,
            target_type="user",
        )
        return {"status": "password_changed", "notificationStatus": "unavailable"}

    async def resolve_access(self, cookie: str | None) -> Identity | None:
        claims = self.tokens.decode_access(cookie)
        if claims is None:
            return None
        owner, sid, version = ObjectId(claims["sub"]), ObjectId(claims["sid"]), claims["ver"]
        session = await self.store.live_session(sid, now_utc(), owner=owner)
        if not session or session["auth_version"] != version:
            return None
        user = await self.store.users.find_one(
            {"_id": owner, "status": "active", "auth_version": version}
        )
        if self.firebase is not None and user and user.get("auth_provider") != "firebase":
            return None
        return Identity(user, session) if user else None

    async def require_owner(self, cookie, ip, correlation) -> Identity:
        identity = await self.resolve_access(cookie)
        if identity is None:
            now = int(now_utc().timestamp())
            end = (now // 60 + 1) * 60
            if (
                await self.store.rate_count(self.tokens.digest("rate", f"denial:{ip}:{end}"), end)
                == 1
            ):
                await self.store.audit(
                    "authorization_failed",
                    correlation,
                    outcome="failure",
                    reason="session_required",
                )
            raise unauthorized(correlation)
        return identity

    async def refresh(self, raw_refresh, csrf, header, ip, correlation) -> IssuedSession:
        await self.throttle("refresh", "ip", ip, self.settings.auth_ip_limit, correlation)
        parsed = read_refresh(raw_refresh)
        if parsed is None:
            raise unauthorized(correlation)
        sid, secret = parsed
        supplied = self.tokens.digest("refresh", secret)
        replacement = token_urlsafe(32)

        async def rotate(tx):
            now = now_utc()
            session = await self.store.live_session(sid, now, tx)
            if not session:
                return None
            self.require_session_csrf(session, csrf, header, correlation)
            user = await self.store.users.find_one(
                {
                    "_id": session["owner_id"],
                    "status": "active",
                    "auth_version": session["auth_version"],
                },
                session=tx,
            )
            if self.firebase is not None and user and user.get("auth_provider") != "firebase":
                return None
            if not user:
                return None
            replay = any(
                hmac.compare_digest(supplied, digest) for digest in session["spent_digests"]
            )
            if not replay and not hmac.compare_digest(supplied, session["refresh_digest"]):
                return None
            if await self.store.fence_account(user, tx) is None:
                return None
            if replay or session["generation"] >= MAX_ROTATIONS:
                reason = "refresh_replay" if replay else "rotation_limit"
                if replay:
                    await self.store.audit(
                        "refresh_replay_detected",
                        correlation,
                        owner=user["_id"],
                        target=sid,
                        target_type="session",
                        outcome="failure",
                        tx=tx,
                    )
                await self._revoke(user["_id"], sid, now, reason, correlation, tx)
                return None
            updated = await self.store.sessions.find_one_and_update(
                {
                    "_id": sid,
                    "owner_id": user["_id"],
                    "refresh_digest": supplied,
                    **active_session(now),
                },
                {
                    "$set": {
                        "refresh_digest": self.tokens.digest("refresh", replacement),
                        "last_activity_at": now,
                    },
                    "$push": {"spent_digests": supplied},
                    "$inc": {"generation": 1},
                },
                session=tx,
                return_document=ReturnDocument.AFTER,
            )
            if updated is None:
                return None
            await self.store.audit(
                "token_refreshed",
                correlation,
                owner=user["_id"],
                target=sid,
                target_type="session",
                tx=tx,
            )
            return IssuedSession(user, updated, f"{sid}.{replacement}", csrf)

        # Throttle only a recognized, CSRF-bound session by its identifier.
        record = await self.store.live_session(sid, now_utc())
        if record is not None:
            self.require_session_csrf(record, csrf, header, correlation)
            if hmac.compare_digest(supplied, record["refresh_digest"]):
                await self.throttle(
                    "refresh", "session", str(sid), self.settings.auth_refresh_limit, correlation
                )
        result = await self.store.transaction(rotate)
        if result is None:
            raise unauthorized(correlation)
        return result

    async def _revoke(self, owner, sid, now, reason, correlation, tx) -> bool:
        result = await self.store.sessions.update_one(
            {"_id": sid, "owner_id": owner, **active_session(now)},
            {"$set": {"revoked_at": now}},
            session=tx,
        )
        if result.modified_count:
            await self.store.audit(
                "session_revoked",
                correlation,
                owner=owner,
                target=sid,
                target_type="session",
                reason=reason,
                tx=tx,
            )
        return bool(result.modified_count)

    async def revoke_owned(self, identity: Identity, sid, correlation, *, logout=False):
        async def revoke(tx):
            now = now_utc()
            if await self.store.fence_account(identity.user, tx) is None:
                return False
            removed = await self._revoke(
                identity.user["_id"], sid, now, "logout" if logout else "owner", correlation, tx
            )
            if removed and logout:
                await self.store.audit(
                    "logout",
                    correlation,
                    owner=identity.user["_id"],
                    target=sid,
                    target_type="session",
                    tx=tx,
                )
            return removed

        return await self.store.transaction(revoke)

    async def logout(self, access, refresh, csrf, header, correlation):
        identity = await self.resolve_access(access)
        if identity is None and (parsed := read_refresh(refresh)):
            sid, secret = parsed
            session = await self.store.live_session(sid, now_utc())
            if session and hmac.compare_digest(
                session["refresh_digest"], self.tokens.digest("refresh", secret)
            ):
                user = await self.store.users.find_one(
                    {
                        "_id": session["owner_id"],
                        "status": "active",
                        "auth_version": session["auth_version"],
                    },
                )
                if user:
                    identity = Identity(user, session)
        if identity is not None:
            self.require_session_csrf(identity.session, csrf, header, correlation)
            await self.revoke_owned(identity, identity.session["_id"], correlation, logout=True)

    def recent_until(self, session: dict) -> datetime | None:
        last = session.get("last_reauth_at")
        return (
            min(last + timedelta(seconds=self.settings.auth_recent_seconds), session["expires_at"])
            if last
            else None
        )

    def require_recent(self, session: dict, correlation):
        until = self.recent_until(session)
        if until is None or until <= now_utc():
            raise ApiError(
                403,
                "reauthentication_required",
                "Confirm your password to continue.",
                correlation=correlation,
            )

    async def reauthenticate(self, identity: Identity, password: str, ip, correlation):
        owner = identity.user["_id"]
        await self.throttle("reauth", "ip", ip, self.settings.auth_ip_limit, correlation)
        await self.throttle(
            "reauth", "owner", str(owner), self.settings.auth_reauth_limit, correlation, owner=owner
        )
        if self.firebase is not None:
            if "password" not in identity.user.get("firebase_providers", []):
                raise ApiError(
                    403,
                    "google_reauthentication_required",
                    "Confirm this session with Google to continue.",
                    correlation=correlation,
                )
            try:
                result = await self.firebase.sign_in(
                    identity.user["email_normalized"], password, correlation
                )
                ok = (
                    result["claims"].get("sub") == identity.user.get("firebase_uid")
                    and result["claims"].get("email_verified") is True
                )
            except ApiError as error:
                if error.status == 401:
                    ok = False
                else:
                    raise
        else:
            ok, _ = await self.passwords.verify(
                identity.user.get("password_hash", self.dummy_hash), password
            )
        if not ok:
            await self.store.audit(
                "reauthentication_failed",
                correlation,
                owner=owner,
                target=identity.session["_id"],
                target_type="session",
                outcome="failure",
            )
            raise unauthorized(correlation, login=True)

        return await self._mark_recent_auth(identity, correlation)

    async def reauthenticate_google(
        self, identity: Identity, id_token: str, ip: str, correlation: str
    ):
        owner = identity.user["_id"]
        await self.throttle("reauth", "ip", ip, self.settings.auth_ip_limit, correlation)
        await self.throttle(
            "reauth", "owner", str(owner), self.settings.auth_reauth_limit, correlation, owner=owner
        )
        if self.firebase is None or not identity.user.get("firebase_uid"):
            raise unauthorized(correlation, login=True)
        claims = await self.firebase.verify_google_identity_token(
            id_token, correlation, require_recent=True
        )
        if (
            claims.get("sub") != identity.user.get("firebase_uid")
            or claims.get("email") != identity.user.get("email_normalized")
        ):
            await self.store.audit(
                "reauthentication_failed",
                correlation,
                owner=owner,
                target=identity.session["_id"],
                target_type="session",
                outcome="failure",
            )
            raise unauthorized(correlation, login=True)
        return await self._mark_recent_auth(identity, correlation)

    async def _mark_recent_auth(self, identity: Identity, correlation: str):
        owner = identity.user["_id"]

        async def mark(tx):
            now = now_utc()
            if await self.store.fence_account(identity.user, tx) is None:
                return None
            session = await self.store.sessions.find_one_and_update(
                identity.owned({"_id": identity.session["_id"], **active_session(now)}),
                {"$set": {"last_reauth_at": now, "last_activity_at": now}},
                session=tx,
                return_document=ReturnDocument.AFTER,
            )
            if session:
                await self.store.audit(
                    "reauthentication_succeeded",
                    correlation,
                    owner=owner,
                    target=session["_id"],
                    target_type="session",
                    tx=tx,
                )
            return session

        session = await self.store.transaction(mark)
        if session is None:
            raise unauthorized(correlation)
        return self.recent_until(session)

    async def change_account(self, identity: Identity, correlation, profile: ProfileUpdate | None):
        async def update(tx):
            now = now_utc()
            owner = identity.user["_id"]
            if await self.store.fence_account(identity.user, tx) is None:
                return None
            session = await self.store.live_session(identity.session["_id"], now, tx, owner=owner)
            if session is None:
                return None
            fields = {"updated_at": now}
            if profile is None:
                self.require_recent(session, correlation)
                fields.update(status="deleting", delete_requested_at=now)
                await self.store.sessions.update_many(
                    identity.owned(active_session(now)), {"$set": {"revoked_at": now}}, session=tx
                )
            else:
                fields.update(
                    {
                        {
                            "displayName": "display_name",
                            "securityAlertsEnabled": "security_alerts_enabled",
                        }.get(key, key): value
                        for key, value in profile.model_dump(exclude_unset=True).items()
                    }
                )
            result = await self.store.users.find_one_and_update(
                {"_id": owner},
                {"$set": fields},
                session=tx,
                return_document=ReturnDocument.AFTER,
            )
            event = "account_deletion_requested" if profile is None else "profile_updated"
            await self.store.audit(
                event, correlation, owner=owner, target=owner, target_type="user", tx=tx
            )
            return result

        result = await self.store.transaction(update)
        if result is None:
            raise unauthorized(correlation)
        return result
