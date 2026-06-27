from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import require_role
from app.services.saas import audit_logs, system_health

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/system-health")
def health(ctx: dict = Depends(require_role("admin"))) -> dict:
    return system_health()


@router.get("/logs")
def logs(limit: int = 100, ctx: dict = Depends(require_role("admin"))) -> dict:
    return {"ok": True, "items": audit_logs(int(ctx["tenant_id"]), limit)}


@router.get("/tenants")
def tenants(ctx: dict = Depends(require_role("admin"))) -> dict:
    current = system_health()
    return {"ok": True, "current_tenant_id": ctx["tenant_id"], "system": current}
