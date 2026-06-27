from __future__ import annotations

from fastapi import APIRouter

from app.core.config import settings
from app.services.legacy_bridge import db_config, legacy_module

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict:
    db = legacy_module("db")
    err = db.test_connection(db_config())
    return {
        "ok": err is None,
        "app": settings.app_name,
        "environment": settings.app_env,
        "database": "ok" if err is None else err,
    }
