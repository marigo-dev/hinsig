from __future__ import annotations

from pydantic import BaseModel
from fastapi import APIRouter, Depends

from app.api.deps import require_role
from app.services.saas import create_user, list_users, patch_user

router = APIRouter(prefix="/users", tags=["users"])


class UserCreate(BaseModel):
    email: str
    full_name: str = ""
    role: str = "analyst"
    password: str = "hinsig-user"


class UserPatch(BaseModel):
    role: str | None = None
    active: bool | None = None


@router.get("")
def users(ctx: dict = Depends(require_role("owner", "manager", "admin"))) -> dict:
    return {"ok": True, "items": list_users(int(ctx["tenant_id"]))}


@router.post("")
def create(payload: UserCreate, ctx: dict = Depends(require_role("owner", "admin"))) -> dict:
    return create_user(int(ctx["tenant_id"]), payload.email, payload.full_name, payload.role, payload.password)


@router.patch("/{user_id}")
def patch(user_id: int, payload: UserPatch, ctx: dict = Depends(require_role("owner", "admin"))) -> dict:
    return patch_user(int(ctx["tenant_id"]), user_id, payload.role, payload.active)
