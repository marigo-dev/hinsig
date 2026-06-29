from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, BackgroundTasks, Depends

from app.api.deps import auth_context, require_role
from app.services.saas import system_health
from app.services.dashboard import dashboard_summary, latest_prices, recommendation_for_date
from app.services.jobs import create_job, finish_job, get_job, latest_job, update_job
from app.services.scraper import run_future_scrape, run_scrape_once

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


def _run_scrape_job(job_id: str, tenant_id: int, date_of_stay: dt.date | None) -> None:
    update_job(
        job_id,
        status="running",
        message="Fiyat cekme basladi.",
        started_at=dt.datetime.now(dt.UTC),
    )

    def progress(event: dict) -> None:
        update_job(job_id, **event)

    result = run_scrape_once(tenant_id, date_of_stay, "api", progress_callback=progress)
    if result.get("ok"):
        saved_result = result.get("saved")
        saved_count = saved_result.get("saved") if isinstance(saved_result, dict) else saved_result
        finish_job(
            job_id,
            "success",
            "Fiyat cekme tamamlandi.",
            completed=len(result.get("results") or []),
            total=len(result.get("results") or []),
            result={
                "session_id": result.get("session_id"),
                "saved": saved_count,
                "alert_count": len(result.get("alerts") or []),
                "date_of_stay": result.get("date_of_stay"),
            },
        )
    else:
        finish_job(
            job_id,
            "error",
            "Fiyat cekme hata ile durdu.",
            error=result.get("error") or "Bilinmeyen hata",
            result={"session_id": result.get("session_id")},
        )


def _run_future_scrape_job(
    job_id: str,
    tenant_id: int,
    days: int,
    start_date: dt.date | None,
    end_date: dt.date | None,
) -> None:
    update_job(
        job_id,
        status="running",
        message="Gelecek fiyat cekme basladi.",
        started_at=dt.datetime.now(dt.UTC),
    )

    def progress(event: dict) -> None:
        update_job(job_id, **event)

    result = run_future_scrape(
        tenant_id,
        days,
        start_date,
        end_date,
        "api_future",
        progress_callback=progress,
    )
    if result.get("ok"):
        saved_result = result.get("saved")
        saved_count = saved_result.get("saved") if isinstance(saved_result, dict) else saved_result
        finish_job(
            job_id,
            "success",
            "Gelecek fiyat cekme tamamlandi.",
            completed=len(result.get("results") or []),
            total=len(result.get("results") or []),
            result={
                "session_id": result.get("session_id"),
                "saved": saved_count,
                "alert_count": len(result.get("alerts") or []),
                "days": result.get("days"),
                "date_from": result.get("date_from"),
                "date_to": result.get("date_to"),
            },
        )
    else:
        finish_job(
            job_id,
            "error",
            "Gelecek fiyat cekme hata ile durdu.",
            error=result.get("error") or "Bilinmeyen hata",
            result={"session_id": result.get("session_id")},
        )


@router.get("")
def get_dashboard(
    days: int = 8,
    start_date: dt.date | None = None,
    end_date: dt.date | None = None,
    include_ai: bool = False,
    ctx: dict = Depends(auth_context),
) -> dict:
    return dashboard_summary(int(ctx["tenant_id"]), days, start_date, end_date, include_ai)


@router.get("/status")
def get_dashboard_status(ctx: dict = Depends(auth_context)) -> dict:
    health = system_health()
    return {"ok": health.get("ok", False), "system": health}


@router.get("/prices")
def get_prices(
    days: int = 8,
    start_date: dt.date | None = None,
    end_date: dt.date | None = None,
    ctx: dict = Depends(auth_context),
) -> dict:
    return latest_prices(int(ctx["tenant_id"]), days, start_date, end_date)


@router.get("/recommendation")
def get_recommendation(
    date_of_stay: dt.date | None = None,
    occupancy_pct: int = 65,
    base_price: float | None = None,
    ctx: dict = Depends(auth_context),
) -> dict:
    return recommendation_for_date(
        date_of_stay or dt.date.today(),
        int(ctx["tenant_id"]),
        occupancy_pct,
        base_price,
    )


@router.post("/scrape")
def scrape_now(
    background_tasks: BackgroundTasks,
    date_of_stay: dt.date | None = None,
    wait: bool = False,
    ctx: dict = Depends(require_role("owner", "manager", "admin")),
) -> dict:
    tenant_id = int(ctx["tenant_id"])
    if wait:
        return run_scrape_once(tenant_id, date_of_stay, "api")
    job = create_job(tenant_id, date_of_stay)
    background_tasks.add_task(_run_scrape_job, job["id"], tenant_id, date_of_stay)
    return {"ok": True, "queued": True, "job_id": job["id"], "job": job}


@router.post("/scrape/future")
def scrape_future(
    background_tasks: BackgroundTasks,
    days: int = 8,
    start_date: dt.date | None = None,
    end_date: dt.date | None = None,
    wait: bool = False,
    ctx: dict = Depends(require_role("owner", "manager", "admin")),
) -> dict:
    tenant_id = int(ctx["tenant_id"])
    days = max(1, min(days, 30))
    if start_date and end_date and end_date > start_date:
        days = min((end_date - start_date).days, 30)
    if wait:
        return run_future_scrape(tenant_id, days, start_date, end_date, "api_future")
    job = create_job(tenant_id, None)
    job = update_job(job["id"], message=f"{days} gunluk gelecek fiyat cekme siraya alindi.") or job
    background_tasks.add_task(_run_future_scrape_job, job["id"], tenant_id, days, start_date, end_date)
    return {"ok": True, "queued": True, "job_id": job["id"], "job": job}


@router.get("/scrape/latest")
def get_latest_scrape_job(ctx: dict = Depends(auth_context)) -> dict:
    job = latest_job(int(ctx["tenant_id"]))
    return {"ok": bool(job), "job": job}


@router.get("/scrape/{job_id}")
def get_scrape_job(job_id: str, ctx: dict = Depends(auth_context)) -> dict:
    job = get_job(job_id, int(ctx["tenant_id"]))
    return {"ok": bool(job), "job": job}
