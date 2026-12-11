from dataclasses import dataclass, field
from datetime import datetime, timedelta
from hmac import compare_digest

from bson import ObjectId
from pydantic import ValidationError
from pymongo.errors import DuplicateKeyError

from app.analysis.financial import ASSESSMENT_MINUTES, canonical_digest
from app.analysis.risk import (
    NORMALIZATION_VERSION,
    POLICY_VERSION,
    Adapter,
    audio_evidence,
    beneficiary_evidence,
    decide,
    financial_evidence,
    video_evidence,
    wording_evidence,
)
from app.core.errors import ApiError
from app.db.financial import financial_now
from app.db.messages import RETENTION_DAYS
from app.db.risk import payment_binding
from app.schemas.audio import AudioAnalysisResult
from app.schemas.messages import TextResult
from app.schemas.risk import Observation, Provenance, RiskPayment, VideoEvidenceInput
from app.services.beneficiaries import owner_page

SIMULATION_NOTICE = "Assessment uses saved evidence. All payments are simulated."


def unavailable(rid):
    return ApiError(
        404, "risk_record_unavailable", "This saved record is unavailable.", correlation=rid
    )


def invalid_evidence(rid):
    return ApiError(
        422,
        "invalid_evidence",
        "The saved result is incompatible. Run a new analysis.",
        correlation=rid,
    )


def source_reference(incident, analysis, rid):
    if analysis.get("result_version") != 1 or incident.get("status") != "completed":
        raise invalid_evidence(rid)
    return Provenance(
        incidentId=str(incident["_id"]),
        analysisId=str(analysis["_id"]),
        version=analysis["result_version"],
        producerVersion=analysis["ruleset_version"],
        observedAt=analysis["created_at"],
    )


def bound_payment(incident, analysis):
    recorded = analysis["result"]["payment"]
    return RiskPayment(
        assessmentId=str(analysis["_id"]),
        assessmentVersion=analysis["result_version"],
        beneficiaryId=recorded["beneficiaryId"],
        beneficiaryVersion=recorded["beneficiaryVersion"],
        destinationVersion=recorded["destinationVersion"],
        amountMinor=recorded["amountMinor"],
        currency=recorded["currency"],
        method=recorded["method"],
        purpose=recorded["purpose"],
        validUntil=incident["created_at"] + timedelta(minutes=ASSESSMENT_MINUTES),
    )


def summary(row):
    return {
        "id": str(row["_id"]),
        "subjectId": str(row["subject_id"]),
        "subjectKind": row["subject_kind"],
        "createdAt": row["created_at"],
        "expiresAt": row["expires_at"],
        "policyVersion": row["policy_version"],
        "concern": row["concern"],
        "disposition": row["disposition"],
        "modalities": row["modalities"],
        "independentVerification": row["result"]["decision"]["independentVerification"],
    }


def public_result(row, *, replayed=False):
    return {
        **summary(row),
        **row["result"],
        "normalizationVersion": row["normalization_version"],
        "supersedes": str(row["supersedes"]) if "supersedes" in row else None,
        "simulationDisclosure": SIMULATION_NOTICE,
        "replayed": replayed,
    }


@dataclass
class Evidence:
    subject_id: ObjectId | None = None
    payment: RiskPayment | None = None
    financial_status: str | None = None
    binding_current: bool = False
    observations: list[Observation] = field(default_factory=list)
    sources: list[dict] = field(default_factory=list)
    expiration_dates: list[datetime] = field(default_factory=list)

    def add_source(self, kind, incident, analysis, rid):
        reference = source_reference(incident, analysis, rid)
        self.sources.append({"kind": kind, **reference.model_dump(mode="json")})
        self.expiration_dates.extend((incident["purge_at"], analysis["purge_at"]))
        return Adapter(kind, reference)


class RiskService:
    def __init__(self, financial):
        self.financial = financial
        self.auth = financial.auth
        self.store = financial.risk

    async def throttle(self, owner, rid, *, write=False):
        await self.auth.throttle(
            "risk_write" if write else "risk_read",
            "owner",
            str(owner.user["_id"]),
            self.auth.settings.finance_write_limit
            if write
            else self.auth.settings.finance_read_limit,
            rid,
            owner=owner.user["_id"],
        )

    async def pause_recorded_simulation(self, owner, payment, disposition, now, rid, tx):
        if disposition not in {"paused", "restricted"}:
            return
        simulation = await self.financial.store.transactions.find_one_and_update(
            owner.owned(
                {
                    "assessment_id": ObjectId(payment.assessmentId),
                    "assessment_version": payment.assessmentVersion,
                    "beneficiary_id": ObjectId(payment.beneficiaryId),
                    "destination_version": payment.destinationVersion,
                    "amount_minor": payment.amountMinor,
                    "currency": payment.currency,
                    "state": "ready_for_review",
                    "purge_at": {"$gt": now},
                }
            ),
            {
                "$set": {
                    "state": "paused",
                    "gate": "verification_required",
                    "last_reason_code": "combined_review_required",
                    "updated_at": now,
                },
                "$inc": {"state_version": 1},
            },
            session=tx,
        )
        if simulation:
            await self.auth.store.audit(
                "risk_simulation_paused",
                rid,
                owner=owner.user["_id"],
                target=simulation["_id"],
                target_type="simulation",
                reason="combined_review_required",
                tx=tx,
            )

    async def load_evidence(self, owner, data, now, rid, tx):
        evidence = Evidence()
        selected = {ObjectId(iid) for iid in data.supportingIncidentIds}
        linked = None
        linked_result = None
        if data.financialAssessmentId:
            pair = await self.financial.store.find_assessment(
                owner,
                ObjectId(data.financialAssessmentId),
                tx,
            )
            if pair is None:
                raise unavailable(rid)
            incident, analysis = pair
            evidence.subject_id = incident["_id"]
            adapter = evidence.add_source("financial", incident, analysis, rid)
            result = analysis["result"]
            payment = evidence.payment = bound_payment(incident, analysis)
            if payment.validUntil <= now:
                raise ApiError(
                    409,
                    "assessment_stale",
                    "Create a fresh financial assessment.",
                    correlation=rid,
                )
            evidence.expiration_dates.append(payment.validUntil)
            evidence.financial_status = result["provisionalStatus"]
            if evidence.financial_status not in {"paused", "ready_for_review", "restricted"}:
                raise invalid_evidence(rid)
            evidence.observations.extend(financial_evidence(adapter, result))
            recipient = await self.financial.beneficiaries.load(
                owner,
                ObjectId(payment.beneficiaryId),
                tx,
            )
            evidence.binding_current = bool(
                recipient
                and recipient["status"] == "active"
                and recipient["version"] == payment.beneficiaryVersion
                and recipient["destination_version"] == payment.destinationVersion
                and recipient["method"] == payment.method
                and recipient["reference"] == result["payment"]["recipientReference"]
            )
            evidence.observations.append(
                beneficiary_evidence(
                    Adapter("beneficiary", adapter.source), evidence.binding_current
                )
            )
            linked = incident.get("source_incident_id")
            if linked:
                linked_result = (result["sourceAnalysisId"], result["sourceAnalysisVersion"])
                selected.add(linked)
        else:
            evidence.subject_id = ObjectId(data.incidentId)
            selected.add(evidence.subject_id)

        for iid in sorted(selected):
            pair = await self.financial.store.messages.get_owned(owner, iid, tx)
            if pair is None:
                if iid == linked:
                    raise ApiError(
                        409,
                        "assessment_stale",
                        "Linked evidence changed. Assess again.",
                        correlation=rid,
                    )
                raise unavailable(rid)
            incident, analysis = pair
            if (
                iid == linked
                and (str(analysis["_id"]), analysis["result_version"]) != linked_result
            ):
                raise ApiError(
                    409,
                    "assessment_stale",
                    "Linked evidence changed. Assess again.",
                    correlation=rid,
                )
            adapter = evidence.add_source(incident["kind"], incident, analysis, rid)
            if adapter.modality == "audio":
                result = AudioAnalysisResult.model_validate(analysis["result"]).model_dump()
                evidence.observations.extend(audio_evidence(adapter, result))
                text = result["textAnalysis"]
            elif adapter.modality == "video":
                saved = analysis["result"]
                audio_block = saved.get("audio") or {}
                audio_result = audio_block.get("analysis") or {}
                parsed_audio = None
                try:
                    if audio_result.get("metadata") and audio_result.get("transcription"):
                        parsed_audio = AudioAnalysisResult.model_validate(audio_result)
                except ValidationError:
                    raise invalid_evidence(rid) from None
                visual = saved.get("visualAnalysis") or {}
                faces = saved.get("faceDetection") or {}
                quality = saved.get("videoQuality") or {}
                track_status = (
                    "available"
                    if audio_block.get("extractionStatus") == "extracted"
                    else "missing"
                    if audio_block.get("extractionStatus") == "no_audio_track"
                    else "unavailable"
                )
                vision_status = (
                    "available"
                    if (saved.get("frameSampling") or {}).get("extractedCount", 0)
                    else "unavailable"
                )
                video_input = VideoEvidenceInput(
                    audio=parsed_audio if track_status == "available" else None,
                    trackStatus=track_status,
                    visionStatus=vision_status,
                    facesObserved=faces.get("detectedFaceCount")
                    if vision_status == "available"
                    else None,
                    lowQuality=bool(quality.get("findings")) if quality else None,
                    syntheticStatus=visual.get("finding", "not_evaluated"),
                    syntheticModelRevision=(visual.get("model") or {}).get("revision"),
                )
                evidence.observations.extend(video_evidence(adapter, video_input))
                text = None  # Video transcript observations are included once by video_evidence.
            else:
                text = TextResult.model_validate(analysis["result"]).model_dump()
                evidence.observations.extend(wording_evidence(adapter, text))
            if evidence.payment and text and iid != linked:
                amount = text["candidateAmountMinor"]
                if amount is not None:
                    evidence.observations.append(
                        adapter.item(
                            "amount_mismatch",
                            "amount",
                            "detected"
                            if amount != evidence.payment.amountMinor
                            else "not_detected",
                            "The saved wording amount was compared with the simulated amount.",
                        )
                    )
        for kind in ("message", "audio", "financial", "video"):
            if not any(source["kind"] == kind for source in evidence.sources):
                if kind == "video":
                    evidence.observations.extend(video_evidence(Adapter("video"), None))
                else:
                    evidence.observations.append(
                        Adapter(kind).item(
                            f"{kind}_evidence",
                            "coverage",
                            "missing",
                            f"No {kind} source was selected.",
                        )
                    )
        return evidence

    async def create(self, owner, data, request_key, rid):
        key = self.auth.tokens.digest("risk_create", f"{owner.user['_id']}:{request_key}")
        fingerprint = canonical_digest(
            [
                data.incidentId,
                data.financialAssessmentId,
                sorted(data.supportingIncidentIds),
            ]
        )
        query = owner.owned({"idempotency_key_digest": key})
        oid = owner.user["_id"]

        def replay(row):
            if not compare_digest(row["request_fingerprint"], fingerprint):
                raise ApiError(
                    409,
                    "idempotency_conflict",
                    "This key belongs to another assessment.",
                    correlation=rid,
                )
            if row["purge_at"] <= financial_now():
                raise unavailable(rid)
            return public_result(row, replayed=True)

        async def action(tx):
            if prior := await self.store.rows.find_one(query, session=tx):
                return replay(prior)
            now = financial_now()
            try:
                evidence = await self.load_evidence(owner, data, now, rid, tx)
            except (ValidationError, KeyError, TypeError, ValueError):
                raise invalid_evidence(rid) from None
            unique = {item.id: item for item in evidence.observations}
            observations = sorted(
                unique.values(), key=lambda item: (item.modality, item.code, item.id)
            )
            existing = None
            if evidence.payment:
                existing = await self.store.for_payment(
                    owner,
                    ObjectId(evidence.payment.assessmentId),
                    now,
                    tx,
                )
            decision = decide(
                observations,
                financial_status=evidence.financial_status,
                binding_current=evidence.binding_current,
                existing_disposition=existing["disposition"] if existing else None,
            )
            modalities = sorted({item["kind"] for item in evidence.sources})
            if evidence.payment:
                modalities.append("beneficiary")
            subject_kind = "financial" if evidence.payment else "incident"
            prior = await self.store.rows.find_one(
                owner.owned(
                    {
                        "subject_id": evidence.subject_id,
                        "subject_kind": subject_kind,
                        "purge_at": {"$gt": now},
                    }
                ),
                sort=[("created_at", -1), ("_id", -1)],
                session=tx,
            )
            expiry = min(now + timedelta(days=RETENTION_DAYS), *evidence.expiration_dates)
            # Keep the financial restriction through its original assessment's usable window.
            purge_at = expiry
            if evidence.payment:
                purge_at = min(
                    now + timedelta(days=RETENTION_DAYS),
                    evidence.expiration_dates[0],
                    evidence.expiration_dates[1],
                )
            record = query | {
                "_id": ObjectId(),
                "subject_kind": subject_kind,
                "schema_version": 1,
                "subject_id": evidence.subject_id,
                "request_fingerprint": fingerprint,
                "policy_version": POLICY_VERSION,
                "normalization_version": NORMALIZATION_VERSION,
                "created_at": now,
                "expires_at": expiry,
                "purge_at": purge_at,
                "audit_correlation": rid,
                "concern": decision.concern,
                "disposition": decision.disposition,
                "modalities": modalities,
                "result": {
                    "decision": decision.model_dump(),
                    "observations": [item.model_dump(mode="json") for item in observations],
                    "sources": evidence.sources,
                    "financialContext": (
                        evidence.payment.model_dump(mode="json") if evidence.payment else None
                    ),
                },
            }
            if prior:
                record["supersedes"] = prior["_id"]
            if evidence.payment:
                record["financial_assessment_id"] = ObjectId(evidence.payment.assessmentId)
                record["binding_digest"] = payment_binding(oid, evidence.payment)
                await self.pause_recorded_simulation(
                    owner,
                    evidence.payment,
                    decision.disposition,
                    now,
                    rid,
                    tx,
                )
            await self.store.rows.insert_one(record, session=tx)
            events = ["risk_assessment_created", "risk_evidence_linked"]
            if prior:
                events.append("risk_assessment_superseded")
            if decision.disposition == "restricted":
                events.append("risk_simulation_restricted")
            for event in events:
                await self.auth.store.audit(
                    event,
                    rid,
                    owner=oid,
                    target=evidence.subject_id,
                    target_type="incident",
                    tx=tx,
                )
            return public_result(record)

        try:
            return await self.financial.store.write(owner, rid, action)
        except DuplicateKeyError:
            existing = await self.store.rows.find_one(query)
            if existing:
                return replay(existing)
            raise
        except ApiError as error:
            if error.status in {404, 409, 422}:
                await self.auth.store.audit(
                    "risk_assessment_rejected",
                    rid,
                    owner=oid,
                    outcome="failure",
                    reason=error.code,
                )
            raise

    async def get(self, owner, assessment_id, rid):
        result = await self.store.rows.find_one(
            owner.owned({"_id": assessment_id, "purge_at": {"$gt": financial_now()}})
        )
        if result is None:
            raise unavailable(rid)
        return public_result(result)

    async def history(self, owner, concern, limit, cursor, rid):
        query = {"purge_at": {"$gt": financial_now()}}
        if concern:
            query["concern"] = concern
        rows, next_cursor = await owner_page(
            self.store.rows,
            self.auth.tokens,
            owner,
            f"risk_history:{concern}",
            query,
            limit,
            cursor,
            rid,
        )
        return {"items": [summary(row) for row in rows], "nextCursor": next_cursor}

    async def financial_sources(self, owner, limit, cursor, rid):
        now = financial_now()
        rows, next_cursor = await owner_page(
            self.financial.store.incidents,
            self.auth.tokens,
            owner,
            "risk_financial_sources",
            {
                "kind": "financial",
                "purge_at": {"$gt": now},
                "created_at": {"$gt": now - timedelta(minutes=ASSESSMENT_MINUTES)},
            },
            limit,
            cursor,
            rid,
        )
        items = []
        for row in rows:
            pair = await self.financial.store.find_assessment(owner, row["analysis_id"])
            if pair:
                payment = bound_payment(*pair)
                items.append(
                    payment.model_dump(mode="json")
                    | {
                        "createdAt": row["created_at"],
                        "beneficiaryName": pair[1]["result"]["payment"]["beneficiaryName"],
                    }
                )
        return {"items": items, "nextCursor": next_cursor}
