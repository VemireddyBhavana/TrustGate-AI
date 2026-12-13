from asyncio import Lock
from dataclasses import dataclass
from datetime import timedelta
from typing import Literal

from bson import ObjectId
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.db.auth import (
    DATE,
    DIGEST,
    HEX32,
    INT,
    OID,
    STRING,
    AuthStore,
    ensure_validated_collection,
    schema,
)
from app.security.tokens import now_utc

RETENTION_DAYS = 90
VIDEO_QUEUE_CAPACITY = 10
COMMON = {"_id": OID, "owner_id": OID, "schema_version": INT, "created_at": DATE, "purge_at": DATE}
VIDEO_UPLOAD_SCHEMA = schema(
    {
        "_id": OID,
        "owner_id": OID,
        "schema_version": INT,
        "key_digest": DIGEST,
        "request_fingerprint": DIGEST,
        "status": {"enum": ["processing", "completed"]},
        "incident_id": OID,
        "created_at": DATE,
        "expires_at": DATE,
        "purge_at": DATE,
    },
    optional=("incident_id",),
)
VIDEO_JOB_SCHEMA = schema(
    {
        "_id": OID,
        "owner_id": OID,
        "schema_version": INT,
        "status": {"enum": ["processing", "completed"]},
        "fingerprint": DIGEST,
        "incident_id": OID,
        "created_at": DATE,
        "purge_at": DATE,
    },
    optional=("incident_id",),
)
VIDEO_WORKER_JOB_SCHEMA = schema(
    {
        "_id": OID,
        "schema_version": INT,
        "status": {"enum": ["queued", "running", "ready", "failed", "cancelled", "completed"]},
        "extension": {"enum": [".mp4", ".mov", ".webm", ".avi", ".mkv"]},
        "content_type": {
            "enum": [
                "video/mp4",
                "video/quicktime",
                "video/webm",
                "video/x-msvideo",
                "video/avi",
                "video/x-matroska",
                "application/octet-stream",
            ]
        },
        "size_bytes": INT,
        "timeout_seconds": {"bsonType": "int", "minimum": 10, "maximum": 120},
        "attempts": INT,
        "queue_expires_at": DATE,
        "created_at": DATE,
        "updated_at": DATE,
        "purge_at": DATE,
        "started_at": DATE,
        "deadline_at": DATE,
        "lease_until": DATE,
        "worker_id": HEX32,
        "result": {"bsonType": "object"},
        "error_code": {
            "enum": [
                "unsupported_video",
                "empty_video",
                "unreadable_video",
                "video_too_large",
                "video_too_long",
                "video_resolution_exceeded",
                "media_tools_unavailable",
                "media_timeout",
                "worker_storage_unavailable",
                "processing_failed",
                "job_expired",
            ]
        },
    },
    optional=(
        "started_at",
        "deadline_at",
        "lease_until",
        "worker_id",
        "result",
        "error_code",
        "incident_id",
    ),
)
VIDEO_QUEUE_STATE_SCHEMA = schema(
    {
        "_id": {"enum": ["global"]},
        "schema_version": INT,
        "queued_count": {"bsonType": "int", "minimum": 0},
    }
)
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
MESSAGE_VALIDATORS["incidents"] = {
    "$jsonSchema": {
        "oneOf": [
            *PHASE5_INCIDENT_VALIDATOR["$jsonSchema"]["oneOf"],
            audio_schema["$jsonSchema"],
        ]
    }
}
PHASE9_INCIDENT_VALIDATOR = MESSAGE_VALIDATORS["incidents"]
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
            *PHASE9_INCIDENT_VALIDATOR["$jsonSchema"]["oneOf"],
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


class VideoQueueFull(RuntimeError):
    pass


class MessageStore:
    def __init__(self, auth: AuthStore):
        self.auth = auth
        self.incidents = auth.database[f"{auth.prefix}incidents"]
        self.results = auth.database[f"{auth.prefix}analysis_results"]
        self.video_uploads = auth.database[f"{auth.prefix}video_uploads"]
        self.video_jobs = auth.database[f"{auth.prefix}video_jobs"]
        self.video_worker_jobs = auth.database[f"{auth.prefix}video_worker_jobs"]
        self.video_queue_state = auth.database[f"{auth.prefix}video_queue_state"]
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
                    legacy=PHASE9_INCIDENT_VALIDATOR if name == "incidents" else None,
                )
            await ensure_validated_collection(
                self.auth.database, f"{self.auth.prefix}video_uploads", VIDEO_UPLOAD_SCHEMA
            )
            await ensure_validated_collection(
                self.auth.database, f"{self.auth.prefix}video_jobs", VIDEO_JOB_SCHEMA
            )
            await ensure_validated_collection(
                self.auth.database,
                f"{self.auth.prefix}video_worker_jobs",
                VIDEO_WORKER_JOB_SCHEMA,
            )
            await ensure_validated_collection(
                self.auth.database,
                f"{self.auth.prefix}video_queue_state",
                VIDEO_QUEUE_STATE_SCHEMA,
            )
            if await self.video_queue_state.find_one({"_id": "global"}) is None:
                queued_count = await self.video_worker_jobs.count_documents({"status": "queued"})
                try:
                    await self.video_queue_state.insert_one(
                        {"_id": "global", "schema_version": 1, "queued_count": queued_count}
                    )
                except DuplicateKeyError:
                    pass
            await self.video_uploads.create_index(
                [("owner_id", 1), ("key_digest", 1)], unique=True, name="owner_video_idempotency"
            )
            await self.video_uploads.create_index(
                "purge_at", expireAfterSeconds=0, name="video_idempotency_ttl"
            )
            await self.video_jobs.create_index(
                [("owner_id", 1), ("_id", 1)], name="owner_video_jobs"
            )
            await self.video_jobs.create_index(
                "purge_at", expireAfterSeconds=0, name="owner_video_jobs_ttl"
            )
            await self.video_worker_jobs.create_index(
                [("status", 1), ("created_at", 1)], name="video_jobs_queue"
            )
            await self.video_worker_jobs.create_index(
                "purge_at", expireAfterSeconds=0, name="video_worker_jobs_ttl"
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

    async def reserve_video(self, identity, key_digest, fingerprint, now):
        owner = identity.user["_id"]
        row = {
            "_id": ObjectId(),
            "owner_id": owner,
            "schema_version": 1,
            "key_digest": key_digest,
            "request_fingerprint": fingerprint,
            "status": "processing",
            "created_at": now,
            "expires_at": now + timedelta(minutes=10),
            "purge_at": now + timedelta(days=RETENTION_DAYS),
        }

        async def save(tx):
            if (
                await self.auth.fence_account(identity.user, tx) is None
                or await self.auth.live_session(identity.session["_id"], now_utc(), tx, owner=owner)
                is None
            ):
                return False
            await self.video_uploads.insert_one(row, session=tx)
            return True

        try:
            created = await self.auth.transaction(save)
        except DuplicateKeyError:
            created = False
        if created:
            return row, True
        existing = await self.video_uploads.find_one(
            identity.owned({"key_digest": key_digest, "purge_at": {"$gt": now}})
        )
        if existing and existing["status"] == "processing" and existing["expires_at"] <= now:
            current_job = await self.video_worker_jobs.find_one(
                {"_id": existing["_id"], "purge_at": {"$gt": now}}
            )
            if current_job and current_job["status"] in {
                "queued",
                "running",
                "ready",
                "failed",
                "completed",
            }:
                return existing, False

            async def reclaim(tx):
                if (
                    await self.auth.fence_account(identity.user, tx) is None
                    or await self.auth.live_session(
                        identity.session["_id"], now_utc(), tx, owner=owner
                    )
                    is None
                ):
                    return None
                return await self.video_uploads.find_one_and_update(
                    identity.owned(
                        {
                            "_id": existing["_id"],
                            "status": "processing",
                            "expires_at": {"$lte": now},
                            "purge_at": {"$gt": now},
                        }
                    ),
                    {
                        "$set": {
                            "request_fingerprint": fingerprint,
                            "created_at": now,
                            "expires_at": now + timedelta(minutes=10),
                        }
                    },
                    return_document=ReturnDocument.AFTER,
                    session=tx,
                )

            reclaimed = await self.auth.transaction(reclaim)
            if reclaimed:
                return reclaimed, True
            existing = await self.video_uploads.find_one(
                identity.owned({"key_digest": key_digest, "purge_at": {"$gt": now}})
            )
        return (existing, False) if existing else (None, False)

    async def enqueue_video(
        self,
        identity,
        reservation_id,
        fingerprint,
        extension,
        content_type,
        size_bytes,
        timeout_seconds,
        now,
        queue_seconds,
    ):
        owner = identity.user["_id"]
        owner_job = {
            "_id": reservation_id,
            "owner_id": owner,
            "schema_version": 1,
            "status": "processing",
            "fingerprint": fingerprint,
            "created_at": now,
            "purge_at": now + timedelta(days=RETENTION_DAYS),
        }
        worker_job = {
            "_id": reservation_id,
            "schema_version": 1,
            "status": "queued",
            "extension": extension,
            "content_type": content_type,
            "size_bytes": size_bytes,
            "timeout_seconds": timeout_seconds,
            "attempts": 0,
            "queue_expires_at": now + timedelta(seconds=queue_seconds),
            "created_at": now,
            "updated_at": now,
            "purge_at": now + timedelta(days=RETENTION_DAYS),
        }

        async def save(tx):
            if (
                await self.auth.fence_account(identity.user, tx) is None
                or await self.auth.live_session(identity.session["_id"], now_utc(), tx, owner=owner)
                is None
            ):
                return False
            reservation = await self.video_uploads.find_one(
                identity.owned(
                    {
                        "_id": reservation_id,
                        "status": "processing",
                        "request_fingerprint": fingerprint,
                        "expires_at": {"$gt": now},
                    }
                ),
                session=tx,
            )
            if reservation is None:
                return False
            capacity = await self.video_queue_state.find_one_and_update(
                {"_id": "global", "queued_count": {"$lt": VIDEO_QUEUE_CAPACITY}},
                {"$inc": {"queued_count": 1}},
                return_document=ReturnDocument.AFTER,
                session=tx,
            )
            if capacity is None:
                return "full"
            await self.video_jobs.insert_one(owner_job, session=tx)
            await self.video_worker_jobs.insert_one(worker_job, session=tx)
            updated = await self.video_uploads.update_one(
                identity.owned({"_id": reservation_id, "status": "processing"}),
                {"$set": {"expires_at": worker_job["queue_expires_at"] + timedelta(minutes=3)}},
                session=tx,
            )
            if updated.modified_count != 1:
                raise RuntimeError("Video idempotency reservation changed while enqueueing.")
            return True

        outcome = await self.auth.transaction(save)
        if outcome == "full":
            raise VideoQueueFull
        if not outcome:
            return None
        return {**owner_job, **worker_job}

    async def cancel_video(self, identity, job_id):
        owner = identity.user["_id"]
        instant = now_utc()

        async def cancel(tx):
            if (
                await self.auth.fence_account(identity.user, tx) is None
                or await self.auth.live_session(identity.session["_id"], instant, tx, owner=owner)
                is None
            ):
                return None
            visible = await self.video_jobs.find_one(
                identity.owned({"_id": job_id, "purge_at": {"$gt": instant}}),
                session=tx,
            )
            if visible is None:
                return None
            cancelled = await self.video_worker_jobs.find_one_and_update(
                {"_id": job_id, "status": "queued"},
                {
                    "$set": {"status": "cancelled", "updated_at": instant},
                    "$unset": {"worker_id": "", "lease_until": "", "result": ""},
                },
                return_document=ReturnDocument.AFTER,
                session=tx,
            )
            if cancelled is not None:
                updated = await self.video_queue_state.update_one(
                    {"_id": "global", "queued_count": {"$gt": 0}},
                    {"$inc": {"queued_count": -1}},
                    session=tx,
                )
                if updated.modified_count != 1:
                    raise RuntimeError("Video queue capacity state is inconsistent.")
                return cancelled
            return await self.video_worker_jobs.find_one(
                {"_id": job_id, "purge_at": {"$gt": instant}},
                session=tx,
            )

        return await self.auth.transaction(cancel)

    async def get_video_job(self, identity, job_id):
        owner_job = await self.video_jobs.find_one(
            identity.owned({"_id": job_id, "purge_at": {"$gt": now_utc()}})
        )
        if owner_job is None:
            return None
        worker_job = await self.video_worker_jobs.find_one(
            {"_id": job_id, "purge_at": {"$gt": now_utc()}}
        )
        if worker_job is None:
            return {**owner_job, "status": "failed", "error_code": "worker_storage_unavailable"}
        return {**worker_job, **owner_job, "status": worker_job["status"]}

    async def release_video(self, identity, reservation_id, fingerprint):
        await self.video_uploads.delete_one(
            identity.owned(
                {
                    "_id": reservation_id,
                    "status": "processing",
                    "request_fingerprint": fingerprint,
                }
            )
        )

    async def persist(
        self,
        identity,
        evidence: IncidentEvidence,
        correlation,
        *,
        video_reservation=None,
        video_fingerprint=None,
        video_job_id=None,
    ):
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
            if video_reservation is not None:
                reservation = await self.video_uploads.find_one(
                    identity.owned(
                        {
                            "_id": video_reservation,
                            "status": "processing",
                            "expires_at": {"$gt": now},
                        }
                    ),
                    session=tx,
                )
                if reservation is None:
                    return False
            if video_job_id is not None:
                job = await self.video_jobs.find_one(
                    identity.owned(
                        {
                            "_id": video_job_id,
                            "status": "processing",
                            "fingerprint": video_fingerprint,
                        }
                    ),
                    session=tx,
                )
                if job is None:
                    return False
                worker_job = await self.video_worker_jobs.find_one(
                    {"_id": video_job_id, "status": "ready"}, session=tx
                )
                if worker_job is None:
                    return False
            await self.incidents.insert_one(incident, session=tx)
            await self.results.insert_one(analysis, session=tx)
            if video_reservation is not None:
                updated = await self.video_uploads.update_one(
                    identity.owned(
                        {
                            "_id": video_reservation,
                            "status": "processing",
                            "request_fingerprint": video_fingerprint,
                        }
                    ),
                    {"$set": {"status": "completed", "incident_id": iid}},
                    session=tx,
                )
                if updated.modified_count != 1:
                    raise RuntimeError("Video idempotency reservation changed during persistence.")
            if video_job_id is not None:
                owner_updated = await self.video_jobs.update_one(
                    identity.owned(
                        {
                            "_id": video_job_id,
                            "status": "processing",
                            "fingerprint": video_fingerprint,
                        }
                    ),
                    {
                        "$set": {
                            "status": "completed",
                            "incident_id": iid,
                        },
                    },
                    session=tx,
                )
                worker_updated = await self.video_worker_jobs.update_one(
                    {"_id": video_job_id, "status": "ready"},
                    {
                        "$set": {"status": "completed", "updated_at": now},
                        "$unset": {"result": "", "worker_id": "", "lease_until": ""},
                    },
                    session=tx,
                )
                if owner_updated.modified_count != 1 or worker_updated.modified_count != 1:
                    raise RuntimeError("Video job changed during persistence.")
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
            | {
                "kind": kind or {"$in": ["message", "audio", "video"]},
                "purge_at": {"$gt": now_utc()},
            }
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
            identity.owned(visible | {"_id": iid, "kind": {"$in": ["message", "audio", "video"]}}),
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
