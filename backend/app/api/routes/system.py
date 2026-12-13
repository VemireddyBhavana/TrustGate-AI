from fastapi import APIRouter, Request, Response, status

from app.api.dependencies import Owner, Service

router = APIRouter(tags=["system"])


@router.get("/health")
async def health(response: Response) -> dict[str, str]:
    response.headers["Cache-Control"] = "no-store"
    return {"status": "ok", "service": "trustgate-ai-api"}


@router.get("/ready", responses={503: {"description": "Database unavailable"}})
async def readiness(request: Request, response: Response) -> dict[str, str]:
    response.headers["Cache-Control"] = "no-store"
    database = request.app.state.database
    if database is not None and await database.is_ready():
        return {"status": "ready", "database": "available"}
    response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {"status": "unavailable", "database": "unavailable"}


@router.get("/system/integrations")
async def integrations(_owner: Owner, service: Service, request: Request) -> dict:
    gemini = request.app.state.gemini_service
    verification = request.app.state.verification_service
    contact_mode = verification.contact_transport_mode if verification else "disabled"
    return {
        "email": {
            "status": "configured" if service.email.configured else "unavailable",
            "verification": "not_tested",
        },
        "gemini": {
            "status": "configured" if gemini and gemini.configured else "unavailable",
            "verification": "not_tested",
        },
        "trustedContacts": {
            "mode": contact_mode,
            "status": "synthetic_only" if contact_mode == "demo" else (
                "configured" if contact_mode == "email" else "unavailable"
            ),
            "deliveryEvents": "configured" if contact_mode == "email" else "unavailable",
            "verification": "not_tested",
        },
    }
