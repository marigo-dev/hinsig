from __future__ import annotations

from fastapi import APIRouter, File, UploadFile

from app.services.occupancy import occupancy_summary, upload_history_forecast_pdf

router = APIRouter(prefix="/occupancy", tags=["occupancy"])


@router.get("")
def get_occupancy(tenant_id: int = 1, days: int = 14) -> dict:
    return occupancy_summary(tenant_id, days)


@router.post("/upload")
async def upload_occupancy_pdf(
    tenant_id: int = 1,
    file: UploadFile = File(...),
) -> dict:
    return await upload_history_forecast_pdf(file, tenant_id)
