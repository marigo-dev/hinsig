from __future__ import annotations

from app.core.config import settings
from app.services.legacy_bridge import db_config, legacy_module


ANKARA_HOTEL_CATALOG = [
    {"name": "Ankara HiltonSA", "star_rating": 5},
    {"name": "Sheraton Ankara Hotel & Convention Center", "star_rating": 5},
    {"name": "JW Marriott Hotel Ankara", "star_rating": 5},
    {"name": "Divan Ankara", "star_rating": 5},
    {"name": "Wyndham Ankara", "star_rating": 5},
    {"name": "Movenpick Hotel Ankara", "star_rating": 5},
    {"name": "CPAnkara Hotel", "star_rating": 5},
    {"name": "Grand Ankara Hotel Convention Center", "star_rating": 5},
    {"name": "Latanya Hotel Ankara", "star_rating": 5},
    {"name": "The Green Park Hotel Ankara", "star_rating": 5},
    {"name": "Metropolitan Hotels Ankara", "star_rating": 5},
    {"name": "New Park Hotel Ankara", "star_rating": 5},
    {"name": "Point Hotel Ankara", "star_rating": 5},
    {"name": "Meyra Palace", "star_rating": 5},
    {"name": "Bilkent Hotel and Conference Center", "star_rating": 5},
    {"name": "Anemon Ankara", "star_rating": 4},
    {"name": "Holiday Inn Ankara Cukurambar", "star_rating": 5},
    {"name": "Downtown Ankara Hotel", "star_rating": 5},
    {"name": "Radisson Blu Hotel Ankara", "star_rating": 4},
    {"name": "Occidental Ankara", "star_rating": 4},
    {"name": "Holiday Inn Ankara Kavaklidere", "star_rating": 4},
    {"name": "Demora Hotel Ankara", "star_rating": 4},
    {"name": "The Wings Hotels Neva Palas", "star_rating": 4},
    {"name": "Mercure Ankara Kizilay", "star_rating": 4},
    {"name": "Hotel Ickale", "star_rating": 5},
    {"name": "Ankara Plaza Hotel", "star_rating": 4},
    {"name": "Class Hotel Ankara", "star_rating": 4},
    {"name": "Ontur Butik Hotel Ankara", "star_rating": 4},
    {"name": "Limak Ambassadore Hotel Ankara", "star_rating": 4},
    {"name": "Rox Hotel Ankara", "star_rating": 4},
    {"name": "Nira Boutique Hotel", "star_rating": 4},
    {"name": "Atakosk Hotel", "star_rating": 5},
    {"name": "Q Hotel Ankara", "star_rating": 4},
    {"name": "Koza Suite Hotel", "star_rating": 4},
    {"name": "Aldino Hotel & Spa", "star_rating": 4},
    {"name": "Hotel Best Ankara", "star_rating": 4},
    {"name": "Hotel Houston", "star_rating": 4},
    {"name": "Gordion Hotel", "star_rating": 4},
    {"name": "Kahya Hotel Ankara", "star_rating": 4},
    {"name": "Bugday Hotel", "star_rating": 4},
    {"name": "Ilci Residence Hotel", "star_rating": 4},
    {"name": "Gurkent Hotel", "star_rating": 4},
    {"name": "Enerji Otel", "star_rating": 3},
    {"name": "Business Park Hotel", "star_rating": 4},
    {"name": "Ankara Royal Hotel", "star_rating": 4},
    {"name": "Elit Palas Hotel", "star_rating": 4},
    {"name": "Starton Hotel", "star_rating": 3},
    {"name": "Lion City Hotel Ankara", "star_rating": 3},
    {"name": "Asal Hotel", "star_rating": 3},
    {"name": "Mina 1 Hotel", "star_rating": 2},
]


def default_hotels() -> list[dict]:
    legacy = legacy_module("hinsig_revize")
    return list(getattr(legacy, "HOTEL_DEFS", []))


def seed_default_hotels(tenant_id: int | None = None) -> dict:
    legacy_db = legacy_module("db")
    cfg = db_config()
    tid = tenant_id or settings.default_tenant_id
    err = legacy_db.seed_hotels(cfg, default_hotels(), tid)
    return {"ok": err is None, "error": err, "tenant_id": tid}


def init_database() -> dict:
    legacy_db = legacy_module("db")
    cfg = db_config()
    err = legacy_db.init_db(cfg, settings.legacy_app_path)
    return {"ok": err is None, "error": err}


def _catalog_seed_rows() -> list[dict]:
    rows: dict[str, dict] = {}
    for hotel in ANKARA_HOTEL_CATALOG:
        rows[hotel["name"].casefold()] = {
            "name": hotel["name"],
            "city": "Ankara",
            "country": "TR",
            "star_rating": hotel.get("star_rating"),
            "trivago_id": hotel.get("trivago_id", ""),
            "trivago_slug": hotel.get("trivago_slug", ""),
            "is_own_property": False,
        }

    for hotel in default_hotels():
        key = hotel["name"].casefold()
        rows[key] = {
            **rows.get(key, {}),
            "name": hotel["name"],
            "city": "Ankara",
            "country": "TR",
            "star_rating": rows.get(key, {}).get("star_rating"),
            "trivago_id": hotel.get("id", ""),
            "trivago_slug": hotel.get("slug", ""),
            "is_own_property": bool(hotel.get("our_hotel")),
        }
    return sorted(rows.values(), key=lambda item: (not item["is_own_property"], item["name"].casefold()))


def ensure_ankara_catalog(tenant_id: int | None = None) -> dict:
    legacy_db = legacy_module("db")
    cfg = db_config()
    tid = tenant_id or settings.default_tenant_id

    try:
        conn = legacy_db.get_conn(cfg)
        cur = conn.cursor()
        count = 0
        for hotel in _catalog_seed_rows():
            cur.execute(
                """
                INSERT INTO hotels (
                    tenant_id, name, city, country, star_rating,
                    trivago_id, trivago_slug, is_own_property, active
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, TRUE)
                ON CONFLICT (tenant_id, name) DO UPDATE
                    SET city=EXCLUDED.city,
                        country=EXCLUDED.country,
                        star_rating=COALESCE(EXCLUDED.star_rating, hotels.star_rating),
                        trivago_id=COALESCE(NULLIF(EXCLUDED.trivago_id, ''), hotels.trivago_id),
                        trivago_slug=COALESCE(NULLIF(EXCLUDED.trivago_slug, ''), hotels.trivago_slug),
                        is_own_property=hotels.is_own_property OR EXCLUDED.is_own_property
                """,
                (
                    tid,
                    hotel["name"],
                    hotel["city"],
                    hotel["country"],
                    hotel["star_rating"],
                    hotel["trivago_id"],
                    hotel["trivago_slug"],
                    hotel["is_own_property"],
                ),
            )
            count += 1
        conn.commit()
        cur.close()
        conn.close()
        return {"ok": True, "tenant_id": tid, "count": count}
    except Exception as exc:
        return {"ok": False, "tenant_id": tid, "error": str(exc)}


def hotel_catalog(tenant_id: int | None = None, include_inactive: bool = False) -> dict:
    seed_result = ensure_ankara_catalog(tenant_id)
    if not seed_result.get("ok"):
        return {"ok": False, "items": [], **seed_result}

    legacy_db = legacy_module("db")
    cfg = db_config()
    tid = seed_result["tenant_id"]
    try:
        conn = legacy_db.get_conn(cfg)
        cur = conn.cursor()
        cur.execute(
            """
            SELECT own.id
              FROM hotels own
             WHERE own.tenant_id=%s AND own.is_own_property=TRUE
             ORDER BY own.id
             LIMIT 1
            """,
            (tid,),
        )
        own_row = cur.fetchone()
        own_hotel_id = own_row[0] if own_row else None

        cur.execute(
            """
            SELECT h.id, h.name, h.city, h.country, h.star_rating,
                   COALESCE(h.trivago_id, '') AS trivago_id,
                   COALESCE(h.trivago_slug, '') AS trivago_slug,
                   h.is_own_property,
                   CASE WHEN cs.id IS NULL THEN FALSE ELSE TRUE END AS selected,
                   h.active
              FROM hotels h
              LEFT JOIN competitor_sets cs
                ON cs.tenant_id=h.tenant_id
               AND cs.competitor_id=h.id
               AND cs.own_hotel_id=%s
             WHERE h.tenant_id=%s
               AND (%s OR h.active=TRUE)
             ORDER BY h.is_own_property DESC, selected DESC, h.name
            """,
            (own_hotel_id, tid, include_inactive),
        )
        items = []
        for row in cur.fetchall():
            trivago_id = row[5] or ""
            trivago_slug = row[6] or ""
            items.append(
                {
                    "id": row[0],
                    "name": row[1],
                    "city": row[2],
                    "country": row[3],
                    "star_rating": row[4],
                    "trivago_id": trivago_id,
                    "trivago_slug": trivago_slug,
                    "is_own_property": bool(row[7]),
                    "selected": bool(row[8]),
                    "active": bool(row[9]),
                    "trackable": bool(trivago_id and trivago_slug),
                }
            )
        cur.close()
        conn.close()
        return {
            "ok": True,
            "tenant_id": tid,
            "own_hotel_id": own_hotel_id,
            "items": items,
            "selected_count": sum(1 for item in items if item["selected"]),
            "trackable_count": sum(1 for item in items if item["trackable"] and not item["is_own_property"]),
        }
    except Exception as exc:
        return {"ok": False, "tenant_id": tid, "items": [], "error": str(exc)}


def update_competitors(hotel_ids: list[int], tenant_id: int | None = None) -> dict:
    ensure_result = ensure_ankara_catalog(tenant_id)
    if not ensure_result.get("ok"):
        return ensure_result

    legacy_db = legacy_module("db")
    cfg = db_config()
    tid = ensure_result["tenant_id"]
    requested_ids = sorted({int(hid) for hid in hotel_ids if int(hid) > 0})

    try:
        conn = legacy_db.get_conn(cfg)
        cur = conn.cursor()
        cur.execute(
            """
            SELECT id FROM hotels
             WHERE tenant_id=%s AND is_own_property=TRUE
             ORDER BY id
             LIMIT 1
            """,
            (tid,),
        )
        own_row = cur.fetchone()
        if not own_row:
            raise RuntimeError("Own hotel could not be found")
        own_hotel_id = own_row[0]

        valid_ids = []
        if requested_ids:
            cur.execute(
                """
                SELECT id FROM hotels
                 WHERE tenant_id=%s
                   AND active=TRUE
                   AND is_own_property=FALSE
                   AND NULLIF(trivago_id, '') IS NOT NULL
                   AND NULLIF(trivago_slug, '') IS NOT NULL
                   AND id = ANY(%s)
                """,
                (tid, requested_ids),
            )
            valid_ids = [row[0] for row in cur.fetchall()]

        cur.execute(
            "DELETE FROM competitor_sets WHERE tenant_id=%s AND own_hotel_id=%s",
            (tid, own_hotel_id),
        )
        for competitor_id in valid_ids:
            cur.execute(
                """
                INSERT INTO competitor_sets (tenant_id, own_hotel_id, competitor_id)
                VALUES (%s, %s, %s)
                ON CONFLICT (own_hotel_id, competitor_id) DO NOTHING
                """,
                (tid, own_hotel_id, competitor_id),
            )
        conn.commit()
        cur.close()
        conn.close()
        return {"ok": True, "tenant_id": tid, "selected_count": len(valid_ids)}
    except Exception as exc:
        return {"ok": False, "tenant_id": tid, "error": str(exc)}


def update_hotel_mapping(
    hotel_id: int,
    *,
    name: str,
    star_rating: int | None,
    trivago_id: str,
    trivago_slug: str,
    active: bool = True,
    tenant_id: int | None = None,
) -> dict:
    ensure_result = ensure_ankara_catalog(tenant_id)
    if not ensure_result.get("ok"):
        return ensure_result

    legacy_db = legacy_module("db")
    cfg = db_config()
    tid = ensure_result["tenant_id"]
    clean_name = name.strip()
    clean_id = trivago_id.strip()
    clean_slug = trivago_slug.strip()
    clean_star = star_rating if star_rating and 1 <= star_rating <= 5 else None

    if not clean_name:
        return {"ok": False, "tenant_id": tid, "error": "Hotel name is required"}

    try:
        conn = legacy_db.get_conn(cfg)
        cur = conn.cursor()
        cur.execute(
            """
            UPDATE hotels
               SET name=%s,
                   star_rating=%s,
                   trivago_id=%s,
                   trivago_slug=%s,
                   active=%s
             WHERE tenant_id=%s AND id=%s AND is_own_property=FALSE
             RETURNING id
            """,
            (clean_name, clean_star, clean_id, clean_slug, active, tid, hotel_id),
        )
        row = cur.fetchone()
        if not row:
            raise RuntimeError("Hotel could not be updated")
        conn.commit()
        cur.close()
        conn.close()
        return {"ok": True, "tenant_id": tid, "hotel_id": row[0]}
    except Exception as exc:
        return {"ok": False, "tenant_id": tid, "error": str(exc)}


def create_hotel(
    *,
    name: str,
    star_rating: int | None = None,
    trivago_id: str = "",
    trivago_slug: str = "",
    tenant_id: int | None = None,
) -> dict:
    ensure_result = ensure_ankara_catalog(tenant_id)
    if not ensure_result.get("ok"):
        return ensure_result

    legacy_db = legacy_module("db")
    cfg = db_config()
    tid = ensure_result["tenant_id"]
    clean_name = name.strip()
    clean_id = trivago_id.strip()
    clean_slug = trivago_slug.strip()
    clean_star = star_rating if star_rating and 1 <= star_rating <= 5 else None

    if not clean_name:
        return {"ok": False, "tenant_id": tid, "error": "Hotel name is required"}

    try:
        conn = legacy_db.get_conn(cfg)
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO hotels (
                tenant_id, name, city, country, star_rating,
                trivago_id, trivago_slug, is_own_property, active
            )
            VALUES (%s, %s, 'Ankara', 'TR', %s, %s, %s, FALSE, TRUE)
            ON CONFLICT (tenant_id, name) DO UPDATE
                SET star_rating=EXCLUDED.star_rating,
                    trivago_id=EXCLUDED.trivago_id,
                    trivago_slug=EXCLUDED.trivago_slug,
                    active=TRUE
            RETURNING id
            """,
            (tid, clean_name, clean_star, clean_id, clean_slug),
        )
        hotel_id = cur.fetchone()[0]
        conn.commit()
        cur.close()
        conn.close()
        return {"ok": True, "tenant_id": tid, "hotel_id": hotel_id}
    except Exception as exc:
        return {"ok": False, "tenant_id": tid, "error": str(exc)}


def set_hotel_active(hotel_id: int, active: bool, tenant_id: int | None = None) -> dict:
    ensure_result = ensure_ankara_catalog(tenant_id)
    if not ensure_result.get("ok"):
        return ensure_result

    legacy_db = legacy_module("db")
    cfg = db_config()
    tid = ensure_result["tenant_id"]

    try:
        conn = legacy_db.get_conn(cfg)
        cur = conn.cursor()
        cur.execute(
            """
            UPDATE hotels
               SET active=%s
             WHERE tenant_id=%s AND id=%s AND is_own_property=FALSE
             RETURNING id
            """,
            (active, tid, hotel_id),
        )
        row = cur.fetchone()
        if not row:
            raise RuntimeError("Hotel could not be updated")
        if not active:
            cur.execute(
                "DELETE FROM competitor_sets WHERE tenant_id=%s AND competitor_id=%s",
                (tid, hotel_id),
            )
        conn.commit()
        cur.close()
        conn.close()
        return {"ok": True, "tenant_id": tid, "hotel_id": row[0], "active": active}
    except Exception as exc:
        return {"ok": False, "tenant_id": tid, "error": str(exc)}


def selected_hotel_defs(tenant_id: int | None = None) -> list[dict]:
    ensure_ankara_catalog(tenant_id)
    legacy_db = legacy_module("db")
    cfg = db_config()
    tid = tenant_id or settings.default_tenant_id
    try:
        conn = legacy_db.get_conn(cfg)
        cur = conn.cursor()
        cur.execute(
            """
            WITH own AS (
                SELECT id FROM hotels
                 WHERE tenant_id=%s AND is_own_property=TRUE
                 ORDER BY id
                 LIMIT 1
            )
            SELECT h.name, h.trivago_id, h.trivago_slug, h.is_own_property
              FROM hotels h
             WHERE h.tenant_id=%s
               AND h.active=TRUE
               AND NULLIF(h.trivago_id, '') IS NOT NULL
               AND NULLIF(h.trivago_slug, '') IS NOT NULL
               AND (
                    h.is_own_property=TRUE
                    OR EXISTS (
                        SELECT 1 FROM competitor_sets cs, own
                         WHERE cs.tenant_id=h.tenant_id
                           AND cs.own_hotel_id=own.id
                           AND cs.competitor_id=h.id
                    )
               )
             ORDER BY h.is_own_property DESC, h.name
            """,
            (tid, tid),
        )
        rows = [
            {"name": row[0], "id": row[1], "slug": row[2], "our_hotel": bool(row[3])}
            for row in cur.fetchall()
        ]
        cur.close()
        conn.close()
        return rows or default_hotels()
    except Exception:
        return default_hotels()
