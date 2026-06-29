from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import auth_context
from app.services.analysis import analysis_summary

router = APIRouter(prefix="/analysis", tags=["analysis"])


@router.get("")
def get_analysis(days: int = 30, ctx: dict = Depends(auth_context)) -> dict:
    return analysis_summary(int(ctx["tenant_id"]), days)
