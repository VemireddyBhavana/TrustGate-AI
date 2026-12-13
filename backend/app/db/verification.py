from asyncio import Lock

from app.db.auth import DATE, DIGEST, INT, OID, STRING, ensure_validated_collection, schema

CONTACT_VALIDATOR = schema(
    {
        "_id": OID,
        "owner_id": OID,
        "display_name_cipher": STRING,
        "destination_cipher": STRING,
        "destination_digest": DIGEST,
        "channel": {"enum": ["email"]},
        "transport_mode": {"enum": ["demo", "email"]},
        "status": {"enum": ["pending", "active", "revoked", "declined"]},
        "version": INT,
        "consent_version": INT,
        "created_at": DATE,
        "updated_at": DATE,
        "verified_at": DATE,
        "eligible_after": DATE,
        "revoked_at": DATE,
        "last_notification": {"bsonType": "object"},
        "owner_notification": {"bsonType": "object"},
        "purge_at": DATE,
        "schema_version": INT,
    },
    optional=(
        "transport_mode",
        "consent_version",
        "verified_at",
        "eligible_after",
        "revoked_at",
        "last_notification",
        "owner_notification",
    ),
)

RESEND_EVENT_VALIDATOR = schema(
    {
        "_id": STRING,
        "event_type": STRING,
        "email_id": STRING,
        "event_at": DATE,
        "received_at": DATE,
        "purge_at": DATE,
        "schema_version": INT,
    }
)

VERIFICATION_VALIDATOR = schema(
    {
        "_id": OID,
        "owner_id": OID,
        "contact_id": OID,
        "contact_version": INT,
        "purpose": {"enum": ["enrollment", "incident"]},
        "incident_id": OID,
        "transaction_id": OID,
        "transaction_version": INT,
        "attempt": INT,
        "assessment_id": OID,
        "assessment_version": INT,
        "risk_assessment_id": OID,
        "risk_policy_version": STRING,
        "risk_normalization_version": STRING,
        "financial_binding_digest": DIGEST,
        "snapshot_digest": DIGEST,
        "status": {"enum": ["pending", "confirmed", "denied", "expired", "revoked"]},
        "delivery": {"bsonType": "object"},
        "notifications": {"bsonType": "object"},
        "token_digest": DIGEST,
        "token_key_id": STRING,
        "expires_at": DATE,
        "consumed_at": DATE,
        "created_at": DATE,
        "updated_at": DATE,
        "purge_at": DATE,
        "request_key_digest": DIGEST,
        "request_fingerprint": DIGEST,
        "reason_code": STRING,
        "schema_version": INT,
    },
    optional=(
        "incident_id",
        "transaction_id",
        "transaction_version",
        "assessment_id",
        "assessment_version",
        "risk_assessment_id",
        "risk_policy_version",
        "risk_normalization_version",
        "financial_binding_digest",
        "snapshot_digest",
        "token_digest",
        "token_key_id",
        "consumed_at",
        "request_key_digest",
        "request_fingerprint",
        "reason_code",
        "notifications",
    ),
)


class VerificationStore:
    def __init__(self, financial):
        self.financial = financial
        self.auth = financial.store.auth
        prefix = self.auth.prefix
        self.contacts = self.auth.database[f"{prefix}contacts"]
        self.requests = self.auth.database[f"{prefix}verification_requests"]
        self.resend_events = self.auth.database[f"{prefix}resend_webhook_events"]
        self._lock = Lock()
        self._initialized = False

    async def initialize(self):
        async with self._lock:
            if self._initialized:
                return
            await self.financial.store.initialize()
            await self.financial.risk.initialize()
            await ensure_validated_collection(
                self.auth.database, self.contacts.name, CONTACT_VALIDATOR
            )
            await ensure_validated_collection(
                self.auth.database, self.requests.name, VERIFICATION_VALIDATOR
            )
            await ensure_validated_collection(
                self.auth.database, self.resend_events.name, RESEND_EVENT_VALIDATOR
            )
            await self.contacts.create_index(
                [("owner_id", 1), ("destination_digest", 1)],
                unique=True,
                partialFilterExpression={"status": {"$in": ["pending", "active"]}},
                name="contact_destination_unique",
            )
            await self.contacts.create_index(
                [("owner_id", 1), ("status", 1), ("created_at", -1)],
                name="owner_contact_history",
            )
            await self.contacts.create_index("purge_at", expireAfterSeconds=0, name="contact_ttl")
            await self.contacts.create_index(
                "last_notification.provider_message_id",
                unique=True,
                partialFilterExpression={
                    "last_notification.provider_message_id": {"$exists": True}
                },
                name="contact_notification_provider_id",
            )
            await self.contacts.create_index(
                "owner_notification.provider_message_id",
                unique=True,
                partialFilterExpression={
                    "owner_notification.provider_message_id": {"$exists": True}
                },
                name="contact_owner_notice_provider_id",
            )
            await self.requests.create_index(
                "token_digest",
                unique=True,
                partialFilterExpression={"token_digest": {"$exists": True}},
                name="verification_token_unique",
            )
            await self.requests.create_index(
                "delivery.provider_message_id",
                unique=True,
                partialFilterExpression={"delivery.provider_message_id": {"$exists": True}},
                name="verification_delivery_provider_id",
            )
            await self.requests.create_index(
                "notifications.provider_message_id",
                unique=True,
                partialFilterExpression={"notifications.provider_message_id": {"$exists": True}},
                name="verification_notice_provider_id",
            )
            await self.requests.create_index(
                [("owner_id", 1), ("created_at", -1), ("_id", -1)],
                name="owner_verification_history",
            )
            await self.requests.create_index(
                [("transaction_id", 1), ("created_at", -1)], name="transaction_verification"
            )
            await self.requests.create_index(
                [("contact_id", 1), ("purpose", 1), ("created_at", -1)],
                name="contact_verification_history",
            )
            await self.requests.create_index(
                "purge_at", expireAfterSeconds=0, name="verification_ttl"
            )
            await self.requests.create_index(
                [("contact_id", 1), ("purpose", 1)],
                unique=True,
                partialFilterExpression={"status": "pending", "purpose": "enrollment"},
                name="pending_contact_enrollment",
            )
            await self.requests.create_index(
                [("transaction_id", 1), ("purpose", 1)],
                unique=True,
                partialFilterExpression={"status": "pending", "purpose": "incident"},
                name="pending_transaction_verification",
            )
            await self.requests.create_index(
                [("owner_id", 1), ("request_key_digest", 1)],
                unique=True,
                partialFilterExpression={"request_key_digest": {"$exists": True}},
                name="verification_request_idempotency",
            )
            await self.resend_events.create_index(
                "purge_at", expireAfterSeconds=0, name="resend_event_ttl"
            )
            self._initialized = True
