from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import auth_context
from app.services.saas import tenant_current

router = APIRouter(prefix="/tenants", tags=["tenants"])


@router.get("/current")
def current_tenant(ctx: dict = Depends(auth_context)) -> dict:
    return tenant_current(int(ctx["tenant_id"]))
