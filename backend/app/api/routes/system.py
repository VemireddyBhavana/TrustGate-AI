from fastapi import APIRouter, Request, Response, status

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
