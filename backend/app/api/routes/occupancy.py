from __future__ import annotations

from fastapi import APIRouter, Depends, File, UploadFile

from app.api.deps import auth_context, require_role
from app.services.occupancy import occupancy_summary, upload_history_forecast_pdf

router = APIRouter(prefix="/occupancy", tags=["occupancy"])


@router.get("")
def get_occupancy(days: int = 14, ctx: dict = Depends(auth_context)) -> dict:
    return occupancy_summary(int(ctx["tenant_id"]), days)


@router.post("/upload")
async def upload_occupancy_pdf(
    file: UploadFile = File(...),
    ctx: dict = Depends(require_role("owner", "manager", "admin")),
) -> dict:
    return await upload_history_forecast_pdf(file, int(ctx["tenant_id"]))
