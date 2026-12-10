from fastapi import APIRouter, Request

from app.api.dependencies import Explanation, WritableOwner, client_ip, correlation
from app.schemas.explanations import ExplanationInput

router = APIRouter(tags=["explanations"])


@router.post("/ai/explanations")
async def explain(
    data: ExplanationInput,
    request: Request,
    owner: WritableOwner,
    service: Explanation,
):
    return await service.explain(
        owner,
        data.incidentId,
        data.question,
        data.consent,
        client_ip(request),
        correlation(request),
        language=data.language,
    )
