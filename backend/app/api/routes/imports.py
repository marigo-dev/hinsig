from __future__ import annotations

from fastapi import APIRouter, Depends, File, UploadFile

from app.api.deps import auth_context, require_role
from app.services.imports import confirm_import, create_pms_import, get_import, list_imports

router = APIRouter(prefix="/imports", tags=["imports"])


@router.post("/pms")
async def upload_pms_import(
    file: UploadFile = File(...),
    ctx: dict = Depends(require_role("owner", "manager", "admin")),
) -> dict:
    return await create_pms_import(file, int(ctx["tenant_id"]), int(ctx["id"]))


@router.get("")
def imports(limit: int = 50, ctx: dict = Depends(auth_context)) -> dict:
    return list_imports(int(ctx["tenant_id"]), limit)


@router.get("/{import_id}")
def import_detail(import_id: int, ctx: dict = Depends(auth_context)) -> dict:
    return get_import(import_id, int(ctx["tenant_id"]))


@router.post("/{import_id}/confirm")
def confirm(import_id: int, ctx: dict = Depends(require_role("owner", "manager", "admin"))) -> dict:
    return confirm_import(import_id, int(ctx["tenant_id"]), int(ctx["id"]))
