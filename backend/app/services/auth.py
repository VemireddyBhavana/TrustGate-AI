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
from app.services.email import DeliveryStatus, ResendEmailService

EMAIL_VERIFICATION_LIFETIME = timedelta(hours=24)
PASSWORD_RESET_LIFETIME = timedelta(minutes=30)
AUTH_TOKEN_RETENTION = timedelta(days=2)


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
        self, store: AuthStore, settings: Settings, email: ResendEmailService | None = None
    ):
        self.store = store
        self.settings = settings
        self.tokens = Tokens(settings)
        self.passwords = Passwords()
        self.email = email or ResendEmailService(settings)
        self.dummy_hash: str | None = None

    async def initialize(self):
        await self.store.initialize()
        if self.dummy_hash is None:
            self.dummy_hash = await self.passwords.hash(token_urlsafe(32))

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

    async def login(self, data: LoginInput, ip, correlation) -> IssuedSession:
        await self.throttle("login", "ip", ip, self.settings.auth_ip_limit, correlation)
        await self.throttle(
            "login", "account", data.email, self.settings.auth_login_limit, correlation
        )
        user = await self.store.users.find_one({"email_normalized": data.email})
        password = data.password.get_secret_value()
        ok, rehash = await self.passwords.verify(
            user["password_hash"] if user else self.dummy_hash, password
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
            raise ApiError(
                403,
                "email_verification_required",
                "Verify your email address before signing in.",
                correlation=correlation,
            )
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

    def _new_auth_token(self, user: dict, purpose: str, now) -> tuple[str, dict]:
        lifetime = (
            EMAIL_VERIFICATION_LIFETIME
            if purpose == "email_verification"
            else PASSWORD_RESET_LIFETIME
        )
        token = token_urlsafe(32)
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

    async def request_email_verification(self, email: str, ip: str, correlation: str):
        await self.throttle(
            "email_verify_request", "ip", ip, self.settings.auth_email_limit, correlation
        )
        await self.throttle(
            "email_verify_request", "email", email, self.settings.auth_email_limit, correlation
        )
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

    async def change_password(
        self, identity: Identity, new_password: str, ip: str, correlation: str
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
        ok, _ = await self.passwords.verify(identity.user["password_hash"], password)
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
