from asyncio import Lock
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from bson import ObjectId
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError, OperationFailure
from pymongo.read_concern import ReadConcern
from pymongo.write_concern import WriteConcern

from app.security.tokens import MAX_ROTATIONS, now_utc

OID = {"bsonType": "objectId"}
DATE = {"bsonType": "date"}
STRING = {"bsonType": "string", "maxLength": 256}
INT = {"bsonType": ["int", "long"], "minimum": 0}
DIGEST = {"bsonType": "string", "pattern": "^[a-f0-9]{64}$"}
HEX32 = {"bsonType": "string", "pattern": "^[a-f0-9]{32}$"}


def schema(fields, optional=()):
    return {
        "$jsonSchema": {
            "bsonType": "object",
            "required": [key for key in fields if key not in optional],
            "properties": fields,
            "additionalProperties": False,
        }
    }


VALIDATORS = {
    "users": schema(
        {
            "_id": OID,
            "email_normalized": STRING,
            "display_name": {"bsonType": "string", "minLength": 1, "maxLength": 80},
            "email_verified": {"enum": [False, True]},
            "security_alerts_enabled": {"bsonType": "bool"},
            "password_hash": {"bsonType": "string", "pattern": r"^\$argon2id\$", "maxLength": 256},
            "firebase_uid": {"bsonType": "string", "minLength": 1, "maxLength": 128},
            "auth_provider": {"enum": ["local", "firebase"]},
            "firebase_providers": {
                "bsonType": "array",
                "items": {"enum": ["password", "google.com"]},
                "maxItems": 2,
                "uniqueItems": True,
            },
            "locale": {"enum": ["en", "te", "hi"]},
            "status": {"enum": ["active", "disabled", "deleting"]},
            "auth_version": INT,
            "guard_version": INT,
            "schema_version": INT,
            "created_at": DATE,
            "updated_at": DATE,
            "last_login_at": DATE,
            "delete_requested_at": DATE,
        },
        (
            "last_login_at",
            "delete_requested_at",
            "security_alerts_enabled",
            "password_hash",
            "firebase_uid",
            "auth_provider",
            "firebase_providers",
        ),
    ),
    "sessions": schema(
        {
            "_id": OID,
            "owner_id": OID,
            "auth_version": INT,
            "schema_version": INT,
            "refresh_digest": DIGEST,
            "csrf_digest": DIGEST,
            "spent_digests": {"bsonType": "array", "items": DIGEST, "maxItems": MAX_ROTATIONS},
            "generation": INT,
            "created_at": DATE,
            "last_activity_at": DATE,
            "expires_at": DATE,
            "last_reauth_at": DATE,
            "revoked_at": DATE,
        },
        ("last_reauth_at", "revoked_at"),
    ),
    "audit_logs": schema(
        {
            "_id": OID,
            "owner_id": OID,
            "actor_type": {"enum": ["owner", "contact", "anonymous", "service"]},
            "actor_ref": OID,
            "target_id": OID,
            "target_type": {
                "enum": [
                    "auth",
                    "user",
                    "session",
                    "incident",
                    "beneficiary",
                    "simulation",
                    "contact",
                    "verification",
                ]
            },
            "event_type": STRING,
            "event_key": HEX32,
            "outcome": {"enum": ["success", "failure"]},
            "reason_code": STRING,
            "correlation_id": HEX32,
            "schema_version": INT,
            "created_at": DATE,
            "purge_at": DATE,
        },
        ("owner_id", "actor_ref", "target_id", "reason_code"),
    ),
    "auth_rate_limits": schema({"_id": DIGEST, "count": INT, "expires_at": DATE}),
    "auth_tokens": schema(
        {
            "_id": OID,
            "owner_id": OID,
            "auth_version": INT,
            "purpose": {
                "enum": [
                    "email_verification",
                    "password_reset",
                    "password_reset_completion",
                    "firebase_legacy_recovery",
                ]
            },
            "token_digest": DIGEST,
            "status": {"enum": ["pending", "consumed", "revoked"]},
            "created_at": DATE,
            "expires_at": DATE,
            "purge_at": DATE,
            "schema_version": INT,
        }
    ),
}

LEGACY_USER_VALIDATOR = deepcopy(VALIDATORS["users"])
LEGACY_USER_VALIDATOR["$jsonSchema"]["properties"].pop("firebase_uid")
LEGACY_USER_VALIDATOR["$jsonSchema"]["properties"].pop("auth_provider")
LEGACY_USER_VALIDATOR["$jsonSchema"]["properties"].pop("firebase_providers")
LEGACY_USER_VALIDATOR["$jsonSchema"]["required"] = [
    key
    for key in LEGACY_USER_VALIDATOR["$jsonSchema"]["properties"]
    if key not in {"last_login_at", "delete_requested_at", "security_alerts_enabled"}
]
OLDER_USER_VALIDATOR = deepcopy(LEGACY_USER_VALIDATOR)
OLDER_USER_VALIDATOR["$jsonSchema"]["properties"]["email_verified"] = {"enum": [False]}
OLDER_USER_VALIDATOR["$jsonSchema"]["properties"].pop("security_alerts_enabled")
PRE_RECOVERY_AUTH_TOKEN_VALIDATOR = deepcopy(VALIDATORS["auth_tokens"])
PRE_RECOVERY_AUTH_TOKEN_VALIDATOR["$jsonSchema"]["properties"]["purpose"]["enum"].remove(
    "firebase_legacy_recovery"
)
LEGACY_AUTH_TOKEN_VALIDATOR = deepcopy(PRE_RECOVERY_AUTH_TOKEN_VALIDATOR)
LEGACY_AUTH_TOKEN_VALIDATOR["$jsonSchema"]["properties"]["purpose"]["enum"].remove(
    "password_reset_completion"
)
PHASE8_AUDIT_VALIDATOR = deepcopy(VALIDATORS["audit_logs"])
PHASE8_AUDIT_VALIDATOR["$jsonSchema"]["properties"]["actor_type"]["enum"] = [
    "owner",
    "anonymous",
    "service",
]
PHASE8_AUDIT_VALIDATOR["$jsonSchema"]["properties"]["target_type"]["enum"] = [
    "auth",
    "user",
    "session",
    "incident",
    "beneficiary",
    "simulation",
]
PHASE4_AUDIT_VALIDATOR = deepcopy(PHASE8_AUDIT_VALIDATOR)
PHASE4_AUDIT_VALIDATOR["$jsonSchema"]["properties"]["target_type"]["enum"] = [
    "auth",
    "user",
    "session",
    "incident",
]
LEGACY_AUDIT_VALIDATOR = deepcopy(PHASE4_AUDIT_VALIDATOR)
LEGACY_AUDIT_VALIDATOR["$jsonSchema"]["properties"]["target_type"]["enum"].remove("incident")


async def ensure_validated_collection(
    database, name, validator, *, legacy=None, migrate_legacy=False
):
    try:
        await database.create_collection(name, validator=validator, check_exists=False)
    except OperationFailure as error:
        if error.code != 48:
            raise
    info = await database.command("listCollections", filter={"name": name})
    options = info["cursor"]["firstBatch"][0].get("options", {})
    prior = tuple(legacy) if isinstance(legacy, (tuple, list)) else (legacy,)
    accepted = (validator, *(item for item in prior if item is not None))
    current = options.get("validator")
    if (
        current not in accepted
        or options.get("validationAction", "error") != "error"
        or options.get("validationLevel", "strict") != "strict"
    ):
        raise RuntimeError("The collection schema requires a reviewed migration.")
    if migrate_legacy and current != validator:
        await database.command(
            "collMod",
            name,
            validator=validator,
            validationAction="error",
            validationLevel="strict",
        )


def active_session(now: datetime) -> dict:
    return {"expires_at": {"$gt": now}, "revoked_at": {"$exists": False}}


class AuthStore:
    def __init__(self, database, prefix: str = ""):
        self.database = database
        self.prefix = prefix
        self.users = database[f"{prefix}users"]
        self.sessions = database[f"{prefix}sessions"]
        self.audits = database[f"{prefix}audit_logs"]
        self.limits = database[f"{prefix}auth_rate_limits"]
        self.tokens = database[f"{prefix}auth_tokens"]
        self._setup_lock = Lock()
        self._ready = False

    async def initialize(self) -> None:
        async with self._setup_lock:
            if self._ready:
                return
            for name, validator in VALIDATORS.items():
                await ensure_validated_collection(
                    self.database,
                    f"{self.prefix}{name}",
                    validator,
                    legacy=(LEGACY_USER_VALIDATOR, OLDER_USER_VALIDATOR)
                    if name == "users"
                    else (
                        PRE_RECOVERY_AUTH_TOKEN_VALIDATOR,
                        LEGACY_AUTH_TOKEN_VALIDATOR,
                    )
                    if name == "auth_tokens"
                    else None,
                    migrate_legacy=name in {"users", "auth_tokens"},
                )
            await self.users.create_index("email_normalized", unique=True, name="email_unique")
            await self.users.create_index(
                "firebase_uid", unique=True, sparse=True, name="firebase_uid_unique"
            )
            await self.users.create_index(
                [("status", 1), ("delete_requested_at", 1)], name="account_lifecycle"
            )
            await self.sessions.create_index(
                [("owner_id", 1), ("revoked_at", 1), ("expires_at", 1)], name="owner_sessions"
            )
            await self.sessions.create_index("expires_at", expireAfterSeconds=0, name="session_ttl")
            await self.audits.create_index(
                [("owner_id", 1), ("created_at", -1)], name="owner_audit"
            )
            await self.audits.create_index(
                [("target_type", 1), ("target_id", 1), ("created_at", -1)], name="target_audit"
            )
            await self.audits.create_index("event_key", unique=True, name="audit_event_unique")
            await self.audits.create_index("purge_at", expireAfterSeconds=0, name="audit_ttl")
            await self.limits.create_index("expires_at", expireAfterSeconds=0, name="auth_rate_ttl")
            await self.tokens.create_index("token_digest", unique=True, name="auth_token_digest")
            await self.tokens.create_index(
                [("owner_id", 1), ("purpose", 1), ("status", 1), ("created_at", -1)],
                name="owner_auth_tokens",
            )
            await self.tokens.create_index("purge_at", expireAfterSeconds=0, name="auth_token_ttl")
            self._ready = True

    async def transaction(self, callback):
        async with self.database.client.start_session() as session:
            return await session.with_transaction(
                callback,
                read_concern=ReadConcern("snapshot"),
                write_concern=WriteConcern("majority"),
            )

    async def fence_account(self, user: dict, tx, updates: dict | None = None) -> dict | None:
        update = {"$inc": {"guard_version": 1}}
        if updates:
            update["$set"] = updates
        query = {
            "_id": user["_id"],
            "status": "active",
            "auth_version": user["auth_version"],
        }
        query["password_hash"] = (
            user["password_hash"]
            if "password_hash" in user
            else {"$exists": False}
        )
        return await self.users.find_one_and_update(
            query,
            update,
            session=tx,
            return_document=ReturnDocument.AFTER,
        )

    async def live_session(
        self, sid: ObjectId, now: datetime, tx=None, *, owner: ObjectId | None = None
    ):
        query = {"_id": sid, **active_session(now)}
        if owner is not None:
            query["owner_id"] = owner
        return await self.sessions.find_one(query, session=tx)

    async def audit(
        self,
        event: str,
        correlation: str,
        *,
        owner=None,
        target=None,
        target_type="auth",
        outcome="success",
        reason=None,
        tx=None,
        actor_type=None,
    ) -> None:
        now = now_utc()
        entry = {
            "event_type": event,
            "event_key": uuid4().hex,
            "actor_type": actor_type
            or (
                "owner"
                if owner is not None and event not in {"login_failed", "refresh_replay_detected"}
                else "anonymous"
            ),
            "target_type": target_type,
            "outcome": outcome,
            "correlation_id": correlation,
            "created_at": now,
            "purge_at": now + timedelta(days=180),
            "schema_version": 1,
        }
        if owner is not None:
            entry["owner_id"] = owner
            if entry["actor_type"] == "owner":
                entry["actor_ref"] = owner
        if target is not None:
            entry["target_id"] = target
        if reason is not None:
            entry["reason_code"] = reason
        await self.audits.insert_one(entry, session=tx)

    async def rate_count(self, key: str, expires: int) -> int:
        update = {
            "$inc": {"count": 1},
            "$setOnInsert": {"expires_at": datetime.fromtimestamp(expires, UTC)},
        }
        try:
            row = await self.limits.find_one_and_update(
                {"_id": key},
                update,
                upsert=True,
                return_document=ReturnDocument.AFTER,
            )
        except DuplicateKeyError:
            row = await self.limits.find_one_and_update(
                {"_id": key},
                update,
                return_document=ReturnDocument.AFTER,
            )
            if row is None:
                return 1
        return row["count"]
