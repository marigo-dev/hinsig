from __future__ import annotations

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

from app.services.catalog import (
    create_hotel,
    default_hotels,
    ensure_ankara_catalog,
    hotel_catalog,
    init_database,
    seed_default_hotels,
    set_hotel_active,
    update_competitors,
    update_hotel_mapping,
)
from app.core.config import settings

router = APIRouter(prefix="/setup", tags=["setup"])


class CompetitorSelection(BaseModel):
    hotel_ids: list[int]


class HotelMappingUpdate(BaseModel):
    name: str
    star_rating: int | None = None
    trivago_id: str = ""
    trivago_slug: str = ""
    active: bool = True


class HotelCreate(BaseModel):
    name: str
    star_rating: int | None = None
    trivago_id: str = ""
    trivago_slug: str = ""


class HotelActiveUpdate(BaseModel):
    active: bool


def require_admin(x_admin_key: str | None) -> None:
    if x_admin_key != settings.admin_key:
        raise HTTPException(status_code=403, detail="Admin key required")


@router.get("/hotels/default")
def get_default_hotels() -> dict:
    return {"items": default_hotels()}


@router.get("/hotels/catalog")
def get_hotel_catalog(tenant_id: int = 1, include_inactive: bool = False) -> dict:
    return hotel_catalog(tenant_id, include_inactive=include_inactive)


@router.post("/hotels/catalog")
def seed_hotel_catalog(tenant_id: int = 1) -> dict:
    return ensure_ankara_catalog(tenant_id)


@router.put("/hotels/competitors")
def save_competitors(payload: CompetitorSelection, tenant_id: int = 1) -> dict:
    return update_competitors(payload.hotel_ids, tenant_id)


@router.put("/hotels/{hotel_id}/mapping")
def save_hotel_mapping(
    hotel_id: int,
    payload: HotelMappingUpdate,
    tenant_id: int = 1,
    x_admin_key: str | None = Header(default=None, alias="x-admin-key"),
) -> dict:
    require_admin(x_admin_key)
    return update_hotel_mapping(
        hotel_id,
        name=payload.name,
        star_rating=payload.star_rating,
        trivago_id=payload.trivago_id,
        trivago_slug=payload.trivago_slug,
        active=payload.active,
        tenant_id=tenant_id,
    )


@router.post("/hotels")
def add_hotel(
    payload: HotelCreate,
    tenant_id: int = 1,
    x_admin_key: str | None = Header(default=None, alias="x-admin-key"),
) -> dict:
    require_admin(x_admin_key)
    return create_hotel(
        name=payload.name,
        star_rating=payload.star_rating,
        trivago_id=payload.trivago_id,
        trivago_slug=payload.trivago_slug,
        tenant_id=tenant_id,
    )


@router.patch("/hotels/{hotel_id}/active")
def update_hotel_active(
    hotel_id: int,
    payload: HotelActiveUpdate,
    tenant_id: int = 1,
    x_admin_key: str | None = Header(default=None, alias="x-admin-key"),
) -> dict:
    require_admin(x_admin_key)
    return set_hotel_active(hotel_id, payload.active, tenant_id)


@router.post("/database")
def initialize_database() -> dict:
    return init_database()


@router.post("/seed")
def seed_hotels(tenant_id: int = 1) -> dict:
    return seed_default_hotels(tenant_id)
