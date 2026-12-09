from asyncio import Lock
from datetime import timedelta

from app.core.errors import ApiError
from app.db.auth import DATE, DIGEST, INT, OID, STRING, ensure_validated_collection, schema
from app.db.messages import RETENTION_DAYS
from app.schemas.financial import MAX_PAISE
from app.security.tokens import now_utc

METHODS = {"enum": ["simulated_transfer", "simulated_upi", "simulated_qr"]}
MONEY = {**INT, "minimum": 1, "maximum": MAX_PAISE}
FINANCIAL_VALIDATORS = {
    "beneficiaries": schema(
        {
            "_id": OID,
            "owner_id": OID,
            "display_name": STRING,
            "reference": STRING,
            "method": METHODS,
            "status": {"enum": ["active", "archived"]},
            "created_at": DATE,
            "updated_at": DATE,
            "version": INT,
            "destination_version": INT,
            "destination_changed_at": DATE,
            "schema_version": INT,
        },
        optional=("destination_changed_at",),
    ),
    "simulated_transactions": schema(
        {
            "_id": OID,
            "owner_id": OID,
            "incident_id": OID,
            "assessment_id": OID,
            "assessment_version": INT,
            "beneficiary_id": OID,
            "destination_version": INT,
            "amount_minor": MONEY,
            "currency": {"enum": ["INR"]},
            "snapshot": {"bsonType": "object"},
            "snapshot_digest": DIGEST,
            "snapshot_version": INT,
            "state": {"enum": ["paused", "ready_for_review", "cancelled", "completed"]},
            "state_version": INT,
            "gate": {"enum": ["low_usable", "verification_required"]},
            "last_reason_code": STRING,
            "review_findings": {"bsonType": "array"},
            "request_key_digest": DIGEST,
            "request_fingerprint": DIGEST,
            "created_at": DATE,
            "updated_at": DATE,
            "decided_at": DATE,
            "assessment_valid_until": DATE,
            "purge_at": DATE,
            "is_demo_seed": {"bsonType": "bool"},
            "schema_version": INT,
        },
        optional=("decided_at",),
    ),
}


def financial_now():
    instant = now_utc()
    return instant.replace(microsecond=instant.microsecond // 1000 * 1000)


class FinancialStore:
    def __init__(self, messages):
        self.messages = messages
        auth = self.auth = messages.auth
        self.beneficiaries = auth.database[f"{auth.prefix}beneficiaries"]
        self.transactions = auth.database[f"{auth.prefix}simulated_transactions"]
        self.incidents = messages.incidents
        self.results = messages.results
        self.lock = Lock()
        self.initialized = False

    async def initialize(self):
        async with self.lock:
            if self.initialized:
                return
            await self.messages.initialize()
            for name, validator in FINANCIAL_VALIDATORS.items():
                await ensure_validated_collection(
                    self.auth.database, f"{self.auth.prefix}{name}", validator
                )
            await self.beneficiaries.create_index(
                [("owner_id", 1), ("method", 1), ("reference", 1)],
                unique=True,
                name="unique_recipient",
            )
            await self.beneficiaries.create_index(
                [("owner_id", 1), ("created_at", -1), ("_id", -1)],
                name="recipient_history",
            )
            for field in ("incident_id", "request_key_digest"):
                await self.transactions.create_index(
                    [("owner_id", 1), (field, 1)],
                    unique=True,
                    name=f"unique_{field}",
                )
            await self.transactions.create_index(
                [("owner_id", 1), ("created_at", -1), ("_id", -1)],
                name="payment_history",
            )
            await self.transactions.create_index(
                [("owner_id", 1), ("state", 1), ("decided_at", 1), ("amount_minor", 1)],
                name="completed_amount_history",
            )
            await self.transactions.create_index(
                [
                    ("owner_id", 1),
                    ("beneficiary_id", 1),
                    ("destination_version", 1),
                    ("created_at", -1),
                ],
                name="recipient_payment_history",
            )
            await self.transactions.create_index(
                "purge_at", expireAfterSeconds=0, name="payment_retention"
            )
            self.initialized = True

    async def write(self, identity, request_id, action):
        async def checked(tx):
            if (
                await self.auth.fence_account(identity.user, tx) is None
                or await self.auth.live_session(
                    identity.session["_id"],
                    now_utc(),
                    tx,
                    owner=identity.user["_id"],
                )
                is None
            ):
                raise ApiError(
                    401, "authentication_required", "Sign in to continue.", correlation=request_id
                )
            return await action(tx)

        return await self.auth.transaction(checked)

    async def find_assessment(self, owner, request_id, tx=None):
        alive = {"purge_at": {"$gt": now_utc()}}
        result = await self.results.find_one(owner.owned(alive | {"_id": request_id}), session=tx)
        if result is None:
            return None
        incident = await self.incidents.find_one(
            owner.owned(
                alive
                | {
                    "_id": result["incident_id"],
                    "analysis_id": request_id,
                    "kind": "financial",
                }
            ),
            session=tx,
        )
        return (incident, result) if incident else None

    async def evidence(self, owner, recipient, amount, at, config, tx):
        complete = owner.owned(
            {
                "state": "completed",
                "currency": "INR",
                "purge_at": {"$gt": at},
                "decided_at": {"$gte": at - timedelta(days=RETENTION_DAYS), "$lt": at},
            }
        )
        identity = {
            "beneficiary_id": recipient["_id"],
            "destination_version": recipient["destination_version"],
        }
        total, twice_median = await self.median(complete, tx)
        recipient_total, recipient_median = await self.median(complete | identity, tx)
        activity = owner.owned(
            {
                "created_at": {
                    "$gte": at - timedelta(minutes=config.finance_velocity_minutes),
                    "$lte": at,
                },
                "purge_at": {"$gt": at},
            }
        )
        duplicates = owner.owned(
            identity
            | {
                "state": {"$in": ["paused", "ready_for_review", "completed"]},
                "created_at": {
                    "$gte": at - timedelta(minutes=config.finance_duplicate_minutes),
                    "$lte": at,
                },
                "purge_at": {"$gt": at},
            }
        )
        distance = max(1000, amount // 100)
        velocity = await self.transactions.count_documents(activity, session=tx)
        same_recipient = await self.transactions.count_documents(activity | identity, session=tx)
        exact = await self.transactions.count_documents(
            duplicates | {"amount_minor": amount}, session=tx
        )
        nearby = await self.transactions.count_documents(
            duplicates
            | {
                "amount_minor": {
                    "$gte": max(1, amount - distance),
                    "$lte": amount + distance,
                    "$ne": amount,
                },
            },
            session=tx,
        )
        return {
            "completedCount": total,
            "medianTwiceMinor": twice_median,
            "recipientCompletedCount": recipient_total,
            "recipientMedianTwiceMinor": recipient_median,
            "recentRequestCount": velocity,
            "recipientRecentRequestCount": same_recipient,
            "exactDuplicateCount": exact,
            "nearDuplicateCount": nearby,
            "nearToleranceMinor": distance,
        }

    async def median(self, query, tx):
        count = await self.transactions.count_documents(query, session=tx)
        if count < 5:
            return count, None
        center = await (
            self.transactions.find(query, {"amount_minor": 1}, session=tx)
            .sort("amount_minor", 1)
            .skip((count - 1) // 2)
            .limit(1 if count % 2 else 2)
            .to_list()
        )
        amounts = [item["amount_minor"] for item in center]
        return count, amounts[0] + amounts[-1]
