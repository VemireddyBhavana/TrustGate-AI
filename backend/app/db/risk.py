from asyncio import Lock

from app.analysis.financial import canonical_digest
from app.db.auth import DATE, DIGEST, INT, OID, STRING, ensure_validated_collection, schema

COLLECTION = "risk_assessments"
RISK_VALIDATOR = schema(
    {
        "_id": OID,
        "owner_id": OID,
        "schema_version": INT,
        "subject_id": OID,
        "subject_kind": {"enum": ["incident", "financial"]},
        "financial_assessment_id": OID,
        "idempotency_key_digest": DIGEST,
        "request_fingerprint": DIGEST,
        "binding_digest": DIGEST,
        "policy_version": STRING,
        "normalization_version": STRING,
        "created_at": DATE,
        "expires_at": DATE,
        "purge_at": DATE,
        "supersedes": OID,
        "audit_correlation": STRING,
        "concern": STRING,
        "disposition": {"enum": [None, "paused", "restricted", "ready_for_review"]},
        "modalities": {"bsonType": "array", "maxItems": 5, "items": STRING},
        "result": {"bsonType": "object"},
    },
    optional=("financial_assessment_id", "binding_digest", "supersedes"),
)


def payment_binding(owner_id, payment):
    return canonical_digest(
        [
            str(owner_id),
            payment.assessmentId,
            payment.assessmentVersion,
            payment.beneficiaryId,
            payment.beneficiaryVersion,
            payment.destinationVersion,
            payment.amountMinor,
            payment.currency,
            payment.method,
            payment.purpose,
            payment.validUntil.isoformat(),
        ]
    )


class RiskStore:
    def __init__(self, auth):
        self.auth = auth
        self.rows = auth.database[f"{auth.prefix}{COLLECTION}"]
        self.lock = Lock()
        self.initialized = False

    async def initialize(self):
        async with self.lock:
            if self.initialized:
                return
            await ensure_validated_collection(self.auth.database, self.rows.name, RISK_VALIDATOR)
            await self.rows.create_index(
                [("owner_id", 1), ("idempotency_key_digest", 1)],
                unique=True,
                name="risk_idempotency",
            )
            await self.rows.create_index(
                [("owner_id", 1), ("created_at", -1), ("_id", -1)], name="risk_history"
            )
            await self.rows.create_index(
                [("owner_id", 1), ("subject_id", 1), ("created_at", -1), ("_id", -1)],
                name="risk_subject_history",
            )
            await self.rows.create_index(
                [("owner_id", 1), ("financial_assessment_id", 1), ("disposition", 1)],
                name="risk_payment_guard",
            )
            await self.rows.create_index("purge_at", expireAfterSeconds=0, name="risk_retention")
            self.initialized = True

    async def for_payment(self, owner, assessment_id, now, tx):
        query = owner.owned({"financial_assessment_id": assessment_id, "purge_at": {"$gt": now}})
        for disposition in ("restricted", "paused"):
            strongest = await self.rows.find_one(query | {"disposition": disposition}, session=tx)
            if strongest is not None:
                return strongest
        return await self.rows.find_one(query, sort=[("created_at", -1), ("_id", -1)], session=tx)
