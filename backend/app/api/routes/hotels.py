from __future__ import annotations

from pydantic import BaseModel
from fastapi import APIRouter, Depends

from app.api.deps import auth_context, require_role
from app.services.catalog import create_hotel, hotel_catalog, update_competitors, update_hotel_mapping

router = APIRouter(prefix="/hotels", tags=["hotels"])


class HotelCreate(BaseModel):
    name: str
    city: str = "Ankara"
    country: str = "TR"
    star_rating: int | None = None
    quality_score: float | None = None
    trivago_id: str = ""
    trivago_slug: str = ""


class HotelPatch(BaseModel):
    name: str
    star_rating: int | None = None
    quality_score: float | None = None
    trivago_id: str = ""
    trivago_slug: str = ""


class CompetitorSelection(BaseModel):
    hotel_ids: list[int]


@router.get("")
def hotels(ctx: dict = Depends(auth_context)) -> dict:
    return hotel_catalog(int(ctx["tenant_id"]))


@router.post("")
def create(payload: HotelCreate, ctx: dict = Depends(require_role("owner", "manager", "admin"))) -> dict:
    return create_hotel(
        name=payload.name,
        star_rating=payload.star_rating,
        quality_score=payload.quality_score,
        trivago_id=payload.trivago_id,
        trivago_slug=payload.trivago_slug,
        tenant_id=int(ctx["tenant_id"]),
    )


@router.patch("/{hotel_id}")
def patch(hotel_id: int, payload: HotelPatch, ctx: dict = Depends(require_role("owner", "manager", "admin"))) -> dict:
    return update_hotel_mapping(
        hotel_id=hotel_id,
        name=payload.name,
        star_rating=payload.star_rating,
        quality_score=payload.quality_score,
        trivago_id=payload.trivago_id,
        trivago_slug=payload.trivago_slug,
        tenant_id=int(ctx["tenant_id"]),
    )


@router.put("/competitors")
def competitors(payload: CompetitorSelection, ctx: dict = Depends(require_role("owner", "manager", "admin"))) -> dict:
    return update_competitors(payload.hotel_ids, int(ctx["tenant_id"]))
