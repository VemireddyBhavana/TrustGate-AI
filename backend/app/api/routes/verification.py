import re
from typing import Annotated

from bson import ObjectId
from fastapi import APIRouter, Depends, Header, Query, Request, Response

from app.api.dependencies import (
    Owner,
    RecentOwner,
    client_ip,
    correlation,
)
from app.api.routes.financial import Finance
from app.core.errors import ApiError
from app.schemas.financial import Identifier
from app.schemas.verification import (
    ContactInput,
    ContactReplacementInput,
    DemoDestination,
    EnrollmentResponse,
    IncidentResponse,
    VerificationProof,
    VerificationStartInput,
)
from app.services.verification import VerificationService

router = APIRouter(tags=["trusted-contact verification"])


async def verification_service(request: Request, _finance: Finance) -> VerificationService:
    service = request.app.state.verification_service
    if service is None:
        raise ApiError(
            503,
            "verification_unavailable",
            "Trusted-contact verification is unavailable.",
            correlation=correlation(request),
        )
    await service.initialize()
    return service


Verification = Annotated[VerificationService, Depends(verification_service)]


@router.post("/webhooks/resend", status_code=204)
async def resend_webhook(request: Request, service: Verification):
    await service.handle_resend_webhook(
        await request.body(),
        request.headers.get("svix-id"),
        request.headers.get("svix-timestamp"),
        request.headers.get("svix-signature"),
        correlation(request),
    )
    return Response(status_code=204)


@router.get("/contacts")
async def contacts(
    request: Request,
    owner: Owner,
    service: Verification,
    limit: int = Query(default=20, ge=1, le=50),
    cursor: str | None = Query(default=None, max_length=512),
):
    return await service.contacts(owner, correlation(request), limit=limit, cursor=cursor)


@router.post("/contacts", status_code=202)
async def add_contact(
    data: ContactInput, request: Request, owner: RecentOwner, service: Verification
):
    return await service.add_contact(owner, data, correlation(request))


@router.post("/contacts/{contact_id}/replacement", status_code=202)
async def replace_contact(
    contact_id: Identifier,
    data: ContactReplacementInput,
    request: Request,
    owner: RecentOwner,
    service: Verification,
):
    return await service.replace_contact(owner, ObjectId(contact_id), data, correlation(request))


@router.delete("/contacts/{contact_id}", status_code=204)
async def revoke_contact(
    contact_id: Identifier,
    request: Request,
    owner: RecentOwner,
    service: Verification,
    if_match: Annotated[str | None, Header(alias="If-Match")] = None,
):
    if if_match is None:
        raise ApiError(
            428,
            "contact_version_required",
            "Reload the contact and provide its current version.",
            correlation=correlation(request),
        )
    match = re.fullmatch(r'"?([1-9][0-9]{0,8})"?', if_match.strip())
    if match is None:
        raise ApiError(
            422,
            "invalid_contact_version",
            "Use the current contact version.",
            correlation=correlation(request),
        )
    await service.revoke_contact(
        owner, ObjectId(contact_id), int(match.group(1)), correlation(request)
    )
    return Response(status_code=204)


@router.post("/simulated-transactions/{transaction_id}/verifications", status_code=202)
async def start_verification(
    transaction_id: Identifier,
    data: VerificationStartInput,
    request: Request,
    owner: RecentOwner,
    service: Verification,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
):
    return await service.start_incident(
        owner, transaction_id, data, idempotency_key, correlation(request)
    )


@router.get("/verifications")
async def verification_history(
    request: Request,
    owner: Owner,
    service: Verification,
    status: str | None = Query(
        default=None, pattern="^(pending|confirmed|denied|expired|revoked)$"
    ),
    purpose: str | None = Query(default=None, pattern="^(enrollment|incident)$"),
    transactionId: Identifier | None = None,
    limit: int = Query(default=20, ge=1, le=50),
    cursor: str | None = Query(default=None, max_length=512),
):
    return await service.verifications(
        owner,
        correlation(request),
        status=status,
        purpose=purpose,
        transaction_id=transactionId,
        limit=limit,
        cursor=cursor,
    )


@router.get("/verifications/{verification_id}")
async def verification_detail(
    verification_id: Identifier,
    request: Request,
    owner: Owner,
    service: Verification,
):
    return await service.verification_detail(owner, ObjectId(verification_id), correlation(request))


def require_public_origin(request: Request, service: VerificationService):
    rid = correlation(request)
    service.auth.require_origin(request.headers.get("origin"), rid)


@router.get("/public/demo-inbox")
async def demo_inbox(
    destination: DemoDestination,
    request: Request,
    service: Verification,
):
    return await service.demo_inbox(destination, client_ip(request), correlation(request))


@router.post("/public/verification/preview")
async def preview(proof: VerificationProof, request: Request, service: Verification):
    require_public_origin(request, service)
    return await service.preview_proof(proof, client_ip(request), correlation(request))


@router.post("/public/verification/enrollment-response", status_code=204)
async def enrollment_response(
    data: EnrollmentResponse,
    request: Request,
    service: Verification,
):
    require_public_origin(request, service)
    await service.respond_enrollment(
        data,
        data.decision,
        data.consentVersion,
        client_ip(request),
        correlation(request),
    )
    return Response(status_code=204)


@router.post("/public/verification/incident-response", status_code=204)
async def incident_response(
    data: IncidentResponse,
    request: Request,
    service: Verification,
):
    require_public_origin(request, service)
    await service.respond_incident(data, data.decision, client_ip(request), correlation(request))
    return Response(status_code=204)
