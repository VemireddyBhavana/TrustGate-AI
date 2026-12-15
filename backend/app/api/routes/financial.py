from datetime import date
from typing import Annotated, Literal

from bson import ObjectId
from fastapi import APIRouter, Depends, Header, Query, Request, Response

from app.api.dependencies import Owner, RecentOwner, WritableOwner, correlation
from app.core.errors import ApiError
from app.schemas.financial import (
    IDD_KEY,
    AssessmentInput,
    Identifier,
    PaymentState,
    RecipientInput,
    RecipientUpdate,
    ReviewInput,
    SimulationInput,
)
from app.services.financial import FinancialService

router = APIRouter(tags=["simulated finance"])
Limit = Annotated[int, Query(ge=1, le=50)]
Cursor = Annotated[str | None, Query(max_length=128)]


async def financial_service(request: Request) -> FinancialService:
    service = request.app.state.financial_service
    if service is None:
        raise ApiError(
            503,
            "finance_unavailable",
            "Simulated finance is unavailable.",
            correlation=correlation(request),
        )
    try:
        await service.store.initialize()
    except RuntimeError:
        raise ApiError(
            503,
            "finance_unavailable",
            "Simulated finance is unavailable.",
            correlation=correlation(request),
        ) from None
    return service


Finance = Annotated[FinancialService, Depends(financial_service)]


@router.post("/beneficiaries", status_code=201)
async def create_beneficiary(
    data: RecipientInput, request: Request, owner: WritableOwner, service: Finance
):
    rid = correlation(request)
    await service.throttle(owner, rid, write=True)
    return await service.beneficiaries.create(owner, data, rid)


@router.get("/beneficiaries")
async def beneficiaries(
    request: Request,
    owner: Owner,
    service: Finance,
    limit: Limit = 20,
    cursor: Cursor = None,
    status: Literal["active", "archived"] | None = None,
    q: Annotated[str | None, Query(max_length=60)] = None,
):
    rid = correlation(request)
    await service.throttle(owner, rid)
    return await service.beneficiaries.list(owner, status, limit, cursor, rid, q)


@router.get("/beneficiaries/{beneficiary_id}")
async def beneficiary(beneficiary_id: Identifier, request: Request, owner: Owner, service: Finance):
    rid = correlation(request)
    await service.throttle(owner, rid)
    return await service.beneficiaries.detail(owner, ObjectId(beneficiary_id), rid)


@router.patch("/beneficiaries/{beneficiary_id}")
async def edit_beneficiary(
    beneficiary_id: Identifier,
    data: RecipientUpdate,
    request: Request,
    owner: WritableOwner,
    service: Finance,
):
    rid = correlation(request)
    await service.throttle(owner, rid, write=True)
    return await service.beneficiaries.change(
        owner, ObjectId(beneficiary_id), data.expectedVersion, rid, data
    )


@router.delete("/beneficiaries/{beneficiary_id}")
async def archive_beneficiary(
    beneficiary_id: Identifier,
    request: Request,
    owner: WritableOwner,
    service: Finance,
    expectedVersion: Annotated[int, Query(ge=1)],
):
    rid = correlation(request)
    await service.throttle(owner, rid, write=True)
    return await service.beneficiaries.change(owner, ObjectId(beneficiary_id), expectedVersion, rid)


@router.post("/financial/assessments", status_code=201)
async def assess(data: AssessmentInput, request: Request, owner: WritableOwner, service: Finance):
    rid = correlation(request)
    await service.throttle(owner, rid, write=True)
    return await service.assess(owner, data, rid)


@router.get("/financial/assessments/{assessment_id}")
async def assessment(assessment_id: Identifier, request: Request, owner: Owner, service: Finance):
    rid = correlation(request)
    await service.throttle(owner, rid)
    return await service.lookup(owner, ObjectId(assessment_id), rid)


@router.post("/simulated-transactions", status_code=201)
async def submit(
    data: SimulationInput,
    request: Request,
    response: Response,
    owner: WritableOwner,
    service: Finance,
    key: Annotated[str, Header(alias="Idempotency-Key", pattern=IDD_KEY)],
):
    result = await service.submit(owner, data, key, correlation(request))
    if result["replayed"]:
        response.status_code = 200
    return result


@router.get("/simulated-transactions")
async def simulations(
    request: Request,
    owner: Owner,
    service: Finance,
    limit: Limit = 20,
    cursor: Cursor = None,
    state: PaymentState | None = None,
    beneficiaryId: Identifier | None = None,
    fromDate: date | None = None,
    toDate: date | None = None,
):
    rid = correlation(request)
    await service.throttle(owner, rid)
    return await service.transaction_list(
        owner,
        state=state,
        beneficiary=beneficiaryId,
        start=fromDate,
        end=toDate,
        limit=limit,
        cursor=cursor,
        rid=rid,
    )


@router.get("/simulated-transactions/{transaction_id}")
async def simulation(transaction_id: Identifier, request: Request, owner: Owner, service: Finance):
    rid = correlation(request)
    await service.throttle(owner, rid)
    return await service.transaction_detail(owner, ObjectId(transaction_id), rid)


@router.post("/simulated-transactions/{transaction_id}/review")
async def cancel(
    transaction_id: Identifier,
    data: ReviewInput,
    request: Request,
    owner: RecentOwner,
    service: Finance,
):
    rid = correlation(request)
    await service.throttle(owner, rid, write=True)
    verification = request.app.state.verification_service
    if verification is None:
        raise ApiError(
            503,
            "verification_unavailable",
            "Simulated payment review is unavailable.",
            correlation=rid,
        )
    await verification.initialize()
    return await verification.review(owner, ObjectId(transaction_id), data, rid)
