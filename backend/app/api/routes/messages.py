from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request

from app.api.dependencies import Owner, WritableOwner, correlation
from app.core.errors import ApiError
from app.db.messages import SourceKind
from app.schemas.messages import MessageInput
from app.services.messages import MessageService

router = APIRouter(tags=["message analysis"])


async def message_service(request: Request) -> MessageService:
    service = request.app.state.message_service
    if service is None:
        raise ApiError(
            503,
            "analysis_unavailable",
            "Message analysis is unavailable.",
            correlation=correlation(request),
        )
    try:
        await service.store.initialize()
    except RuntimeError:
        raise ApiError(
            503,
            "analysis_unavailable",
            "Message analysis is unavailable.",
            correlation=correlation(request),
        ) from None
    return service


Messages = Annotated[MessageService, Depends(message_service)]


@router.post("/analysis/messages", status_code=201)
async def submit(data: MessageInput, request: Request, owner: WritableOwner, messages: Messages):
    return await messages.submit(data, owner, correlation(request))


@router.get("/analysis/messages/availability")
async def availability(_owner: Owner, messages: Messages):
    return messages.scanner.availability()


@router.get("/incidents")
async def history(
    request: Request,
    owner: Owner,
    messages: Messages,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    cursor: Annotated[str | None, Query(max_length=128)] = None,
    kind: SourceKind | None = None,
    status: Literal["completed"] | None = None,
    q: Annotated[str | None, Query(max_length=80)] = None,
    fromDate: date | None = None,
    toDate: date | None = None,
):
    return await messages.list(
        owner, correlation(request), limit, cursor, kind, status, q, fromDate, toDate
    )


@router.get("/incidents/{incident_id}")
async def detail(incident_id: str, request: Request, owner: Owner, messages: Messages):
    return await messages.detail(owner, correlation(request), incident_id)


@router.get("/incidents/{incident_id}/analysis")
async def analysis(incident_id: str, request: Request, owner: Owner, messages: Messages):
    return (await messages.detail(owner, correlation(request), incident_id))["latestAnalysis"]
