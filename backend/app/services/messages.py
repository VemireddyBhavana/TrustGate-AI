from anyio import Semaphore, WouldBlock, to_thread
from bson import ObjectId

from app.analysis.scanner import Scanner
from app.core.errors import ApiError
from app.db.messages import MessageStore
from app.security.pagination import cursor_for, decode_cursor


def public_incident(incident, analysis=None):
    payload = {
        "id": str(incident["_id"]),
        "kind": "message",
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
        pair = await self.store.persist(owner, message.source, result, preview, request_id)
        if pair is None:
            raise ApiError(
                401, "authentication_required", "Sign in to continue.", correlation=request_id
            )
        return public_incident(*pair)

    def cursor(self, identity, row):
        return cursor_for(self.auth.tokens, "incident_cursor", identity.user["_id"], row)

    def parse_cursor(self, identity, cursor, request_id):
        return decode_cursor(
            self.auth.tokens, "incident_cursor", identity.user["_id"], cursor, request_id
        )

    async def list(self, owner, request_id, limit, cursor):
        await self.auth.throttle(
            "message_read",
            "owner",
            str(owner.user["_id"]),
            self.auth.settings.scam_read_limit,
            request_id,
        )
        before = self.parse_cursor(owner, cursor, request_id) if cursor else None
        rows = await self.store.list_owned(owner, limit, before)
        return {
            "items": [public_incident(item) for item in rows[:limit]],
            "nextCursor": self.cursor(owner, rows[limit - 1]) if len(rows) > limit else None,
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
