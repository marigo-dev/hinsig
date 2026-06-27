from __future__ import annotations

from pydantic import BaseModel
from fastapi import APIRouter, Depends, Header

from app.api.deps import auth_context
from app.services.saas import login, logout

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginPayload(BaseModel):
    email: str
    password: str
    tenant_id: int = 1


@router.post("/login")
def login_route(payload: LoginPayload) -> dict:
    return login(payload.email, payload.password, payload.tenant_id)


@router.post("/logout")
def logout_route(authorization: str | None = Header(default=None)) -> dict:
    token = None
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
    return logout(token)


@router.get("/me")
def me_route(ctx: dict = Depends(auth_context)) -> dict:
    return {"ok": True, "user": ctx}
