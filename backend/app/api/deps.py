from __future__ import annotations

from fastapi import Depends, Header, HTTPException

from app.services.saas import current_user


def auth_context(authorization: str | None = Header(default=None)) -> dict:
    token = None
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
    user = current_user(token)
    if not user:
        raise HTTPException(status_code=401, detail="Authentication required")
    return user


def require_role(*roles: str):
    def _dependency(ctx: dict = Depends(auth_context)) -> dict:
        if ctx.get("role") not in roles and ctx.get("role") != "admin":
            raise HTTPException(status_code=403, detail="Insufficient role")
        return ctx

    return _dependency
