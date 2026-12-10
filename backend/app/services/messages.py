import re
from datetime import UTC, datetime, time

from anyio import Semaphore, WouldBlock, to_thread
from bson import ObjectId

from app.analysis.scanner import Scanner
from app.core.errors import ApiError
from app.db.messages import IncidentEvidence, MessageStore
from app.security.pagination import cursor_for, decode_cursor


def public_incident(incident, analysis=None):
    payload = {
        "id": str(incident["_id"]),
        "kind": incident["kind"],
        "status": incident["status"],
        "source": incident["source"],
        "createdAt": incident["created_at"].isoformat().replace("+00:00", "Z"),
        "updatedAt": incident["updated_at"].isoformat().replace("+00:00", "Z"),
        "isDemoSeed": False,
        "analysisId": str(incident["analysis_id"]),
        "preview": incident["preview"],
        "indicatorCount": incident["indicator_count"],
    }
    if analysis:
        payload["latestAnalysis"] = {
            "id": str(analysis["_id"]),
            "resultVersion": analysis["result_version"],
            **analysis["result"],
        }
    return payload


class MessageService:
    def __init__(self, scanner: Scanner, auth):
        self.scanner = scanner
        self.auth = auth
        self.store = MessageStore(auth.store)
        self.slots = Semaphore(2)

    async def submit(self, message, owner, request_id):
        oid = str(owner.user["_id"])
        await self.auth.throttle(
            "message_scan", "owner", oid, self.auth.settings.scam_scan_limit, request_id
        )
        try:
            self.slots.acquire_nowait()
        except WouldBlock:
            raise ApiError(
                503,
                "analysis_busy",
                "The scanner is busy. Try again shortly.",
                correlation=request_id,
            ) from None
        try:
            result = await to_thread.run_sync(self.scanner.analyze, message)
        finally:
            self.slots.release()
        # Save a bounded extracted cue and omit the free-form submitted text.
        preview = result.signals[0].evidence if result.signals else "No evidence excerpt stored"
        evidence = IncidentEvidence(
            "message",
            message.source,
            result.model_dump(),
            preview,
            len(result.signals),
            result.rulesetVersion,
        )
        pair = await self.store.persist(owner, evidence, request_id)
        if pair is None:
            raise ApiError(
                401, "authentication_required", "Sign in to continue.", correlation=request_id
            )
        return public_incident(*pair)
    async def list(
        self, owner, request_id, limit, cursor, kind=None, status=None, search=None,
        start=None, end=None,
    ):
        await self.auth.throttle(
            "message_read",
            "owner",
            str(owner.user["_id"]),
            self.auth.settings.scam_read_limit,
            request_id,
        )
        oid = owner.user["_id"]
        scope = f"incident_cursor:{kind}" if kind else "incident_cursor"
        criteria = {}
        keyword = search.strip() if search else ""
        if keyword:
            criteria["preview"] = {"$regex": re.escape(keyword), "$options": "i"}
        if status:
            criteria["status"] = status
        if start or end:
            if start and end and start >= end:
                raise ApiError(
                    422, "invalid_date_range", "Choose an end date after the start date.",
                    correlation=request_id,
                )
            criteria["created_at"] = (
                {"$gte": datetime.combine(start, time.min, tzinfo=UTC)} if start else {}
            ) | ({"$lt": datetime.combine(end, time.min, tzinfo=UTC)} if end else {})
        if criteria:
            scope = f"{scope}:{status}:{start}:{end}:{keyword}"
        before = decode_cursor(self.auth.tokens, scope, oid, cursor, request_id) if cursor else None
        rows = await self.store.list_owned(owner, limit, before, kind, criteria)
        return {
            "items": [public_incident(item) for item in rows[:limit]],
            "nextCursor": cursor_for(self.auth.tokens, scope, oid, rows[limit - 1])
            if len(rows) > limit
            else None,
        }

    async def detail(self, owner, request_id, iid):
        await self.auth.throttle(
            "message_read",
            "owner",
            str(owner.user["_id"]),
            self.auth.settings.scam_read_limit,
            request_id,
        )
        pair = await self.store.get_owned(owner, ObjectId(iid)) if ObjectId.is_valid(iid) else None
        if not pair:
            raise ApiError(
                404, "incident_unavailable", "This incident is unavailable.", correlation=request_id
            )
        return public_incident(*pair)
