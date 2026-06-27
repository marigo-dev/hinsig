from __future__ import annotations

import datetime as dt
import json
from typing import Any

from app.services.ai_pricing import ai_price_advice
from app.services.legacy_bridge import db_config, legacy_module
from app.services.saas import ensure_saas_schema, log_audit


def create_ai_recommendation(tenant_id: int, date_of_stay: dt.date | None = None, user_id: int | None = None) -> dict[str, Any]:
    ensure_saas_schema()
    stay_date = date_of_stay or dt.date.today()
    result = ai_price_advice(tenant_id, stay_date)
    advice = result.get("advice") or {}
    context = result.get("context") or {}
    rec_id = _save(tenant_id, stay_date, advice, context)
    log_audit(tenant_id, user_id, "ai.recommendation.create", "ai_recommendation", str(rec_id))
    return {**result, "recommendation_id": rec_id}


def latest_ai_recommendation(tenant_id: int) -> dict[str, Any]:
    ensure_saas_schema()
    rows = _query(tenant_id, limit=1)
    return {"ok": bool(rows), "recommendation": rows[0] if rows else None}


def ai_recommendation_history(tenant_id: int, limit: int = 30) -> dict[str, Any]:
    ensure_saas_schema()
    return {"ok": True, "items": _query(tenant_id, limit=max(1, min(limit, 100)))}


def update_feedback(tenant_id: int, recommendation_id: int, status: str, note: str | None = None) -> dict[str, Any]:
    ensure_saas_schema()
    if status not in {"accepted", "ignored", "edited"}:
        return {"ok": False, "error": "Invalid feedback status"}
    cfg = db_config()
    db = legacy_module("db")
    conn = db.get_conn(cfg)
    cur = conn.cursor()
    cur.execute(
        """
        UPDATE ai_recommendations
           SET feedback_status=%s, feedback_note=%s
         WHERE tenant_id=%s AND id=%s
        RETURNING id
        """,
        (status, note, tenant_id, recommendation_id),
    )
    row = cur.fetchone()
    conn.commit()
    cur.close()
    conn.close()
    if not row:
        return {"ok": False, "error": "Recommendation not found"}
    log_audit(tenant_id, None, "ai.recommendation.feedback", "ai_recommendation", str(recommendation_id), {"status": status})
    return {"ok": True, "recommendation_id": recommendation_id, "feedback_status": status}


def _save(tenant_id: int, stay_date: dt.date, advice: dict[str, Any], context: dict[str, Any]) -> int:
    cfg = db_config()
    db = legacy_module("db")
    conn = db.get_conn(cfg)
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO ai_recommendations (
            tenant_id, date_of_stay, recommended_price, action, confidence,
            title, summary, reasons, risks, next_steps, input_snapshot
        )
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
        RETURNING id
        """,
        (
            tenant_id,
            stay_date,
            advice.get("recommended_price"),
            advice.get("action") or "wait_for_data",
            advice.get("confidence") or 0,
            advice.get("title") or "",
            advice.get("summary") or "",
            json.dumps(advice.get("reasons") or [], ensure_ascii=False),
            json.dumps(advice.get("risks") or [], ensure_ascii=False),
            json.dumps(advice.get("next_steps") or [], ensure_ascii=False),
            json.dumps(context, ensure_ascii=False, default=str),
        ),
    )
    rec_id = cur.fetchone()[0]
    conn.commit()
    cur.close()
    conn.close()
    return int(rec_id)


def _query(tenant_id: int, limit: int) -> list[dict[str, Any]]:
    cfg = db_config()
    db = legacy_module("db")
    conn = db.get_conn(cfg)
    cur = conn.cursor()
    cur.execute(
        """
        SELECT id, date_of_stay, recommended_price, action, confidence, title,
               summary, reasons, risks, next_steps, feedback_status, feedback_note, created_at
          FROM ai_recommendations
         WHERE tenant_id=%s
         ORDER BY created_at DESC
         LIMIT %s
        """,
        (tenant_id, limit),
    )
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return [
        {
            "id": row[0],
            "date_of_stay": row[1].isoformat() if row[1] else None,
            "recommended_price": float(row[2]) if row[2] is not None else None,
            "action": row[3],
            "confidence": float(row[4]) if row[4] is not None else 0,
            "title": row[5],
            "summary": row[6],
            "reasons": row[7] or [],
            "risks": row[8] or [],
            "next_steps": row[9] or [],
            "feedback_status": row[10],
            "feedback_note": row[11],
            "created_at": row[12].isoformat() if row[12] else None,
        }
        for row in rows
    ]
