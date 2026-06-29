from __future__ import annotations

import datetime as dt
import json
import uuid
from typing import Any

from app.services.legacy_bridge import db_config, legacy_module
from app.services.saas import ensure_saas_schema


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def create_job(tenant_id: int, date_of_stay: dt.date | None, job_type: str = "price_scrape") -> dict[str, Any]:
    ensure_saas_schema()
    job_id = uuid.uuid4().hex
    cfg = db_config()
    db = legacy_module("db")
    conn = db.get_conn(cfg)
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO scrape_jobs (id, tenant_id, job_type, status, message, date_of_stay)
        VALUES (%s, %s, %s, 'queued', %s, %s)
        """,
        (job_id, tenant_id, job_type, "Price scrape queued.", date_of_stay),
    )
    conn.commit()
    cur.close()
    conn.close()
    return get_job(job_id) or {"id": job_id}


def update_job(job_id: str, **changes: Any) -> dict[str, Any] | None:
    ensure_saas_schema()
    allowed = {
        "status",
        "message",
        "completed",
        "total",
        "current_hotel",
        "started_at",
        "finished_at",
        "result",
        "error",
    }
    updates = {key: value for key, value in changes.items() if key in allowed}
    if not updates:
        return get_job(job_id)
    assignments = []
    values = []
    for key, value in updates.items():
        assignments.append(f"{key}=%s")
        if key == "result" and value is not None:
            values.append(json.dumps(value, default=str))
        else:
            values.append(value)
    values.append(job_id)
    cfg = db_config()
    db = legacy_module("db")
    conn = db.get_conn(cfg)
    cur = conn.cursor()
    cur.execute(f"UPDATE scrape_jobs SET {', '.join(assignments)} WHERE id=%s", values)
    conn.commit()
    cur.close()
    conn.close()
    return get_job(job_id)


def get_job(job_id: str, tenant_id: int | None = None) -> dict[str, Any] | None:
    ensure_saas_schema()
    cfg = db_config()
    db = legacy_module("db")
    conn = db.get_conn(cfg)
    cur = conn.cursor()
    if tenant_id is None:
        cur.execute(
            """
            SELECT id, tenant_id, job_type, status, message, completed, total,
                   current_hotel, date_of_stay, result, error, created_at, started_at, finished_at
              FROM scrape_jobs
             WHERE id=%s
            """,
            (job_id,),
        )
    else:
        cur.execute(
            """
            SELECT id, tenant_id, job_type, status, message, completed, total,
                   current_hotel, date_of_stay, result, error, created_at, started_at, finished_at
              FROM scrape_jobs
             WHERE id=%s AND tenant_id=%s
            """,
            (job_id, tenant_id),
        )
    row = cur.fetchone()
    cur.close()
    conn.close()
    return _public(row) if row else None


def latest_job(tenant_id: int | None = None) -> dict[str, Any] | None:
    ensure_saas_schema()
    cfg = db_config()
    db = legacy_module("db")
    conn = db.get_conn(cfg)
    cur = conn.cursor()
    if tenant_id:
        cur.execute(
            """
            SELECT id, tenant_id, job_type, status, message, completed, total,
                   current_hotel, date_of_stay, result, error, created_at, started_at, finished_at
              FROM scrape_jobs
             WHERE tenant_id=%s
             ORDER BY created_at DESC
             LIMIT 1
            """,
            (tenant_id,),
        )
    else:
        cur.execute(
            """
            SELECT id, tenant_id, job_type, status, message, completed, total,
                   current_hotel, date_of_stay, result, error, created_at, started_at, finished_at
              FROM scrape_jobs
             ORDER BY created_at DESC
             LIMIT 1
            """
        )
    row = cur.fetchone()
    cur.close()
    conn.close()
    return _public(row) if row else None


def finish_job(job_id: str, status: str, message: str, **changes: Any) -> dict[str, Any] | None:
    return update_job(job_id, status=status, message=message, finished_at=_now(), **changes)


def _public(row: tuple) -> dict[str, Any]:
    result = row[9] or None
    started_at = row[12]
    finished_at = row[13]
    if isinstance(started_at, dt.datetime):
        end = finished_at if isinstance(finished_at, dt.datetime) else _now()
        elapsed = max(0, int((end - started_at).total_seconds()))
    else:
        elapsed = 0
    total = int(row[6] or 0)
    completed = int(row[5] or 0)
    return {
        "id": row[0],
        "tenant_id": row[1],
        "job_type": row[2],
        "status": row[3],
        "message": row[4],
        "completed": completed,
        "total": total,
        "current_hotel": row[7],
        "date_of_stay": row[8].isoformat() if row[8] else None,
        "result": result,
        "error": row[10],
        "created_at": row[11].isoformat() if row[11] else None,
        "started_at": started_at.isoformat() if started_at else None,
        "finished_at": finished_at.isoformat() if finished_at else None,
        "elapsed_seconds": elapsed,
        "progress_pct": round((completed / total) * 100) if total else 0,
    }
