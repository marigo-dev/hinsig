from __future__ import annotations

import datetime as dt
from typing import Any

from app.core.config import settings
from app.services.legacy_bridge import db_config, legacy_module, own_hotel_id


def analysis_summary(tenant_id: int | None = None, days: int = 30) -> dict[str, Any]:
    tid = tenant_id or settings.default_tenant_id
    day_count = max(7, min(int(days or 30), 90))
    cfg = db_config()
    analytics = legacy_module("analytics")
    own_id = own_hotel_id(tid)
    if not own_id:
        return {"ok": False, "tenant_id": tid, "error": "Own hotel not found"}

    trend = analytics.price_trend(cfg, own_id, day_count, tid)
    weekday = analytics.weekday_analysis(cfg, own_id, 90)
    volatility = analytics.volatility_report(cfg, own_id, 90, tid)
    changes = _recent_price_changes(cfg, own_id, tid)
    opportunities = _opportunities(trend)

    return {
        "ok": True,
        "tenant_id": tid,
        "days": day_count,
        "generated_at": dt.datetime.now(dt.UTC).isoformat(),
        "summary": _summary(trend, changes),
        "market_trend": trend,
        "weekday_analysis": weekday,
        "volatility": volatility,
        "recent_changes": changes,
        "opportunities": opportunities,
    }


def _summary(trend: list[dict], changes: list[dict]) -> dict:
    priced_rows = [row for row in trend if row.get("market_avg")]
    own_rows = [row for row in trend if row.get("own_price") and row.get("market_avg")]
    avg_gap_pct = None
    if own_rows:
        gaps = [
            (float(row["own_price"]) - float(row["market_avg"])) / float(row["market_avg"]) * 100
            for row in own_rows
            if row.get("market_avg")
        ]
        avg_gap_pct = round(sum(gaps) / len(gaps), 1) if gaps else None
    return {
        "priced_days": len(priced_rows),
        "own_priced_days": len(own_rows),
        "avg_gap_pct": avg_gap_pct,
        "changed_hotels": sum(1 for row in changes if row.get("change_amount")),
    }


def _opportunities(trend: list[dict]) -> list[dict]:
    rows = []
    for row in trend:
        own = row.get("own_price")
        market = row.get("market_avg")
        if not own or not market:
            continue
        gap_pct = round((float(own) - float(market)) / float(market) * 100, 1)
        if gap_pct <= -8:
            rows.append(
                {
                    "date": row["date"],
                    "type": "increase",
                    "title": "Opportunity to raise rates",
                    "message": f"Our rate is {abs(gap_pct)}% below the market average.",
                    "gap_pct": gap_pct,
                }
            )
        elif gap_pct >= 12:
            rows.append(
                {
                    "date": row["date"],
                    "type": "risk",
                    "title": "Rate above the market",
                    "message": f"Our rate is {gap_pct}% above the market average.",
                    "gap_pct": gap_pct,
                }
            )
    return rows[:8]


def _recent_price_changes(cfg: dict, own_hotel_id_value: int, tenant_id: int) -> list[dict]:
    db = legacy_module("db")
    try:
        conn = db.get_conn(cfg)
        cur = conn.cursor()
        cur.execute(
            """
            WITH scoped_hotels AS (
                SELECT h.id, h.name, h.is_own_property
                  FROM hotels h
                 WHERE h.tenant_id=%s
                   AND h.active=TRUE
                   AND (
                        h.id=%s
                        OR EXISTS (
                            SELECT 1 FROM competitor_sets cs
                             WHERE cs.tenant_id=h.tenant_id
                               AND cs.own_hotel_id=%s
                               AND cs.competitor_id=h.id
                        )
                   )
            ),
            ranked AS (
                SELECT sh.name, sh.is_own_property, p.date_of_stay, p.scraped_at, p.price,
                       ROW_NUMBER() OVER (
                           PARTITION BY p.hotel_id
                           ORDER BY p.scraped_at DESC, p.id DESC
                       ) AS rn
                  FROM price_snapshots p
                  JOIN scoped_hotels sh ON sh.id=p.hotel_id
                 WHERE p.is_valid=TRUE
                   AND p.price IS NOT NULL
            )
            SELECT latest.name,
                   latest.is_own_property,
                   latest.date_of_stay,
                   latest.scraped_at,
                   latest.price,
                   previous.price AS previous_price
              FROM ranked latest
              LEFT JOIN ranked previous
                ON previous.name=latest.name AND previous.rn=2
             WHERE latest.rn=1
             ORDER BY latest.is_own_property DESC, latest.name
            """,
            (tenant_id, own_hotel_id_value, own_hotel_id_value),
        )
        rows = cur.fetchall()
        cur.close()
        conn.close()
        result = []
        for name, is_own, date_of_stay, scraped_at, price, previous_price in rows:
            change = float(price) - float(previous_price) if previous_price else None
            pct = round(change / float(previous_price) * 100, 1) if change and previous_price else None
            result.append(
                {
                    "hotel_name": name,
                    "is_own": bool(is_own),
                    "date_of_stay": str(date_of_stay),
                    "scraped_at": scraped_at.isoformat() if scraped_at else None,
                    "price": float(price) if price else None,
                    "previous_price": float(previous_price) if previous_price else None,
                    "change_amount": round(change) if change else 0,
                    "change_pct": pct,
                }
            )
        return result
    except Exception:
        return []
