import hmac
from datetime import UTC, datetime, time, timedelta

from bson import ObjectId
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.analysis.financial import (
    ASSESSMENT_MINUTES,
    RULE_VERSION,
    SNAPSHOT_VERSION,
    canonical_digest,
    evaluate_payment,
    mask_reference,
    snapshot_digest,
)
from app.core.errors import ApiError
from app.db.financial import FinancialStore, financial_now
from app.db.messages import RETENTION_DAYS
from app.db.risk import RiskStore, payment_binding
from app.services.beneficiaries import BeneficiaryService, owner_page, unavailable
from app.services.risk import bound_payment


def stale(rid):
    return ApiError(
        409, "assessment_stale", "Review the current details and assess again.", correlation=rid
    )


def credential_error(rid):
    return ApiError(
        422,
        "credential_disclosure",
        "Keep credentials private. This request is restricted.",
        correlation=rid,
    )


def source_text(pair):
    if pair is None:
        return None
    incident, analysis = pair
    result = analysis["result"]
    if incident["kind"] == "message":
        return result
    transcript = result.get("textAnalysis")
    return transcript | {"evidenceOrigin": "audio_transcript"} if transcript else None


def public_assessment(incident, result):
    record = result["result"]
    payment = record["payment"]
    return {
        "id": str(incident["_id"]),
        "kind": "financial",
        "status": incident["status"],
        "createdAt": incident["created_at"],
        "updatedAt": incident["updated_at"],
        "sourceIncidentId": str(incident["source_incident_id"])
        if "source_incident_id" in incident
        else None,
        "simulation": True,
        "latestAnalysis": {
            "id": str(result["_id"]),
            "resultVersion": result["result_version"],
            **{name: value for name, value in record.items() if name != "payment"},
            "payment": {
                name: value for name, value in payment.items() if name != "recipientReference"
            }
            | {"referenceHint": mask_reference(payment["recipientReference"])},
            "validUntil": incident["created_at"] + timedelta(minutes=ASSESSMENT_MINUTES),
        },
    }


def checked_snapshot(row, rid):
    snapshot = row["snapshot"]
    try:
        valid = hmac.compare_digest(snapshot_digest(snapshot), row["snapshot_digest"])
    except (ValueError, TypeError, KeyError):
        valid = False
    if not valid or any(
        snapshot[key] != value
        for key, value in {
            "version": row["snapshot_version"],
            "ownerId": str(row["owner_id"]),
            "transactionId": str(row["_id"]),
            "incidentId": str(row["incident_id"]),
            "assessmentId": str(row["assessment_id"]),
            "assessmentVersion": row["assessment_version"],
            "beneficiaryId": str(row["beneficiary_id"]),
            "destinationVersion": row["destination_version"],
            "amountMinor": row["amount_minor"],
            "currency": row["currency"],
        }.items()
    ):
        raise ApiError(
            409, "snapshot_integrity", "Payment details failed an integrity check.", correlation=rid
        )
    return snapshot


def public_simulation(row, rid, *, replayed=False):
    snapshot = checked_snapshot(row, rid)
    state, gate, reason = row["state"], row["gate"], row["last_reason_code"]
    if state == "ready_for_review" and row["assessment_valid_until"] <= financial_now():
        state, gate, reason = "paused", "verification_required", "assessment_stale"
    return {
        "id": str(row["_id"]),
        "incidentId": str(row["incident_id"]),
        "assessmentId": str(row["assessment_id"]),
        "amountMinor": row["amount_minor"],
        "currency": row["currency"],
        "beneficiaryId": snapshot["beneficiaryId"],
        "beneficiaryName": snapshot["beneficiaryName"],
        "referenceHint": mask_reference(snapshot["recipientReference"]),
        "method": snapshot["method"],
        "purpose": snapshot["purpose"],
        "state": state,
        "stateVersion": row["state_version"],
        "gate": gate,
        "reasonCode": reason,
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
        "assessmentValidUntil": row["assessment_valid_until"],
        "findings": row["review_findings"],
        "snapshotDigest": row["snapshot_digest"],
        "simulation": True,
        "replayed": replayed,
    }


class FinancialService:
    def __init__(self, messages):
        self.store = FinancialStore(messages.store)
        self.auth = messages.auth
        self.settings = self.auth.settings
        self.beneficiaries = BeneficiaryService(self.store, self.auth.tokens)
        self.risk = RiskStore(self.store.auth)

    async def throttle(self, owner, rid, *, write=False):
        maximum = self.settings.finance_write_limit if write else self.settings.finance_read_limit
        await self.auth.throttle(
            "finance_write" if write else "finance_read",
            "owner",
            str(owner.user["_id"]),
            maximum,
            rid,
        )

    async def source(self, owner, source_id, tx):
        return await self.store.messages.get_owned(owner, source_id, tx) if source_id else None

    async def lookup(self, owner, aid, rid):
        pair = await self.store.find_assessment(owner, aid)
        if pair is None:
            raise unavailable(rid)
        return public_assessment(*pair)

    async def assess(self, owner, data, rid):
        async def action(tx):
            now = financial_now()
            source_id = ObjectId(data.sourceIncidentId) if data.sourceIncidentId else None
            original = await self.source(owner, source_id, tx)
            if source_id and original is None:
                raise unavailable(rid)
            if data.newRecipient is not None:
                recipient = await self.beneficiaries.insert(owner, data.newRecipient, rid, tx)
            else:
                recipient = await self.beneficiaries.load(owner, ObjectId(data.beneficiaryId), tx)
            if recipient is None or recipient["status"] != "active":
                raise unavailable(rid)
            amount = data.amountMinor
            history = await self.store.evidence(owner, recipient, amount, now, self.settings, tx)
            evaluation = evaluate_payment(
                recipient,
                amount,
                history,
                source_text(original),
                now,
                self.settings,
                newly_entered=data.newRecipient is not None,
            )
            iid, aid = ObjectId(), ObjectId()
            common = owner.owned(
                {
                    "schema_version": 1,
                    "created_at": now,
                    "purge_at": now + timedelta(days=RETENTION_DAYS),
                }
            )
            incident = common | {
                "_id": iid,
                "kind": "financial",
                "status": "completed",
                "analysis_id": aid,
                "updated_at": now,
                "is_demo_seed": False,
                "eligibility_cutoff_at": original[0]["eligibility_cutoff_at"] if original else now,
            }
            if original:
                incident["source_incident_id"] = source_id
            payment = {
                "beneficiaryId": str(recipient["_id"]),
                "beneficiaryName": recipient["display_name"],
                "recipientReference": recipient["reference"],
                "method": recipient["method"],
                "destinationVersion": recipient["destination_version"],
                "beneficiaryVersion": recipient["version"],
                "amountMinor": amount,
                "currency": "INR",
                "purpose": data.purpose,
            }
            result = common | {
                "_id": aid,
                "incident_id": iid,
                "ruleset_version": RULE_VERSION,
                "result_version": 1,
                "result": evaluation
                | {
                    "payment": payment,
                    "sourceAnalysisId": str(original[1]["_id"]) if original else None,
                    "sourceAnalysisVersion": original[1]["result_version"] if original else None,
                    "confirmedIncidentDetails": data.confirmIncidentDetails,
                },
            }
            await self.store.incidents.insert_one(incident, session=tx)
            await self.store.results.insert_one(result, session=tx)
            for event in ("financial_assessment_requested", "financial_assessment_completed"):
                await self.store.auth.audit(
                    event, rid, owner=owner.user["_id"], target=iid, target_type="incident", tx=tx
                )
            if evaluation["credentialRestricted"]:
                await self.audit_restriction(owner, iid, rid, tx)
            return public_assessment(incident, result)

        try:
            result = await self.store.write(owner, rid, action)
        except DuplicateKeyError:
            raise self.beneficiaries.duplicate(rid) from None
        latest = result["latestAnalysis"]
        if (
            owner.user["email_verified"]
            and owner.user.get("security_alerts_enabled", False)
            and self.auth.email.configured
            and latest.get("provisionalStatus") in {"paused", "restricted"}
        ):
            await self.auth.email.send_financial_alert(
                owner.user["email_normalized"],
                owner.user["display_name"],
                latest["id"],
                f"financial-assessment/{latest['id']}",
                rid,
            )
        return result

    async def audit_restriction(self, owner, iid, rid, tx):
        await self.store.auth.audit(
            "payment_request_restricted",
            rid,
            owner=owner.user["_id"],
            target=iid,
            target_type="incident",
            reason="credential_disclosure",
            tx=tx,
        )

    async def by_key(self, owner, key, tx=None):
        return await self.store.transactions.find_one(
            owner.owned({"request_key_digest": key}), session=tx
        )

    async def combined_disposition(self, owner, incident, analysis, now, tx):
        assessment = await self.risk.for_payment(owner, analysis["_id"], now, tx)
        if assessment is None or assessment["disposition"] == "restricted":
            return assessment["disposition"] if assessment else None
        expected = payment_binding(owner.user["_id"], bound_payment(incident, analysis))
        if (
            not hmac.compare_digest(expected, assessment["binding_digest"])
            or assessment["expires_at"] <= now
        ):
            return "paused"
        for reference in assessment["result"]["sources"]:
            if reference["kind"] == "financial":
                continue
            source = await self.source(owner, ObjectId(reference["incidentId"]), tx)
            if source is None or (
                str(source[1]["_id"]), source[1]["result_version"]
            ) != (reference["analysisId"], reference["version"]):
                return "paused"
        return assessment["disposition"]

    async def retry(self, owner, prior, fingerprint, rid, tx=None):
        if not hmac.compare_digest(prior["request_fingerprint"], fingerprint):
            raise ApiError(
                409,
                "idempotency_conflict",
                "This request key already belongs to other details.",
                correlation=rid,
            )
        if prior["purge_at"] <= financial_now():
            raise stale(rid)
        result = public_simulation(prior, rid, replayed=True)
        await self.store.auth.audit(
            "simulation_replayed",
            rid,
            owner=owner.user["_id"],
            target=prior["_id"],
            target_type="simulation",
            tx=tx,
        )
        return result

    async def submit(self, owner, data, raw_key, rid):
        oid, iid, aid = owner.user["_id"], ObjectId(data.incidentId), ObjectId(data.assessmentId)
        key = self.auth.tokens.digest("simulation_create", f"{oid}:{raw_key}")
        fingerprint = canonical_digest([str(iid), str(aid)])
        prior = await self.by_key(owner, key)
        if prior:
            await self.throttle(owner, rid)
            return await self.retry(owner, prior, fingerprint, rid)
        await self.throttle(owner, rid, write=True)

        async def action(tx):
            existing = await self.by_key(owner, key, tx)
            if existing:
                return await self.retry(owner, existing, fingerprint, rid, tx)
            pair = await self.store.find_assessment(owner, aid, tx)
            if pair is None or pair[0]["_id"] != iid:
                raise unavailable(rid)
            incident, analysis = pair
            now = financial_now()
            valid_until = incident["created_at"] + timedelta(minutes=ASSESSMENT_MINUTES)
            if valid_until <= now:
                raise stale(rid)
            result = analysis["result"]
            if result["credentialRestricted"]:
                await self.audit_restriction(owner, iid, rid, tx)
                return None
            payment = result["payment"]
            recipient = await self.beneficiaries.load(owner, ObjectId(payment["beneficiaryId"]), tx)
            if (
                not recipient
                or recipient["status"] != "active"
                or recipient["version"] != payment["beneficiaryVersion"]
            ):
                raise stale(rid)
            source_id = incident.get("source_incident_id")
            source = await self.source(owner, source_id, tx)
            if source_id and (
                not source
                or str(source[1]["_id"]) != result["sourceAnalysisId"]
                or source[1]["result_version"] != result["sourceAnalysisVersion"]
            ):
                raise stale(rid)
            combined = await self.combined_disposition(owner, incident, analysis, now, tx)
            if combined == "restricted":
                await self.audit_restriction(owner, iid, rid, tx)
                await self.store.auth.audit(
                    "risk_simulation_denied", rid, owner=oid, target=iid,
                    target_type="incident", outcome="failure",
                    reason="credential_disclosure", tx=tx,
                )
                return None
            history = await self.store.evidence(
                owner, recipient, payment["amountMinor"], now, self.settings, tx
            )
            current = evaluate_payment(
                recipient,
                payment["amountMinor"],
                history,
                source_text(source),
                now,
                self.settings,
                newly_entered=result["beneficiaryHistoryStatus"] == "newly_entered",
            )
            if current["credentialRestricted"]:
                await self.audit_restriction(owner, iid, rid, tx)
                return None
            tid = ObjectId()
            snapshot = {
                "version": SNAPSHOT_VERSION,
                "ownerId": str(oid),
                "incidentId": str(iid),
                "transactionId": str(tid),
                "assessmentId": str(aid),
                "assessmentVersion": analysis["result_version"],
                **{
                    field: payment[field]
                    for field in (
                        "currency",
                        "amountMinor",
                        "beneficiaryId",
                        "beneficiaryName",
                        "recipientReference",
                        "destinationVersion",
                        "method",
                        "purpose",
                    )
                },
                "sourceIncidentId": str(source_id) if source_id else None,
                "sourceAnalysisId": result["sourceAnalysisId"],
                "sourceAnalysisVersion": result["sourceAnalysisVersion"],
            }
            reviewable = (
                result["provisionalStatus"] == current["provisionalStatus"] == "ready_for_review"
                and combined != "paused"
            )
            row = owner.owned(
                {
                    "_id": tid,
                    "incident_id": iid,
                    "assessment_id": aid,
                    "assessment_version": analysis["result_version"],
                    "beneficiary_id": recipient["_id"],
                    "destination_version": recipient["destination_version"],
                    "amount_minor": payment["amountMinor"],
                    "currency": "INR",
                    "snapshot": snapshot,
                    "snapshot_version": SNAPSHOT_VERSION,
                    "snapshot_digest": snapshot_digest(snapshot),
                    "state": "ready_for_review" if reviewable else "paused",
                    "state_version": 1,
                    "gate": "low_usable" if reviewable else "verification_required",
                    "last_reason_code": "manual_review" if reviewable else "review_required",
                    "review_findings": current["findings"],
                    "created_at": now,
                    "updated_at": now,
                    "assessment_valid_until": valid_until,
                    "purge_at": incident["purge_at"],
                    "request_key_digest": key,
                    "request_fingerprint": fingerprint,
                    "schema_version": 1,
                    "is_demo_seed": False,
                }
            )
            await self.store.transactions.insert_one(row, session=tx)
            await self.store.auth.audit(
                "simulation_created", rid, owner=oid, target=tid, target_type="simulation", tx=tx
            )
            if not reviewable:
                await self.store.auth.audit(
                    "payment_request_restricted",
                    rid,
                    owner=oid,
                    target=tid,
                    target_type="simulation",
                    reason="review_required",
                    tx=tx,
                )
            if history["exactDuplicateCount"] or history["nearDuplicateCount"]:
                await self.store.auth.audit(
                    "duplicate_request_detected",
                    rid,
                    owner=oid,
                    target=tid,
                    target_type="simulation",
                    tx=tx,
                )
            return public_simulation(row, rid)

        try:
            outcome = await self.store.write(owner, rid, action)
        except DuplicateKeyError:
            prior = await self.by_key(owner, key)
            if prior:
                return await self.retry(owner, prior, fingerprint, rid)
            raise ApiError(
                409,
                "assessment_already_used",
                "This assessment already has a simulator request.",
                correlation=rid,
            ) from None
        if outcome is None:
            raise credential_error(rid)
        return outcome

    async def transaction_detail(self, owner, tid, rid):
        row = await self.store.transactions.find_one(
            owner.owned({"_id": tid, "purge_at": {"$gt": financial_now()}})
        )
        if row is None:
            await self.store.auth.audit(
                "financial_access_denied",
                rid,
                owner=owner.user["_id"],
                target_type="simulation",
                outcome="failure",
            )
            raise unavailable(rid)
        return public_simulation(row, rid)

    async def transaction_list(self, owner, *, state, beneficiary, start, end, limit, cursor, rid):
        at = financial_now()
        query = {"purge_at": {"$gt": at}}
        if state == "paused":
            query["$and"] = [
                {
                    "$or": [
                        {"state": "paused"},
                        {"state": "ready_for_review", "assessment_valid_until": {"$lte": at}},
                    ]
                }
            ]
        elif state:
            query["state"] = state
            if state == "ready_for_review":
                query["assessment_valid_until"] = {"$gt": at}
        if beneficiary:
            if await self.beneficiaries.load(owner, ObjectId(beneficiary)) is None:
                raise unavailable(rid)
            query["beneficiary_id"] = ObjectId(beneficiary)
        if start or end:
            if start and end and start >= end:
                raise ApiError(
                    422,
                    "invalid_date_range",
                    "Choose an end date after the start date.",
                    correlation=rid,
                )
            query["created_at"] = (
                {"$gte": datetime.combine(start, time.min, tzinfo=UTC)} if start else {}
            ) | ({"$lt": datetime.combine(end, time.min, tzinfo=UTC)} if end else {})
        scope = f"simulations:{state}:{beneficiary}:{start}:{end}"
        rows, next_cursor = await owner_page(
            self.store.transactions,
            self.auth.tokens,
            owner,
            scope,
            query,
            limit,
            cursor,
            rid,
        )
        return {"items": [public_simulation(row, rid) for row in rows], "nextCursor": next_cursor}

    async def cancel(self, owner, tid, expected, rid):
        async def action(tx):
            now = financial_now()
            base = owner.owned({"_id": tid, "purge_at": {"$gt": now}})
            item = await self.store.transactions.find_one(base, session=tx)
            if item is None:
                raise unavailable(rid)
            checked_snapshot(item, rid)
            if (
                item["state"] not in {"paused", "ready_for_review"}
                or item["state_version"] != expected
            ):
                await self.store.auth.audit(
                    "invalid_state_transition",
                    rid,
                    owner=owner.user["_id"],
                    target=tid,
                    target_type="simulation",
                    outcome="failure",
                    tx=tx,
                )
                return None
            updated = await self.store.transactions.find_one_and_update(
                base | {"state": item["state"], "state_version": expected},
                {
                    "$set": {
                        "state": "cancelled",
                        "updated_at": now,
                        "decided_at": now,
                        "last_reason_code": "owner_cancelled",
                    },
                    "$inc": {"state_version": 1},
                },
                return_document=ReturnDocument.AFTER,
                session=tx,
            )
            await self.store.auth.audit(
                "simulation_cancelled",
                rid,
                owner=owner.user["_id"],
                target=tid,
                target_type="simulation",
                tx=tx,
            )
            return updated

        result = await self.store.write(owner, rid, action)
        if result is None:
            raise ApiError(
                409,
                "state_conflict",
                "The request changed. Reload its current state.",
                correlation=rid,
            )
        return public_simulation(result, rid)
