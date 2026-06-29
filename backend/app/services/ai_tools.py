from __future__ import annotations

import datetime as dt
import statistics
from typing import Any

from app.core.config import settings
from app.services.app_settings import get_app_settings
from app.services.legacy_bridge import date_range, db_config, legacy_module, own_hotel_id


def pricing_context(tenant_id: int | None = None, date_of_stay: dt.date | None = None) -> dict[str, Any]:
    tid = tenant_id or settings.default_tenant_id
    stay_date = date_of_stay or dt.date.today()
    cfg = db_config()
    db = legacy_module("db")
    analytics = legacy_module("analytics")
    recommender = legacy_module("recommender")
    own_id = own_hotel_id(tid)
    app_settings = get_app_settings(tid)

    if not own_id:
        return {"ok": False, "error": "Own hotel not found", "tenant_id": tid}

    dates = date_range(8, stay_date, stay_date + dt.timedelta(days=8))
    compset = analytics.compset_table(cfg, own_id, dates, tid)
    stats = analytics.market_stats(cfg, own_id, stay_date, tid) or _stats_from_compset(compset, stay_date.isoformat())
    occupancy = _occupancy_for_date(db, cfg, tid, stay_date)
    trend = analytics.price_trend(cfg, own_id, 14, tid)
    volatility = analytics.volatility_report(cfg, own_id, 60, tid)

    target_occ = int(app_settings.get("target_occupancy_pct") or 65)
    actual_occ = occupancy.get("occupancy_pct")
    base_price = float(app_settings.get("base_price") or 0) or None
    rule_recommendation = recommender.run_for_date(
        cfg,
        own_id,
        stay_date,
        occupancy_pct=float(actual_occ) if actual_occ is not None else 50.0,
        base_price=base_price,
        pickup_1d=int(occupancy.get("pickup_1d") or 0),
        pickup_7d=int(occupancy.get("pickup_7d") or 0),
        tenant_id=tid,
    )

    return {
        "ok": True,
        "tenant_id": tid,
        "date_of_stay": stay_date.isoformat(),
        "tool_results": {
            "hotel_settings": {
                "currency": app_settings.get("currency", "TRY"),
                "total_rooms": app_settings.get("total_rooms"),
                "base_price": app_settings.get("base_price"),
                "target_occupancy_pct": app_settings.get("target_occupancy_pct"),
                "own_hotel_name": app_settings.get("own_hotel_name"),
            },
            "market_snapshot": stats,
            "occupancy_snapshot": occupancy,
            "occupancy_basis": {
                "source": "pms_actual" if actual_occ is not None else "target_fallback",
                "effective_occupancy_pct": float(actual_occ) if actual_occ is not None else 50.0,
                "actual_occupancy_available": actual_occ is not None,
            },
            "rule_recommendation": rule_recommendation,
            "compset_today": _today_compset(compset, stay_date.isoformat()),
            "forward_market_trend": trend[:14],
            "competitor_volatility": volatility[:10],
        },
    }


def _today_compset(compset: list[dict], date_key: str) -> list[dict]:
    rows = []
    for row in compset:
        entry = row.get("prices", {}).get(date_key, {})
        rows.append(
            {
                "hotel_name": row.get("hotel_name"),
                "is_own": row.get("is_own"),
                "quality_score": row.get("quality_score"),
                "price": entry.get("price"),
                "availability": entry.get("avail"),
                "avg_price": row.get("avg_price"),
            }
        )
    return rows


def _occupancy_for_date(db, cfg: dict, tenant_id: int, check_date: dt.date) -> dict:
    try:
        rows = db.get_pickup_summary(cfg, tenant_id, check_date, check_date)
    except Exception:
        rows = []
    if not rows:
        return {
            "check_date": check_date.isoformat(),
            "otb": None,
            "total_rooms": None,
            "occupancy_pct": None,
            "adr": None,
            "pickup_1d": 0,
            "pickup_7d": 0,
        }
    row = rows[0]
    return {
        "check_date": row.get("check_date"),
        "otb": row.get("otb"),
        "total_rooms": row.get("total_rooms"),
        "occupancy_pct": row.get("occupancy_pct"),
        "adr": row.get("adr"),
        "pickup_1d": row.get("pickup_1d"),
        "pickup_7d": row.get("pickup_7d"),
    }


def _stats_from_compset(compset: list[dict], date_key: str) -> dict:
    own_price = None
    own_quality = 5.0
    comp_prices = []
    adjusted_prices = []
    sold_out = 0
    for row in compset:
        if row.get("is_own"):
            own_quality = float(row.get("quality_score") or 5)
        entry = row.get("prices", {}).get(date_key, {})
        price = entry.get("price")
        if entry.get("avail") == "sold_out" and not row.get("is_own"):
            sold_out += 1
        if not price:
            continue
        if row.get("is_own"):
            own_price = float(price)
        else:
            comp_prices.append(float(price))

    if not comp_prices:
        return {"own_price": own_price, "sold_out_count": sold_out}

    for row in compset:
        if row.get("is_own"):
            continue
        entry = row.get("prices", {}).get(date_key, {})
        if entry.get("price"):
            competitor_quality = float(row.get("quality_score") or 5)
            adjusted_prices.append(float(entry["price"]) * own_quality / competitor_quality)

    below = sum(1 for price in comp_prices if own_price and price < own_price)
    return {
        "own_price": round(own_price) if own_price else None,
        "market_avg": round(sum(comp_prices) / len(comp_prices)),
        "market_min": round(min(comp_prices)),
        "market_max": round(max(comp_prices)),
        "quality_adjusted_avg": round(sum(adjusted_prices) / len(adjusted_prices)),
        "quality_adjusted_benchmark": round(statistics.median(adjusted_prices)),
        "quality_adjusted_min": round(min(adjusted_prices)),
        "quality_adjusted_max": round(max(adjusted_prices)),
        "own_quality_score": own_quality,
        "position_pct": round(below / len(comp_prices) * 100) if own_price else None,
        "comp_count": len(comp_prices),
        "sold_out_count": sold_out,
    }
