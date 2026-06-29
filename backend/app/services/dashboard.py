from __future__ import annotations

import datetime as dt

from app.core.config import settings
from app.services.ai_pricing import ai_price_advice
from app.services.app_settings import get_app_settings
from app.services.legacy_bridge import date_range, db_config, legacy_module, own_hotel_id


def dashboard_summary(
    tenant_id: int | None = None,
    days: int = 8,
    start_date: dt.date | None = None,
    end_date: dt.date | None = None,
    include_ai: bool = False,
) -> dict:
    tid = tenant_id or settings.default_tenant_id
    cfg = db_config()
    db = legacy_module("db")
    analytics = legacy_module("analytics")
    recommender = legacy_module("recommender")
    app_settings = get_app_settings(tid)
    target_occ = int(app_settings.get("target_occupancy_pct") or 65)
    base_price = float(app_settings.get("base_price") or 0) or None

    own_id = own_hotel_id(tid)
    dates = date_range(days, start_date, end_date)
    today = dt.date.today()
    occupancy = _today_occupancy(db, cfg, tid, today)
    actual_occupancy = occupancy.get("occupancy_pct")
    effective_occupancy = float(actual_occupancy) if actual_occupancy is not None else 50.0

    compset = analytics.compset_table(cfg, own_id, dates, tid) if own_id else []
    stats = analytics.market_stats(cfg, own_id, today, tid) if own_id else {}
    recommendation = (
        recommender.run_for_date(
            cfg,
            own_id,
            today,
            occupancy_pct=effective_occupancy,
            base_price=base_price,
            pickup_1d=int(occupancy.get("pickup_1d") or 0),
            pickup_7d=int(occupancy.get("pickup_7d") or 0),
            tenant_id=tid,
        )
        if own_id
        else None
    )

    if compset and not stats:
        stats = _stats_from_compset(compset, today.isoformat())

    if compset and recommendation is None:
        price_map = {}
        for row in compset:
            price = row.get("prices", {}).get(today.isoformat(), {}).get("price")
            if price:
                price_map[row["hotel_name"]] = f"{int(price):,} TL".replace(",", ".")
        own_row = next((row for row in compset if row.get("is_own")), None)
        if own_row and price_map:
            recommendation = recommender.run_from_prices(
                price_map,
                occupancy_pct=effective_occupancy,
                base_price=base_price or stats.get("market_min") or 0,
                our_hotel_name=own_row["hotel_name"],
                date_of_stay=today,
            )

    alerts = db.get_unread_alerts(cfg, tid, limit=10)
    daily_action = _daily_action(stats, recommendation, occupancy, app_settings)
    ai_recommendation = ai_price_advice(tid, today) if include_ai else None

    return {
        "tenant_id": tid,
        "own_hotel_id": own_id,
        "date": today.isoformat(),
        "stats": stats,
        "occupancy": occupancy,
        "recommendation": recommendation,
        "ai_recommendation": ai_recommendation.get("advice") if ai_recommendation else None,
        "ai_recommendation_status": (
            {
                "ok": ai_recommendation.get("ok"),
                "source": ai_recommendation.get("source"),
                "model": ai_recommendation.get("model"),
                "error": ai_recommendation.get("error"),
            }
            if ai_recommendation
            else None
        ),
        "daily_action": daily_action,
        "settings": {
            "total_rooms": app_settings.get("total_rooms"),
            "base_price": app_settings.get("base_price"),
            "target_occupancy_pct": app_settings.get("target_occupancy_pct"),
            "default_scrape_days": app_settings.get("default_scrape_days"),
            "currency": app_settings.get("currency"),
            "timezone": app_settings.get("timezone"),
        },
        "compset": compset,
        "alerts": alerts,
        "unread_alert_count": db.unread_alert_count(cfg, tid),
    }


def _today_occupancy(db, cfg: dict, tenant_id: int, today: dt.date) -> dict:
    try:
        rows = db.get_pickup_summary(cfg, tenant_id, today, today)
    except Exception:
        rows = []
    if not rows:
        return {
            "check_date": today.isoformat(),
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


def _daily_action(stats: dict, recommendation: dict | None, occupancy: dict, app_settings: dict) -> dict:
    own_price = stats.get("own_price")
    recommended = recommendation.get("recommended_price") if recommendation else None
    market_avg = stats.get("market_avg")
    occ = occupancy.get("occupancy_pct")
    target_occ = app_settings.get("target_occupancy_pct")

    if not own_price and not market_avg:
        return {
            "title": "Once fiyatlari cek",
            "tone": "warning",
            "message": "Bugun icin piyasa fiyat verisi yok. Canli fiyat cekimiyle basla.",
        }

    if occ is None:
        return {
            "title": "Doluluk PDF'i yukle",
            "tone": "warning",
            "message": "Bugunku doluluk verisi yok. History and Forecast PDF yuklenince fiyat onerisi daha saglam olur.",
        }

    if recommended and own_price:
        diff_pct = round((recommended - own_price) / own_price * 100)
        if diff_pct >= 5:
            return {
                "title": "Fiyati artirmayi degerlendir",
                "tone": "up",
                "message": f"Oneri mevcut fiyatin %{diff_pct} uzerinde. Doluluk ve rakip fiyatlari artisi destekliyor.",
            }
        if diff_pct <= -5:
            return {
                "title": "Fiyati asagi cekmeyi degerlendir",
                "tone": "down",
                "message": f"Oneri mevcut fiyatin %{abs(diff_pct)} altinda. Talep veya piyasa konumu zayif gorunuyor.",
            }

    if target_occ and occ >= target_occ:
        return {
            "title": "Fiyati koru veya kademeli artir",
            "tone": "up",
            "message": f"Doluluk %{round(float(occ))}; hedef %{target_occ}. Acele indirim ihtiyaci gorunmuyor.",
        }

    return {
        "title": "Fiyati yakindan izle",
        "tone": "neutral",
        "message": "Piyasa ve doluluk dengeli. Buyuk fiyat hareketi yerine rakip degisimlerini takip et.",
    }


def _stats_from_compset(compset: list[dict], date_key: str) -> dict:
    own_price = None
    comp_prices = []
    for row in compset:
        price = row.get("prices", {}).get(date_key, {}).get("price")
        if not price:
            continue
        if row.get("is_own"):
            own_price = float(price)
        else:
            comp_prices.append(float(price))

    if not comp_prices:
        return {"own_price": own_price}

    below = sum(1 for price in comp_prices if own_price and price < own_price)
    return {
        "own_price": round(own_price) if own_price else None,
        "market_avg": round(sum(comp_prices) / len(comp_prices)),
        "market_min": round(min(comp_prices)),
        "market_max": round(max(comp_prices)),
        "position_pct": round(below / len(comp_prices) * 100) if own_price else None,
        "comp_count": len(comp_prices),
        "sold_out_count": 0,
    }


def latest_prices(
    tenant_id: int | None = None,
    days: int = 8,
    start_date: dt.date | None = None,
    end_date: dt.date | None = None,
) -> dict:
    tid = tenant_id or settings.default_tenant_id
    cfg = db_config()
    analytics = legacy_module("analytics")
    own_id = own_hotel_id(tid)
    if not own_id:
        return {"tenant_id": tid, "items": []}
    return {
        "tenant_id": tid,
        "items": analytics.compset_table(cfg, own_id, date_range(days, start_date, end_date), tid),
    }


def recommendation_for_date(
    date_of_stay: dt.date,
    tenant_id: int | None = None,
    occupancy_pct: int = 65,
    base_price: float | None = None,
) -> dict:
    tid = tenant_id or settings.default_tenant_id
    cfg = db_config()
    rec = legacy_module("recommender")
    own_id = own_hotel_id(tid)
    if not own_id:
        return {"ok": False, "error": "Own hotel not found"}
    result = rec.run_for_date(cfg, own_id, date_of_stay, occupancy_pct, base_price, tid)
    return {"ok": result is not None, "recommendation": result}
