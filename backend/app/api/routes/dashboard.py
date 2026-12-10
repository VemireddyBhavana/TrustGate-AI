from fastapi import APIRouter, Request

from app.api.dependencies import Owner, correlation
from app.api.routes.financial import Finance
from app.db.dashboard import dashboard_snapshot

router = APIRouter(tags=["dashboard"])


@router.get("/dashboard")
async def dashboard(request: Request, owner: Owner, finance: Finance):
    await finance.throttle(owner, correlation(request))
    return await dashboard_snapshot(finance.store, owner)
