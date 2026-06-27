from __future__ import annotations

from fastapi import APIRouter

from app.services.analysis import analysis_summary

router = APIRouter(prefix="/analysis", tags=["analysis"])


@router.get("")
def get_analysis(tenant_id: int = 1, days: int = 30) -> dict:
    return analysis_summary(tenant_id, days)
