from __future__ import annotations

import datetime as dt
import importlib
import sys
from pathlib import Path
from typing import Any

from app.core.config import PROJECT_ROOT, settings


def _ensure_legacy_path() -> None:
    root = str(PROJECT_ROOT)
    if root not in sys.path:
        sys.path.insert(0, root)


def legacy_module(name: str) -> Any:
    _ensure_legacy_path()
    return importlib.import_module(name)


def db_config() -> dict:
    legacy_db = legacy_module("db")
    file_cfg = legacy_db.load_db_config(settings.legacy_app_path)
    merged = {**file_cfg, **settings.db_config}
    return merged


def own_hotel_id(tenant_id: int | None = None) -> int | None:
    legacy_db = legacy_module("db")
    return legacy_db.get_own_hotel_id(db_config(), tenant_id or settings.default_tenant_id)


def date_range(
    days: int | None = None,
    start_date: dt.date | None = None,
    end_date: dt.date | None = None,
) -> list[dt.date]:
    start = start_date or dt.date.today()
    if end_date and end_date > start:
        day_count = min((end_date - start).days, 30)
    else:
        day_count = max(days or 1, 1)
    day_count = min(day_count, 30)
    return [start + dt.timedelta(days=i) for i in range(day_count)]
