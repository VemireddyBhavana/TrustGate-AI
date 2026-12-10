from typing import Annotated

from bson import ObjectId
from fastapi import APIRouter, Depends, Header, Query, Request, Response

from app.api.dependencies import Explanation, Owner, WritableOwner, client_ip, correlation
from app.api.routes.financial import Cursor, Finance, Limit
from app.core.errors import ApiError
from app.schemas.financial import IDD_KEY, Identifier
from app.schemas.risk import Concern, RiskExplanationInput, RiskInput
from app.services.risk import RiskService

router = APIRouter(prefix="/risk", tags=["combined risk analysis"])


async def risk_service(request: Request, _finance: Finance) -> RiskService:
    return request.app.state.risk_service


Risk = Annotated[RiskService, Depends(risk_service)]


@router.post("/assessments", status_code=201)
async def create_assessment(
    data: RiskInput,
    owner: WritableOwner,
    request: Request,
    response: Response,
    service: Risk,
    key: Annotated[str, Header(alias="Idempotency-Key", pattern=IDD_KEY)],
):
    rid = correlation(request)
    await service.throttle(owner, rid, write=True)
    try:
        await service.store.initialize()
    except RuntimeError:
        raise ApiError(
            503,
            "risk_unavailable",
            "Risk assessment storage is unavailable.",
            correlation=rid,
        ) from None
    result = await service.create(owner, data, key, rid)
    if result["replayed"]:
        response.status_code = 200
    return result


@router.get("/assessments")
async def assessment_history(
    request: Request,
    owner: Owner,
    service: Risk,
    limit: Limit = 20,
    cursor: Cursor = None,
    concern: Annotated[Concern | None, Query()] = None,
):
    rid = correlation(request)
    await service.throttle(owner, rid)
    return await service.history(owner, concern, limit, cursor, rid)


@router.get("/availability")
async def availability(request: Request, owner: Owner, service: Risk):
    await service.throttle(owner, correlation(request))
    analyzer = request.app.state.audio_analyzer
    audio = analyzer.availability() if analyzer else {}
    return {
        "messageClassifier": request.app.state.message_service.scanner.availability()["status"],
        "audio": audio.get("status", "unavailable"),
        "transcription": audio.get("transcription", {}).get("status", "unavailable"),
        "syntheticVoice": "unavailable",
        "video": "unavailable",
        "syntheticVideo": "unavailable",
        "gemini": "configured" if request.app.state.gemini_service.configured else "unavailable",
    }


@router.get("/sources/financial")
async def financial_sources(
    request: Request,
    owner: Owner,
    service: Risk,
    limit: Limit = 20,
    cursor: Cursor = None,
):
    rid = correlation(request)
    await service.throttle(owner, rid)
    return await service.financial_sources(owner, limit, cursor, rid)


@router.get("/assessments/{assessment_id}")
async def assessment(assessment_id: Identifier, request: Request, owner: Owner, service: Risk):
    rid = correlation(request)
    await service.throttle(owner, rid)
    return await service.get(owner, ObjectId(assessment_id), rid)


@router.get("/assessments/{assessment_id}/report")
async def assessment_report(
    assessment_id: Identifier,
    request: Request,
    owner: Owner,
    service: Risk,
):
    rid = correlation(request)
    await service.throttle(owner, rid)
    result = await service.get(owner, ObjectId(assessment_id), rid)
    return {"schemaVersion": 1, "product": "TrustGate AI", "assessment": result}


@router.post("/assessments/{assessment_id}/explanation")
async def explain_assessment(
    assessment_id: Identifier,
    data: RiskExplanationInput,
    request: Request,
    owner: WritableOwner,
    service: Risk,
    explanation: Explanation,
):
    rid = correlation(request)
    await service.throttle(owner, rid, write=True)
    result = await service.get(owner, ObjectId(assessment_id), rid)
    advice = await explanation.explain(
        owner,
        None,
        None,
        data.consent,
        client_ip(request),
        rid,
        language=data.language if data.consent else "en",
        saved_risk=result,
    )
    return advice | {"riskAssessmentId": result["id"]}
