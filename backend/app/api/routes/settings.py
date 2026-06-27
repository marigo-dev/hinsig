from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from app.services.app_settings import get_app_settings, update_app_settings

router = APIRouter(prefix="/settings", tags=["settings"])


class SettingsUpdate(BaseModel):
    tenant_name: str
    timezone: str = "Europe/Istanbul"
    currency: str = "TRY"
    own_hotel_id: int | None = None
    total_rooms: int = 119
    base_price: float = 0
    target_occupancy_pct: int = 75
    default_scrape_days: int = 8


@router.get("")
def read_settings(tenant_id: int = 1) -> dict:
    return get_app_settings(tenant_id)


@router.put("")
def save_settings(payload: SettingsUpdate, tenant_id: int = 1) -> dict:
    return update_app_settings(
        tenant_id=tenant_id,
        tenant_name=payload.tenant_name,
        timezone=payload.timezone,
        currency=payload.currency,
        own_hotel_id=payload.own_hotel_id,
        total_rooms=payload.total_rooms,
        base_price=payload.base_price,
        target_occupancy_pct=payload.target_occupancy_pct,
        default_scrape_days=payload.default_scrape_days,
    )
