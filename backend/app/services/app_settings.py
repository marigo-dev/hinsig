from __future__ import annotations

from app.core.config import settings
from app.services.catalog import ensure_ankara_catalog
from app.services.legacy_bridge import db_config, legacy_module


DEFAULTS = {
    "total_rooms": 119,
    "base_price": 0,
    "target_occupancy_pct": 75,
    "default_scrape_days": 8,
    "currency": "TRY",
    "timezone": "Europe/Istanbul",
}


def _ensure_settings_table(cfg: dict) -> None:
    db = legacy_module("db")
    conn = db.get_conn(cfg)
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS tenant_settings (
            tenant_id INTEGER PRIMARY KEY REFERENCES tenants(id) ON DELETE CASCADE,
            total_rooms INTEGER DEFAULT 119,
            base_price NUMERIC(10,2) DEFAULT 0,
            target_occupancy_pct SMALLINT DEFAULT 75,
            default_scrape_days SMALLINT DEFAULT 8,
            updated_at TIMESTAMPTZ DEFAULT NOW()
        )
        """
    )
    conn.commit()
    cur.close()
    conn.close()


def get_app_settings(tenant_id: int | None = None) -> dict:
    tid = tenant_id or settings.default_tenant_id
    cfg = db_config()
    ensure_ankara_catalog(tid)
    _ensure_settings_table(cfg)
    db = legacy_module("db")

    try:
        conn = db.get_conn(cfg)
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO tenant_settings (tenant_id)
            VALUES (%s)
            ON CONFLICT (tenant_id) DO NOTHING
            """,
            (tid,),
        )
        conn.commit()

        cur.execute(
            """
            SELECT t.id, t.name, t.slug, t.timezone, t.currency,
                   ts.total_rooms, ts.base_price, ts.target_occupancy_pct,
                   ts.default_scrape_days,
                   h.id AS own_hotel_id, h.name AS own_hotel_name
              FROM tenants t
              LEFT JOIN tenant_settings ts ON ts.tenant_id=t.id
              LEFT JOIN hotels h ON h.tenant_id=t.id AND h.is_own_property=TRUE
             WHERE t.id=%s
             LIMIT 1
            """,
            (tid,),
        )
        row = cur.fetchone()
        cur.execute(
            """
            SELECT id, name
              FROM hotels
             WHERE tenant_id=%s AND active=TRUE
             ORDER BY is_own_property DESC, name
            """,
            (tid,),
        )
        hotels = [{"id": hotel[0], "name": hotel[1]} for hotel in cur.fetchall()]
        cur.close()
        conn.close()

        if not row:
            return {"ok": False, "tenant_id": tid, "error": "Tenant not found"}

        return {
            "ok": True,
            "tenant_id": row[0],
            "tenant_name": row[1],
            "tenant_slug": row[2],
            "timezone": row[3] or DEFAULTS["timezone"],
            "currency": row[4] or DEFAULTS["currency"],
            "total_rooms": int(row[5] or DEFAULTS["total_rooms"]),
            "base_price": float(row[6] or DEFAULTS["base_price"]),
            "target_occupancy_pct": int(row[7] or DEFAULTS["target_occupancy_pct"]),
            "default_scrape_days": int(row[8] or DEFAULTS["default_scrape_days"]),
            "own_hotel_id": row[9],
            "own_hotel_name": row[10],
            "hotel_options": hotels,
        }
    except Exception as exc:
        return {"ok": False, "tenant_id": tid, "error": str(exc)}


def update_app_settings(
    *,
    tenant_id: int | None = None,
    tenant_name: str,
    timezone: str,
    currency: str,
    own_hotel_id: int | None,
    total_rooms: int,
    base_price: float,
    target_occupancy_pct: int,
    default_scrape_days: int,
) -> dict:
    tid = tenant_id or settings.default_tenant_id
    cfg = db_config()
    ensure_ankara_catalog(tid)
    _ensure_settings_table(cfg)
    db = legacy_module("db")

    clean_name = tenant_name.strip() or "Ibis Styles Ankara"
    clean_timezone = timezone.strip() or DEFAULTS["timezone"]
    clean_currency = (currency.strip().upper() or DEFAULTS["currency"])[:3]
    clean_rooms = max(1, int(total_rooms or DEFAULTS["total_rooms"]))
    clean_base = max(0, float(base_price or 0))
    clean_target = min(100, max(1, int(target_occupancy_pct or DEFAULTS["target_occupancy_pct"])))
    clean_days = min(30, max(1, int(default_scrape_days or DEFAULTS["default_scrape_days"])))

    try:
        conn = db.get_conn(cfg)
        cur = conn.cursor()
        cur.execute(
            """
            UPDATE tenants
               SET name=%s, timezone=%s, currency=%s
             WHERE id=%s
            """,
            (clean_name, clean_timezone, clean_currency, tid),
        )
        cur.execute(
            """
            INSERT INTO tenant_settings (
                tenant_id, total_rooms, base_price,
                target_occupancy_pct, default_scrape_days, updated_at
            )
            VALUES (%s, %s, %s, %s, %s, NOW())
            ON CONFLICT (tenant_id) DO UPDATE
                SET total_rooms=EXCLUDED.total_rooms,
                    base_price=EXCLUDED.base_price,
                    target_occupancy_pct=EXCLUDED.target_occupancy_pct,
                    default_scrape_days=EXCLUDED.default_scrape_days,
                    updated_at=NOW()
            """,
            (tid, clean_rooms, clean_base, clean_target, clean_days),
        )

        if own_hotel_id:
            cur.execute(
                """
                SELECT id FROM hotels
                 WHERE tenant_id=%s AND id=%s AND active=TRUE
                """,
                (tid, own_hotel_id),
            )
            if not cur.fetchone():
                raise RuntimeError("Own hotel must be an active hotel")
            cur.execute(
                "UPDATE hotels SET is_own_property=FALSE WHERE tenant_id=%s",
                (tid,),
            )
            cur.execute(
                "UPDATE hotels SET is_own_property=TRUE WHERE tenant_id=%s AND id=%s",
                (tid, own_hotel_id),
            )
            cur.execute(
                "DELETE FROM competitor_sets WHERE tenant_id=%s AND competitor_id=%s",
                (tid, own_hotel_id),
            )

        conn.commit()
        cur.close()
        conn.close()
        return get_app_settings(tid)
    except Exception as exc:
        return {"ok": False, "tenant_id": tid, "error": str(exc)}
