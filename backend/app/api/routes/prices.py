from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, BackgroundTasks, Depends

from app.api.deps import auth_context, require_role
from app.api.routes.dashboard import _run_future_scrape_job
from app.services.dashboard import latest_prices
from app.services.jobs import create_job
from app.services.legacy_bridge import db_config, legacy_module

router = APIRouter(prefix="/prices", tags=["prices"])


@router.get("")
def prices(
    start_date: dt.date | None = None,
    end_date: dt.date | None = None,
    days: int = 8,
    ctx: dict = Depends(auth_context),
) -> dict:
    return latest_prices(int(ctx["tenant_id"]), days, start_date, end_date)


@router.post("/scrape")
def scrape_prices(
    background_tasks: BackgroundTasks,
    start_date: dt.date | None = None,
    end_date: dt.date | None = None,
    days: int = 8,
    ctx: dict = Depends(require_role("owner", "manager", "admin")),
) -> dict:
    if start_date and end_date and end_date > start_date:
        days = min((end_date - start_date).days, 30)
    job = create_job(int(ctx["tenant_id"]), None, "future_price_scrape")
    background_tasks.add_task(_run_future_scrape_job, job["id"], int(ctx["tenant_id"]), days, start_date, end_date)
    return {"ok": True, "queued": True, "job_id": job["id"], "job": job}


@router.get("/history")
def price_history(
    hotel_id: int | None = None,
    hotel_name: str | None = None,
    date_of_stay: dt.date | None = None,
    ctx: dict = Depends(auth_context),
) -> dict:
    if not date_of_stay:
        date_of_stay = dt.date.today()
    cfg = db_config()
    db = legacy_module("db")
    if not hotel_name and hotel_id:
        conn = db.get_conn(cfg)
        cur = conn.cursor()
        cur.execute("SELECT name FROM hotels WHERE tenant_id=%s AND id=%s", (int(ctx["tenant_id"]), hotel_id))
        row = cur.fetchone()
        cur.close()
        conn.close()
        hotel_name = row[0] if row else None
    if not hotel_name:
        return {"ok": False, "error": "hotel_id or hotel_name is required", "items": []}
    return {"ok": True, "items": db.get_future_price_history(cfg, int(ctx["tenant_id"]), hotel_name, date_of_stay)}
