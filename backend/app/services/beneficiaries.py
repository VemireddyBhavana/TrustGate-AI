import re
from datetime import timedelta

from bson import ObjectId
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.analysis.financial import mask_reference
from app.core.errors import ApiError
from app.db.financial import financial_now
from app.db.messages import RETENTION_DAYS
from app.security.pagination import before_query, cursor_for, decode_cursor


def unavailable(request_id):
    return ApiError(
        404,
        "financial_record_unavailable",
        "This financial record is unavailable.",
        correlation=request_id,
    )


async def owner_page(collection, tokens, owner, scope, query, limit, cursor, rid):
    oid = owner.user["_id"]
    before = decode_cursor(tokens, scope, oid, cursor, rid) if cursor else None
    records = await (
        collection.find(owner.owned(query | before_query(before)))
        .sort([("created_at", -1), ("_id", -1)])
        .limit(limit + 1)
        .to_list()
    )
    return records[:limit], cursor_for(tokens, scope, oid, records[limit - 1]) if len(
        records
    ) > limit else None


class BeneficiaryService:
    def __init__(self, store, tokens):
        self.store = store
        self.tokens = tokens

    async def load(self, identity, bid, tx=None):
        return await self.store.beneficiaries.find_one(identity.owned({"_id": bid}), session=tx)

    async def public(self, identity, item):
        at = financial_now()
        count = await self.store.transactions.count_documents(
            identity.owned(
                {
                    "beneficiary_id": item["_id"],
                    "destination_version": item["destination_version"],
                    "state": "completed",
                    "purge_at": {"$gt": at},
                    "decided_at": {"$gte": at - timedelta(days=RETENTION_DAYS), "$lt": at},
                }
            )
        )
        return {
            "id": str(item["_id"]),
            "displayName": item["display_name"],
            "referenceHint": mask_reference(item["reference"]),
            "method": item["method"],
            "status": item["status"],
            "version": item["version"],
            "destinationVersion": item["destination_version"],
            "createdAt": item["created_at"],
            "updatedAt": item["updated_at"],
            "completedCount": count,
            "historyStatus": "prior_completed" if count else "unfamiliar",
            "simulation": True,
        }

    async def insert(self, identity, data, rid, tx):
        at = financial_now()
        row = identity.owned(
            {
                "_id": ObjectId(),
                "display_name": data.displayName,
                "reference": data.recipientReference,
                "method": data.method,
                "version": 1,
                "destination_version": 1,
                "status": "active",
                "created_at": at,
                "updated_at": at,
                "schema_version": 1,
            }
        )
        await self.store.beneficiaries.insert_one(row, session=tx)
        await self.store.auth.audit(
            "beneficiary_created",
            rid,
            owner=identity.user["_id"],
            target=row["_id"],
            target_type="beneficiary",
            tx=tx,
        )
        return row

    async def create(self, identity, data, rid):
        async def action(tx):
            return await self.insert(identity, data, rid, tx)

        try:
            row = await self.store.write(identity, rid, action)
        except DuplicateKeyError:
            raise self.duplicate(rid) from None
        return await self.public(identity, row)
    @staticmethod
    def duplicate(rid):
        return ApiError(
            409,
            "duplicate_recipient",
            "This simulator destination already exists.",
            correlation=rid,
        )

    async def detail(self, owner, bid, rid):
        row = await self.load(owner, bid)
        if row is None:
            await self.store.auth.audit(
                "financial_access_denied",
                rid,
                owner=owner.user["_id"],
                target_type="beneficiary",
                outcome="failure",
            )
            raise unavailable(rid)
        return await self.public(owner, row)

    async def list(self, owner, status, limit, cursor, rid, search=None):
        query = {"status": status} if status else {}
        scope = f"beneficiaries:{status}"
        keyword = search.strip() if search else ""
        if keyword:
            query["display_name"] = {"$regex": re.escape(keyword), "$options": "i"}
            scope = f"{scope}:{keyword}"
        rows, next_cursor = await owner_page(
            self.store.beneficiaries,
            self.tokens,
            owner,
            scope,
            query,
            limit,
            cursor,
            rid,
        )
        return {"items": [await self.public(owner, row) for row in rows], "nextCursor": next_cursor}

    async def change(self, identity, bid, expected, rid, data=None):
        async def action(tx):
            item = await self.load(identity, bid, tx)
            if item is None:
                raise unavailable(rid)
            if item["version"] != expected or item["status"] != "active":
                raise ApiError(
                    409,
                    "recipient_state_conflict",
                    "Reload the recipient and try again.",
                    correlation=rid,
                )
            now = financial_now()
            if data is None:
                fields = {"status": "archived"}
            else:
                fields = {
                    key: value
                    for key, value in {
                        "display_name": data.displayName,
                        "reference": data.recipientReference,
                        "method": data.method,
                    }.items()
                    if value is not None and item[key] != value
                }
            if not fields:
                return item
            if {"reference", "method"} & fields.keys():
                fields.update(
                    destination_version=item["destination_version"] + 1, destination_changed_at=now
                )
            result = await self.store.beneficiaries.find_one_and_update(
                identity.owned({"_id": bid, "version": expected, "status": "active"}),
                {"$set": fields | {"updated_at": now}, "$inc": {"version": 1}},
                session=tx,
                return_document=ReturnDocument.AFTER,
            )
            # Keep the old payment snapshot and remove its ability to enter review.
            await self.store.transactions.update_many(
                identity.owned(
                    {
                        "beneficiary_id": bid,
                        "state": "ready_for_review",
                        "purge_at": {"$gt": now},
                    }
                ),
                {
                    "$set": {
                        "state": "paused",
                        "gate": "verification_required",
                        "updated_at": now,
                        "last_reason_code": "beneficiary_changed",
                    },
                    "$inc": {"state_version": 1},
                },
                session=tx,
            )
            event = "beneficiary_archived" if data is None else "beneficiary_updated"
            await self.store.auth.audit(
                event, rid, owner=identity.user["_id"], target=bid, target_type="beneficiary", tx=tx
            )
            return result

        try:
            row = await self.store.write(identity, rid, action)
        except DuplicateKeyError:
            raise self.duplicate(rid) from None
        return await self.public(identity, row)
