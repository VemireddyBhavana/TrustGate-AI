from asyncio import Lock
from dataclasses import dataclass
from datetime import timedelta
from typing import Literal

from bson import ObjectId

from app.db.auth import DATE, INT, OID, STRING, AuthStore, ensure_validated_collection, schema
from app.security.tokens import now_utc

RETENTION_DAYS = 90
COMMON = {"_id": OID, "owner_id": OID, "schema_version": INT, "created_at": DATE, "purge_at": DATE}
MESSAGE_VALIDATORS = {
    "incidents": schema(
        {
            **COMMON,
            "kind": {"enum": ["message"]},
            "status": {"enum": ["completed"]},
            "updated_at": DATE,
            "eligibility_cutoff_at": DATE,
            "source": {"enum": ["sms", "whatsapp", "email"]},
            "is_demo_seed": {"enum": [False]},
            "analysis_id": OID,
            "preview": STRING,
            "indicator_count": INT,
        }
    ),
    "analysis_results": schema(
        {
            **COMMON,
            "incident_id": OID,
            "result_version": INT,
            "ruleset_version": STRING,
            "result": {"bsonType": "object"},
        }
    ),
}

PHASE4_INCIDENT_VALIDATOR = MESSAGE_VALIDATORS["incidents"]
FINANCIAL_INCIDENT_SCHEMA = schema(
    {
        **COMMON,
        "kind": {"enum": ["financial"]},
        "status": {"enum": ["completed"]},
        "analysis_id": OID,
        "source_incident_id": OID,
        "updated_at": DATE,
        "eligibility_cutoff_at": DATE,
        "is_demo_seed": {"enum": [False]},
    },
    optional=("source_incident_id",),
)
PHASE5_INCIDENT_VALIDATOR = {
    "$jsonSchema": {
        "oneOf": [
            PHASE4_INCIDENT_VALIDATOR["$jsonSchema"],
            FINANCIAL_INCIDENT_SCHEMA["$jsonSchema"],
        ]
    }
}
audio_schema = schema(
    {
        **COMMON,
        "kind": {"enum": ["audio"]},
        "status": {"enum": ["completed"]},
        "updated_at": DATE,
        "eligibility_cutoff_at": DATE,
        "source": {"enum": ["audio"]},
        "is_demo_seed": {"enum": [False]},
        "analysis_id": OID,
        "preview": STRING,
        "indicator_count": INT,
    }
)
video_schema = schema(
    {
        **COMMON,
        "kind": {"enum": ["video"]},
        "status": {"enum": ["completed"]},
        "updated_at": DATE,
        "eligibility_cutoff_at": DATE,
        "source": {"enum": ["video"]},
        "is_demo_seed": {"enum": [False]},
        "analysis_id": OID,
        "preview": STRING,
        "indicator_count": INT,
    }
)
MESSAGE_VALIDATORS["incidents"] = {
    "$jsonSchema": {
        "oneOf": [
            *PHASE5_INCIDENT_VALIDATOR["$jsonSchema"]["oneOf"],
            audio_schema["$jsonSchema"],
            video_schema["$jsonSchema"],
        ]
    }
}
SourceKind = Literal["message", "audio", "video"]


@dataclass(frozen=True)
class IncidentEvidence:
    kind: SourceKind
    source: str
    result: dict
    preview: str
    indicator_count: int
    rules_version: str


class MessageStore:
    def __init__(self, auth: AuthStore):
        self.auth = auth
        self.incidents = auth.database[f"{auth.prefix}incidents"]
        self.results = auth.database[f"{auth.prefix}analysis_results"]
        self.setup_lock = Lock()
        self.initialized = False

    async def initialize(self):
        async with self.setup_lock:
            if self.initialized:
                return
            for name, validator in MESSAGE_VALIDATORS.items():
                await ensure_validated_collection(
                    self.auth.database,
                    f"{self.auth.prefix}{name}",
                    validator,
                )
            await self.incidents.create_index(
                [("owner_id", 1), ("created_at", -1), ("_id", -1)], name="owner_incidents"
            )
            await self.results.create_index(
                [("incident_id", 1), ("result_version", 1)],
                unique=True,
                name="incident_result_version",
            )
            await self.results.create_index(
                [("owner_id", 1), ("incident_id", 1), ("result_version", -1)],
                name="owner_incident_results",
            )
            for collection in (self.incidents, self.results):
                await collection.create_index(
                    "purge_at", expireAfterSeconds=0, name="message_retention"
                )
            self.initialized = True

    async def persist(self, identity, evidence: IncidentEvidence, correlation):
        owner = identity.user["_id"]
        instant = now_utc()
        now = instant.replace(microsecond=instant.microsecond // 1_000 * 1_000)
        common = {
            "owner_id": owner,
            "created_at": now,
            "schema_version": 1,
            "purge_at": now + timedelta(days=RETENTION_DAYS),
        }
        iid, aid = ObjectId(), ObjectId()
        incident = {
            **common,
            "_id": iid,
            "kind": evidence.kind,
            "status": "completed",
            "updated_at": now,
            "eligibility_cutoff_at": now,
            "source": evidence.source,
            "is_demo_seed": False,
            "analysis_id": aid,
            "preview": evidence.preview,
            "indicator_count": evidence.indicator_count,
        }
        analysis = {
            **common,
            "_id": aid,
            "incident_id": iid,
            "result_version": 1,
            "ruleset_version": evidence.rules_version,
            "result": evidence.result,
        }

        async def save(tx):
            if (
                await self.auth.fence_account(identity.user, tx) is None
                or await self.auth.live_session(
                    identity.session["_id"],
                    now_utc(),
                    tx,
                    owner=owner,
                )
                is None
            ):
                return False
            await self.incidents.insert_one(incident, session=tx)
            await self.results.insert_one(analysis, session=tx)
            await self.auth.audit(
                f"{evidence.kind}_analyzed",
                correlation,
                owner=owner,
                target=iid,
                target_type="incident",
                tx=tx,
            )
            return True

        return (incident, analysis) if await self.auth.transaction(save) else None

    async def list_owned(
        self, identity, limit, before, kind: SourceKind | None = None, criteria=None
    ):
        query = identity.owned(
            (criteria or {})
            | {"kind": kind or {"$in": ["message", "audio"]}, "purge_at": {"$gt": now_utc()}}
        )
        if before:
            stamp, iid = before
            query["$or"] = [
                {"created_at": {"$lt": stamp}},
                {"created_at": stamp, "_id": {"$lt": iid}},
            ]
        return (
            await self.incidents.find(query)
            .sort([("created_at", -1), ("_id", -1)])
            .limit(limit + 1)
            .to_list()
        )

    async def get_owned(self, identity, iid, tx=None):
        visible = {"purge_at": {"$gt": now_utc()}}
        incident = await self.incidents.find_one(
            identity.owned(visible | {"_id": iid, "kind": {"$in": ["message", "audio"]}}),
            session=tx,
        )
        if incident is None:
            return None
        analysis = await self.results.find_one(
            identity.owned(
                visible
                | {
                    "_id": incident["analysis_id"],
                    "incident_id": iid,
                }
            ),
            session=tx,
        )
        return (incident, analysis) if analysis else None
