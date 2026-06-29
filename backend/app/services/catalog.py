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
    {"name": "Anemon Kent Ankara", "star_rating": 4},
    {"name": "Holiday Inn Ankara Cukurambar", "star_rating": 5},
    {"name": "Downtown Ankara Hotel", "star_rating": 5},
    {"name": "Radisson Blu Hotel Ankara", "star_rating": 4},
    {"name": "Occidental Ankara", "star_rating": 4},
    {"name": "Holiday Inn Kavaklıdere", "star_rating": 4},
    {"name": "Demora Hotel Ankara", "star_rating": 4},
    {"name": "The Wings / Neva Palas", "star_rating": 4},
    {"name": "Mercure Kızılay", "star_rating": 4},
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

HOTEL_NAME_ALIASES = {
    "Anemon Ankara": "Anemon Kent Ankara",
    "Holiday Inn Ankara Kavaklidere": "Holiday Inn Kavaklıdere",
    "Mercure Ankara Kizilay": "Mercure Kızılay",
    "The Wings Hotels Neva Palas": "The Wings / Neva Palas",
}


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
        name = HOTEL_NAME_ALIASES.get(hotel["name"], hotel["name"])
        rows[name.casefold()] = {
            "name": name,
            "city": "Ankara",
            "country": "TR",
            "star_rating": hotel.get("star_rating"),
            "trivago_id": hotel.get("trivago_id", ""),
            "trivago_slug": hotel.get("trivago_slug", ""),
            "is_own_property": False,
        }

    for hotel in default_hotels():
        name = HOTEL_NAME_ALIASES.get(hotel["name"], hotel["name"])
        key = name.casefold()
        rows[key] = {
            **rows.get(key, {}),
            "name": name,
            "city": "Ankara",
            "country": "TR",
            "star_rating": rows.get(key, {}).get("star_rating"),
            "trivago_id": hotel.get("id", ""),
            "trivago_slug": hotel.get("slug", ""),
            "is_own_property": bool(hotel.get("our_hotel")),
        }
    return sorted(rows.values(), key=lambda item: (not item["is_own_property"], item["name"].casefold()))


def _merge_hotel_record(cur, tenant_id: int, duplicate_name: str, canonical_name: str) -> bool:
    cur.execute(
        """
        SELECT id, trivago_id, trivago_slug, star_rating, quality_score,
               is_own_property, active
          FROM hotels
         WHERE tenant_id=%s AND name=%s
        """,
        (tenant_id, canonical_name),
    )
    canonical = cur.fetchone()
    cur.execute(
        """
        SELECT id, trivago_id, trivago_slug, star_rating, quality_score,
               is_own_property, active
          FROM hotels
         WHERE tenant_id=%s AND name=%s
        """,
        (tenant_id, duplicate_name),
    )
    duplicate = cur.fetchone()
    if not canonical or not duplicate or canonical[0] == duplicate[0]:
        return False

    canonical_id = int(canonical[0])
    duplicate_id = int(duplicate[0])
    cur.execute(
        """
        UPDATE hotels
           SET trivago_id=COALESCE(NULLIF(trivago_id, ''), %s),
               trivago_slug=COALESCE(NULLIF(trivago_slug, ''), %s),
               star_rating=COALESCE(star_rating, %s),
               quality_score=COALESCE(quality_score, %s),
               is_own_property=is_own_property OR %s,
               active=active OR %s
         WHERE tenant_id=%s AND id=%s
        """,
        (
            duplicate[1],
            duplicate[2],
            duplicate[3],
            duplicate[4],
            bool(duplicate[5]),
            bool(duplicate[6]),
            tenant_id,
            canonical_id,
        ),
    )

    cur.execute(
        """
        SELECT own_hotel_id, competitor_id, weight
          FROM competitor_sets
         WHERE tenant_id=%s
           AND (own_hotel_id=%s OR competitor_id=%s)
        """,
        (tenant_id, duplicate_id, duplicate_id),
    )
    competitor_rows = cur.fetchall()
    for own_hotel_id, competitor_id, weight in competitor_rows:
        new_own_id = canonical_id if own_hotel_id == duplicate_id else own_hotel_id
        new_competitor_id = canonical_id if competitor_id == duplicate_id else competitor_id
        if new_own_id == new_competitor_id:
            continue
        cur.execute(
            """
            INSERT INTO competitor_sets (tenant_id, own_hotel_id, competitor_id, weight)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (own_hotel_id, competitor_id)
            DO UPDATE SET weight=GREATEST(competitor_sets.weight, EXCLUDED.weight)
            """,
            (tenant_id, new_own_id, new_competitor_id, weight),
        )
    cur.execute(
        """
        DELETE FROM competitor_sets
         WHERE tenant_id=%s
           AND (own_hotel_id=%s OR competitor_id=%s)
        """,
        (tenant_id, duplicate_id, duplicate_id),
    )

    for table in ("price_snapshots", "price_recommendations", "alerts"):
        cur.execute(
            f"UPDATE {table} SET hotel_id=%s WHERE hotel_id=%s",
            (canonical_id, duplicate_id),
        )
    cur.execute("DELETE FROM hotels WHERE tenant_id=%s AND id=%s", (tenant_id, duplicate_id))
    return True


def _merge_catalog_aliases(cur, tenant_id: int) -> int:
    return sum(
        _merge_hotel_record(cur, tenant_id, duplicate_name, canonical_name)
        for duplicate_name, canonical_name in HOTEL_NAME_ALIASES.items()
    )


def ensure_ankara_catalog(tenant_id: int | None = None) -> dict:
    legacy_db = legacy_module("db")
    cfg = db_config()
    tid = tenant_id or settings.default_tenant_id

    try:
        conn = legacy_db.get_conn(cfg)
        cur = conn.cursor()
        cur.execute(
            """
            ALTER TABLE hotels
            ADD COLUMN IF NOT EXISTS quality_score NUMERIC(4,1)
            CHECK (quality_score BETWEEN 1 AND 10)
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS hotel_catalog_exclusions (
                tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
                hotel_name TEXT NOT NULL,
                deleted_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                PRIMARY KEY (tenant_id, hotel_name)
            )
            """
        )
        cur.execute(
            "SELECT hotel_name FROM hotel_catalog_exclusions WHERE tenant_id=%s",
            (tid,),
        )
        excluded_names = {row[0].casefold() for row in cur.fetchall()}
        count = 0
        for hotel in _catalog_seed_rows():
            if hotel["name"].casefold() in excluded_names:
                continue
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
        cur.execute(
            """
            UPDATE hotels
               SET quality_score=LEAST(10, GREATEST(1, COALESCE(star_rating * 2, 5)))
             WHERE tenant_id=%s AND quality_score IS NULL
            """,
            (tid,),
        )
        merged_count = _merge_catalog_aliases(cur, tid)
        conn.commit()
        cur.close()
        conn.close()
        return {"ok": True, "tenant_id": tid, "count": count, "merged_count": merged_count}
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
            SELECT h.id, h.name, h.city, h.country, h.star_rating, h.quality_score,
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
            trivago_id = row[6] or ""
            trivago_slug = row[7] or ""
            items.append(
                {
                    "id": row[0],
                    "name": row[1],
                    "city": row[2],
                    "country": row[3],
                    "star_rating": row[4],
                    "quality_score": float(row[5]) if row[5] is not None else None,
                    "trivago_id": trivago_id,
                    "trivago_slug": trivago_slug,
                    "is_own_property": bool(row[8]),
                    "selected": bool(row[9]),
                    "active": bool(row[10]),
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
    quality_score: float | None,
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
    clean_quality = quality_score if quality_score and 1 <= quality_score <= 10 else None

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
                   quality_score=COALESCE(%s, quality_score),
                   trivago_id=%s,
                   trivago_slug=%s,
                   active=CASE WHEN is_own_property THEN TRUE ELSE %s END
             WHERE tenant_id=%s AND id=%s
             RETURNING id
            """,
            (clean_name, clean_star, clean_quality, clean_id, clean_slug, active, tid, hotel_id),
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
    quality_score: float | None = None,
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
    clean_quality = (
        quality_score
        if quality_score and 1 <= quality_score <= 10
        else float(clean_star * 2) if clean_star else 5.0
    )

    if not clean_name:
        return {"ok": False, "tenant_id": tid, "error": "Hotel name is required"}

    try:
        conn = legacy_db.get_conn(cfg)
        cur = conn.cursor()
        cur.execute(
            "DELETE FROM hotel_catalog_exclusions WHERE tenant_id=%s AND lower(hotel_name)=lower(%s)",
            (tid, clean_name),
        )
        cur.execute(
            """
            INSERT INTO hotels (
                tenant_id, name, city, country, star_rating, quality_score,
                trivago_id, trivago_slug, is_own_property, active
            )
            VALUES (%s, %s, 'Ankara', 'TR', %s, %s, %s, %s, FALSE, TRUE)
            ON CONFLICT (tenant_id, name) DO UPDATE
                SET star_rating=EXCLUDED.star_rating,
                    quality_score=EXCLUDED.quality_score,
                    trivago_id=EXCLUDED.trivago_id,
                    trivago_slug=EXCLUDED.trivago_slug,
                    active=TRUE
            RETURNING id
            """,
            (tid, clean_name, clean_star, clean_quality, clean_id, clean_slug),
        )
        hotel_id = cur.fetchone()[0]
        conn.commit()
        cur.close()
        conn.close()
        return {"ok": True, "tenant_id": tid, "hotel_id": hotel_id}
    except Exception as exc:
        return {"ok": False, "tenant_id": tid, "error": str(exc)}


def delete_hotel(hotel_id: int, tenant_id: int | None = None) -> dict:
    ensure_result = ensure_ankara_catalog(tenant_id)
    if not ensure_result.get("ok"):
        return ensure_result

    legacy_db = legacy_module("db")
    cfg = db_config()
    tid = ensure_result["tenant_id"]
    conn = None
    cur = None

    try:
        conn = legacy_db.get_conn(cfg)
        cur = conn.cursor()
        cur.execute(
            """
            SELECT name
              FROM hotels
             WHERE tenant_id=%s AND id=%s AND is_own_property=FALSE
             FOR UPDATE
            """,
            (tid, hotel_id),
        )
        row = cur.fetchone()
        if not row:
            raise RuntimeError("Hotel could not be deleted")

        hotel_name = row[0]
        cur.execute(
            """
            INSERT INTO hotel_catalog_exclusions (tenant_id, hotel_name)
            VALUES (%s, %s)
            ON CONFLICT (tenant_id, hotel_name)
            DO UPDATE SET deleted_at=NOW()
            """,
            (tid, hotel_name),
        )

        deleted_counts: dict[str, int] = {}
        cur.execute(
            "DELETE FROM competitor_sets WHERE tenant_id=%s AND (own_hotel_id=%s OR competitor_id=%s)",
            (tid, hotel_id, hotel_id),
        )
        deleted_counts["competitor_sets"] = cur.rowcount
        for table in ("price_snapshots", "price_recommendations", "alerts"):
            cur.execute(f"DELETE FROM {table} WHERE hotel_id=%s", (hotel_id,))
            deleted_counts[table] = cur.rowcount
        cur.execute(
            "DELETE FROM hotels WHERE tenant_id=%s AND id=%s AND is_own_property=FALSE",
            (tid, hotel_id),
        )
        if cur.rowcount != 1:
            raise RuntimeError("Hotel could not be deleted")

        conn.commit()
        cur.close()
        conn.close()
        return {
            "ok": True,
            "tenant_id": tid,
            "hotel_id": hotel_id,
            "hotel_name": hotel_name,
            "deleted": deleted_counts,
        }
    except Exception as exc:
        if conn:
            conn.rollback()
        if cur:
            cur.close()
        if conn:
            conn.close()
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
