# ============================================================
#  Trivago Revenue Intelligence — Database Layer
#  PostgreSQL / psycopg2
# ============================================================

import os
import json
import datetime

try:
    import psycopg2
    import psycopg2.extras
    PSYCOPG2_OK = True
except ImportError:
    PSYCOPG2_OK = False

# ── CONFIG ───────────────────────────────────────────────────

DB_CONFIG_FILE = "db_config.json"

DB_DEFAULTS = {
    "host":      "localhost",
    "port":      5432,
    "dbname":    "trivago_bot",
    "user":      "postgres",
    "password":  "",
    "enabled":   False,
    "tenant_id": 1,
}

def load_db_config(app_path: str) -> dict:
    path = os.path.join(app_path, DB_CONFIG_FILE)
    cfg  = dict(DB_DEFAULTS)
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                cfg.update(json.load(f))
        except Exception:
            pass
    return cfg

def save_db_config(app_path: str, cfg: dict):
    path = os.path.join(app_path, DB_CONFIG_FILE)
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception:
        pass

# ── CONNECTION ───────────────────────────────────────────────

def get_conn(cfg: dict):
    if not PSYCOPG2_OK:
        raise RuntimeError("psycopg2 yüklü değil → pip install psycopg2-binary")
    return psycopg2.connect(
        host=cfg.get("host", "localhost"),
        port=int(cfg.get("port", 5432)),
        dbname=cfg.get("dbname", "trivago_bot"),
        user=cfg.get("user", "postgres"),
        password=cfg.get("password", ""),
        connect_timeout=10,
    )

def test_connection(cfg: dict) -> "str | None":
    try:
        conn = get_conn(cfg)
        conn.close()
        return None
    except Exception as e:
        return str(e)

# ── SCHEMA INIT ──────────────────────────────────────────────

def migrate_to_slots(cfg: dict) -> "tuple[int, int]":
    """
    Eski price_snapshots kayıtlarını 3 saatlik slot modeline göre temizler.
    Her (hotel_id, date_of_stay, gün, slot) grubu içinde yalnızca
    en son scraped_at kaydını bırakır; fazlalıkları siler.
    Ayrıca scrape_sessions.source'u 'slot_XX' formatına günceller.

    Döner: (silinen_snapshot_sayisi, güncellenen_session_sayisi)
    """
    try:
        conn = get_conn(cfg)
        cur  = conn.cursor()

        # 1. Her (hotel_id, date_of_stay, gün, 3h-slot) için
        #    en son kaydı dışındakileri sil
        cur.execute("""
            DELETE FROM price_snapshots
            WHERE id IN (
                SELECT id FROM (
                    SELECT id,
                           ROW_NUMBER() OVER (
                               PARTITION BY
                                   hotel_id,
                                   date_of_stay,
                                   DATE(scraped_at),
                                   (EXTRACT(HOUR FROM scraped_at)::int / 3)
                               ORDER BY scraped_at DESC
                           ) AS rn
                    FROM price_snapshots
                ) t
                WHERE rn > 1
            )
        """)
        deleted = cur.rowcount

        # 2. Session source'larını slot formatına dönüştür
        cur.execute("""
            UPDATE scrape_sessions
               SET source = 'slot_' || LPAD(
                               ((EXTRACT(HOUR FROM started_at)::int / 3 * 3))::text,
                               2, '0')
             WHERE source NOT LIKE 'slot_%'
               AND source != 'future_scan'
        """)
        updated = cur.rowcount

        conn.commit()
        cur.close()
        conn.close()
        return deleted, updated
    except Exception as e:
        raise RuntimeError(str(e))


def init_db(cfg: dict, app_path: str) -> "str | None":
    """schema.sql dosyasını okuyup çalıştırır."""
    schema_path = os.path.join(app_path, "schema.sql")
    if not os.path.exists(schema_path):
        return "schema.sql bulunamadı."
    try:
        with open(schema_path, encoding="utf-8") as f:
            sql = f.read()
        conn = get_conn(cfg)
        cur  = conn.cursor()
        cur.execute(sql)
        conn.commit()
        cur.close()
        conn.close()
        return None
    except Exception as e:
        return str(e)

# ── SEED HOTELS ──────────────────────────────────────────────

def seed_hotels(cfg: dict, hotel_defs: list, tenant_id: int = 1) -> "str | None":
    """HOTEL_DEFS'ten hotels ve competitor_sets tablolarını doldurur."""
    try:
        conn = get_conn(cfg)
        cur  = conn.cursor()

        own_hotel_id = None
        comp_ids     = []

        for h in hotel_defs:
            cur.execute("""
                INSERT INTO hotels (tenant_id, name, trivago_id, trivago_slug, is_own_property)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (tenant_id, name) DO UPDATE
                    SET trivago_id=EXCLUDED.trivago_id,
                        trivago_slug=EXCLUDED.trivago_slug,
                        is_own_property=EXCLUDED.is_own_property
                RETURNING id
            """, (tenant_id, h["name"], h.get("id", ""),
                  h.get("slug", ""), h.get("our_hotel", False)))
            hid = cur.fetchone()[0]
            if h.get("our_hotel"):
                own_hotel_id = hid
            else:
                comp_ids.append(hid)

        # competitor_sets bağlantıları
        if own_hotel_id:
            for cid in comp_ids:
                cur.execute("""
                    INSERT INTO competitor_sets (tenant_id, own_hotel_id, competitor_id)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (own_hotel_id, competitor_id) DO NOTHING
                """, (tenant_id, own_hotel_id, cid))

        conn.commit()
        cur.close()
        conn.close()
        return None
    except Exception as e:
        return str(e)

# ── TENANT ───────────────────────────────────────────────────

def get_own_hotel_id(cfg: dict, tenant_id: int = 1) -> "int | None":
    try:
        conn = get_conn(cfg)
        cur  = conn.cursor()
        cur.execute("""
            SELECT id FROM hotels
             WHERE tenant_id = %s AND is_own_property = TRUE
             LIMIT 1
        """, (tenant_id,))
        row = cur.fetchone()
        cur.close(); conn.close()
        return row[0] if row else None
    except Exception:
        return None

def get_hotel_id_by_name(cfg: dict, name: str, tenant_id: int = 1) -> "int | None":
    try:
        conn = get_conn(cfg)
        cur  = conn.cursor()
        cur.execute("SELECT id FROM hotels WHERE tenant_id=%s AND name=%s", (tenant_id, name))
        row = cur.fetchone()
        cur.close(); conn.close()
        return row[0] if row else None
    except Exception:
        return None

# ── SCRAPE SESSION ───────────────────────────────────────────

def get_slot_hour() -> int:
    """Günü 8 dilime bölen mevcut slot saatini döner (0, 3, 6, 9, 12, 15, 18, 21)."""
    return (datetime.datetime.now().hour // 3) * 3


def get_or_create_slot_session(cfg: dict, tenant_id: int,
                                triggered_by: str = "manual") -> "int | None":
    """
    Mevcut 3 saatlik slot için bugünkü session'ı bulur ya da yeni oluşturur.
    source formatı: 'slot_00', 'slot_03', ... 'slot_21'
    """
    today     = datetime.date.today()
    slot_hour = get_slot_hour()
    source    = f"slot_{slot_hour:02d}"
    try:
        conn = get_conn(cfg)
        cur  = conn.cursor()
        cur.execute("""
            SELECT id FROM scrape_sessions
             WHERE tenant_id    = %s
               AND source       = %s
               AND DATE(started_at) = %s
             ORDER BY started_at DESC
             LIMIT 1
        """, (tenant_id, source, today))
        row = cur.fetchone()
        if row:
            sid = row[0]
            # Status'u tekrar 'running' yap (yeni çekim başladığını göster)
            cur.execute("UPDATE scrape_sessions SET status='running' WHERE id=%s", (sid,))
            conn.commit(); cur.close(); conn.close()
            return sid
        # Yeni session oluştur
        cur.execute("""
            INSERT INTO scrape_sessions (tenant_id, source, triggered_by, status)
            VALUES (%s, %s, %s, 'running') RETURNING id
        """, (tenant_id, source, triggered_by))
        sid = cur.fetchone()[0]
        conn.commit(); cur.close(); conn.close()
        return sid
    except Exception:
        return None


def open_session(cfg: dict, tenant_id: int, source: str = "trivago",
                 triggered_by: str = "manual") -> "int | None":
    try:
        conn = get_conn(cfg)
        cur  = conn.cursor()
        cur.execute("""
            INSERT INTO scrape_sessions (tenant_id, source, triggered_by, status)
            VALUES (%s, %s, %s, 'running') RETURNING id
        """, (tenant_id, source, triggered_by))
        sid = cur.fetchone()[0]
        conn.commit(); cur.close(); conn.close()
        return sid
    except Exception:
        return None

def close_session(cfg: dict, session_id: int, status: str = "success",
                  error: str = None, hotels_scraped: int = 0, error_count: int = 0):
    try:
        conn = get_conn(cfg)
        cur  = conn.cursor()
        cur.execute("""
            UPDATE scrape_sessions
               SET finished_at=NOW(), status=%s, error_message=%s,
                   hotels_scraped=%s, error_count=%s
             WHERE id=%s
        """, (status, error, hotels_scraped, error_count, session_id))
        conn.commit(); cur.close(); conn.close()
    except Exception:
        pass

# ── PRICE SNAPSHOTS ──────────────────────────────────────────

def ensure_scrape_status_column(cfg: dict):
    """Idempotent migration: price_snapshots'a scrape_status kolonu ekler."""
    try:
        conn = get_conn(cfg)
        cur  = conn.cursor()
        cur.execute("""
            ALTER TABLE price_snapshots
            ADD COLUMN IF NOT EXISTS scrape_status TEXT DEFAULT 'OK'
        """)
        conn.commit(); cur.close(); conn.close()
    except Exception:
        pass


def insert_price(cfg: dict, session_id: int, hotel_id: int,
                 date_of_stay: datetime.date, price: "float | None",
                 raw_text: str, availability: str,
                 currency: str = "TRY", is_valid: bool = True,
                 scrape_status: str = "OK"):
    """
    Aynı (session_id, hotel_id, date_of_stay) için kayıt varsa günceller,
    yoksa yeni satır ekler. Slot tabanlı zaman dilimleri için upsert.
    """
    raw = raw_text[:60] if raw_text else None
    try:
        conn = get_conn(cfg)
        cur  = conn.cursor()
        # Önce güncellemeyi dene
        cur.execute("""
            UPDATE price_snapshots
               SET price=%s, raw_text=%s, availability=%s,
                   scraped_at=NOW(), is_valid=%s, scrape_status=%s
             WHERE session_id=%s AND hotel_id=%s AND date_of_stay=%s
        """, (price, raw, availability, is_valid, scrape_status,
              session_id, hotel_id, date_of_stay))
        if cur.rowcount == 0:
            # Kayıt yoksa ekle
            cur.execute("""
                INSERT INTO price_snapshots
                    (session_id, hotel_id, date_of_stay, price, currency,
                     availability, raw_text, is_valid, scrape_status)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """, (session_id, hotel_id, date_of_stay, price, currency,
                  raw, availability, is_valid, scrape_status))
        conn.commit(); cur.close(); conn.close()
    except Exception:
        pass

def is_duplicate(cfg: dict, session_id: int, hotel_id: int,
                 date_of_stay: datetime.date) -> bool:
    try:
        conn = get_conn(cfg)
        cur  = conn.cursor()
        cur.execute("""
            SELECT 1 FROM price_snapshots
             WHERE session_id=%s AND hotel_id=%s AND date_of_stay=%s
             LIMIT 1
        """, (session_id, hotel_id, date_of_stay))
        found = cur.fetchone() is not None
        cur.close(); conn.close()
        return found
    except Exception:
        return False

# ── RECOMMENDATIONS ──────────────────────────────────────────

def save_recommendation(cfg: dict, session_id: int, hotel_id: int,
                        date_of_stay: datetime.date, rec: dict,
                        tenant_id: int = 1):
    try:
        conn = get_conn(cfg)
        cur  = conn.cursor()
        cur.execute("""
            INSERT INTO price_recommendations
                (tenant_id, hotel_id, session_id, date_of_stay,
                 recommended_price, current_price, market_avg,
                 market_min, market_max, position_pct,
                 occupancy_pct, confidence, strategy, factors, warnings)
            VALUES (%s,%s,%s,%s, %s,%s,%s, %s,%s,%s, %s,%s,%s,%s,%s)
        """, (
            tenant_id, hotel_id, session_id, date_of_stay,
            rec.get("recommended_price"), rec.get("current_price"),
            rec.get("market_avg"), rec.get("market_min"), rec.get("market_max"),
            rec.get("position_pct"), rec.get("occupancy_pct"),
            rec.get("confidence"), rec.get("strategy"),
            json.dumps(rec.get("factors", []), ensure_ascii=False),
            json.dumps(rec.get("warnings", []), ensure_ascii=False),
        ))
        conn.commit(); cur.close(); conn.close()
    except Exception:
        pass

# ── ALERTS ───────────────────────────────────────────────────

def save_alerts(cfg: dict, alert_list: list):
    if not alert_list:
        return
    try:
        conn = get_conn(cfg)
        cur  = conn.cursor()
        for a in alert_list:
            cur.execute("""
                INSERT INTO alerts
                    (tenant_id, hotel_id, alert_type, date_of_stay,
                     old_price, new_price, change_pct, message, severity)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """, (
                a.get("tenant_id", 1), a.get("hotel_id"),
                a["alert_type"], a.get("date_of_stay"),
                a.get("old_price"), a.get("new_price"),
                a.get("change_pct"), a["message"],
                a.get("severity", "warning"),
            ))
        conn.commit(); cur.close(); conn.close()
    except Exception:
        pass

def get_unread_alerts(cfg: dict, tenant_id: int = 1, limit: int = 50) -> list:
    try:
        conn = get_conn(cfg)
        cur  = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        cur.execute("""
            SELECT a.*, h.name AS hotel_name
              FROM alerts a
              LEFT JOIN hotels h ON h.id = a.hotel_id
             WHERE a.tenant_id=%s
             ORDER BY a.created_at DESC
             LIMIT %s
        """, (tenant_id, limit))
        rows = [dict(r) for r in cur.fetchall()]
        cur.close(); conn.close()
        return rows
    except Exception:
        return []

def mark_alerts_read(cfg: dict, tenant_id: int = 1):
    try:
        conn = get_conn(cfg)
        cur  = conn.cursor()
        cur.execute("UPDATE alerts SET is_read=TRUE WHERE tenant_id=%s AND is_read=FALSE",
                    (tenant_id,))
        conn.commit(); cur.close(); conn.close()
    except Exception:
        pass

def delete_alert(cfg: dict, alert_id: int):
    """Tek bir uyarıyı kalıcı olarak siler."""
    try:
        conn = get_conn(cfg)
        cur  = conn.cursor()
        cur.execute("DELETE FROM alerts WHERE id=%s", (alert_id,))
        conn.commit(); cur.close(); conn.close()
    except Exception:
        pass

def delete_all_alerts(cfg: dict, tenant_id: int = 1):
    """Tenant'a ait tüm uyarıları kalıcı olarak siler."""
    try:
        conn = get_conn(cfg)
        cur  = conn.cursor()
        cur.execute("DELETE FROM alerts WHERE tenant_id=%s", (tenant_id,))
        conn.commit(); cur.close(); conn.close()
    except Exception:
        pass

def unread_alert_count(cfg: dict, tenant_id: int = 1) -> int:
    try:
        conn = get_conn(cfg)
        cur  = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM alerts WHERE tenant_id=%s AND is_read=FALSE",
                    (tenant_id,))
        n = cur.fetchone()[0]
        cur.close(); conn.close()
        return n
    except Exception:
        return 0

# ── PRICE HISTORY (for alerts comparison) ────────────────────

def get_last_price(cfg: dict, hotel_id: int, date_of_stay: datetime.date,
                   exclude_session: int = None) -> "float | None":
    """Verilen otel ve tarih için en son geçerli fiyatı döner (mevcut oturum hariç)."""
    try:
        conn = get_conn(cfg)
        cur  = conn.cursor()
        sql  = """
            SELECT price FROM price_snapshots
             WHERE hotel_id=%s AND date_of_stay=%s AND is_valid=TRUE
        """
        params = [hotel_id, date_of_stay]
        if exclude_session:
            sql    += " AND session_id != %s"
            params.append(exclude_session)
        sql += " ORDER BY scraped_at DESC LIMIT 1"
        cur.execute(sql, params)
        row = cur.fetchone()
        cur.close(); conn.close()
        return float(row[0]) if row and row[0] else None
    except Exception:
        return None

# ── FUTURE PRICES ─────────────────────────────────────────────

def save_future_prices(cfg: dict, tenant_id: int,
                       check_date: "datetime.date",
                       prices_dict: dict, avail_dict: dict) -> "str | None":
    """
    Bir konaklama tarihi için tüm otellerin fiyatlarını price_snapshots'a kaydeder.
    prices_dict : {hotel_name: fiyat_str_veya_none}
    avail_dict  : {hotel_name: "OK"/"SOLD_OUT"/"LOW_AVAIL"/"ERROR"}
    """
    import re
    AVAIL_MAP = {
        "OK": "available", "SOLD_OUT": "sold_out",
        "LOW_AVAIL": "low", "ERROR": "error",
    }
    session_id = open_session(cfg, tenant_id,
                              source="future_scan", triggered_by="auto")
    if not session_id:
        return "Session açılamadı"
    saved = 0
    try:
        for name, price_raw in prices_dict.items():
            hotel_id = get_hotel_id_by_name(cfg, name, tenant_id)
            if not hotel_id:
                continue
            p = None
            raw_s = str(price_raw) if price_raw else ""
            if raw_s and raw_s not in ("HATA", "Müsait değil", "—", "SOLD_OUT", ""):
                try:
                    p = float(re.sub(r"[^\d]", "", raw_s) or 0) or None
                except Exception:
                    pass
            status = avail_dict.get(name, "OK")
            avail  = AVAIL_MAP.get(status, "available")
            valid  = bool(p) or status in ("SOLD_OUT", "LOW_AVAIL")
            insert_price(cfg, session_id, hotel_id, check_date,
                         p, raw_s[:60], avail, "TRY", valid,
                         scrape_status=status)
            saved += 1
        close_session(cfg, session_id, "success", hotels_scraped=saved)
        return None
    except Exception as e:
        close_session(cfg, session_id, "error", error=str(e))
        return str(e)


def get_future_prices(cfg: dict, tenant_id: int,
                      start_date: "datetime.date",
                      end_date: "datetime.date") -> dict:
    """
    Tarih aralığı için her (otel, tarih) çiftinin en son fiyatını döner.
    {date_str: {hotel_name: price_int | "DOLU"}}
    """
    try:
        conn = get_conn(cfg)
        cur  = conn.cursor()
        cur.execute("""
            SELECT DISTINCT ON (p.hotel_id, p.date_of_stay)
                   h.name, p.date_of_stay, p.price, p.availability
              FROM price_snapshots p
              JOIN hotels h ON h.id = p.hotel_id
             WHERE h.tenant_id    = %s
               AND p.date_of_stay BETWEEN %s AND %s
               AND p.is_valid     = TRUE
             ORDER BY p.hotel_id, p.date_of_stay, p.scraped_at DESC
        """, (tenant_id, start_date, end_date))
        rows = cur.fetchall()
        cur.close(); conn.close()
        result: dict = {}
        for name, dos, price, avail in rows:
            ds = str(dos)
            result.setdefault(ds, {})
            if price:
                result[ds][name] = int(price)
            elif avail == "sold_out":
                result[ds][name] = "DOLU"
        return result
    except Exception:
        return {}


def get_future_price_history(cfg: dict, tenant_id: int,
                             hotel_name: str,
                             check_date: "datetime.date") -> list:
    """
    Belirli otel + tarih kombinasyonu için tüm scrape geçmişini döner.
    [{scraped_at, price, availability}]
    """
    try:
        conn = get_conn(cfg)
        cur  = conn.cursor()
        cur.execute("""
            SELECT p.scraped_at, p.price, p.availability
              FROM price_snapshots p
              JOIN hotels h ON h.id = p.hotel_id
             WHERE h.tenant_id    = %s
               AND h.name         = %s
               AND p.date_of_stay = %s
               AND p.is_valid     = TRUE
             ORDER BY p.scraped_at DESC
        """, (tenant_id, hotel_name, check_date))
        rows = cur.fetchall()
        cur.close(); conn.close()
        return [
            {
                "scraped_at":   str(r[0]),
                "price":        int(r[1]) if r[1] else None,
                "availability": r[2],
            }
            for r in rows
        ]
    except Exception:
        return []


# ── DAILY SNAPSHOT (Booking Pace) ─────────────────────────────

def save_snapshot(cfg, tenant_id, snapshot_date, check_date,
                  otb_rooms, total_rooms=119, otb_revenue=0.0, source="manual",
                  adr=None, occ_pct=None):
    """Tek snapshot ekle/güncelle (UPSERT)."""
    if adr is None:
        adr = round(otb_revenue / otb_rooms, 2) if otb_rooms > 0 else 0
    if occ_pct is None:
        occ_pct = round(otb_rooms / total_rooms * 100, 2) if total_rooms else 0
    try:
        conn = get_conn(cfg)
        cur  = conn.cursor()
        # occ_pct sütunu yoksa önce ekle
        cur.execute("""
            ALTER TABLE daily_snapshot
            ADD COLUMN IF NOT EXISTS occ_pct NUMERIC(5,2) DEFAULT 0
        """)
        cur.execute("""
            INSERT INTO daily_snapshot
                (tenant_id, snapshot_date, check_date, otb_rooms,
                 total_rooms, otb_revenue, adr, source, occ_pct)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT (tenant_id, snapshot_date, check_date)
            DO UPDATE SET
                otb_rooms   = EXCLUDED.otb_rooms,
                total_rooms = EXCLUDED.total_rooms,
                otb_revenue = EXCLUDED.otb_revenue,
                adr         = EXCLUDED.adr,
                occ_pct     = EXCLUDED.occ_pct,
                source      = EXCLUDED.source
        """, (tenant_id, snapshot_date, check_date,
              otb_rooms, total_rooms, otb_revenue, adr, source, occ_pct))
        conn.commit(); cur.close(); conn.close()
        return None
    except Exception as e:
        return str(e)

def save_bulk_snapshot(cfg, tenant_id, snapshot_date, data_list):
    """
    Toplu snapshot kayıt.
    data_list: [{"check_date": date, "otb_rooms": int, "otb_revenue": float,
                 "adr": float, "occ_pct": float}, ...]
    Döner: (saved, errors)
    """
    saved = errors = 0
    for d in data_list:
        err = save_snapshot(
            cfg, tenant_id, snapshot_date,
            d["check_date"], d["otb_rooms"],
            d.get("total_rooms", 119),
            d.get("otb_revenue", 0.0),
            d.get("source", "manual"),
            d.get("adr", None),
            d.get("occ_pct", None))
        if err:
            errors += 1
        else:
            saved += 1
    return saved, errors

def get_snapshots_for_date(cfg, tenant_id, check_date, days_back=30):
    """
    Belirli konaklama tarihi için son N günün snapshot'larını getir.
    Döner: [{"snapshot_date": str, "otb_rooms": int, "adr": float, "occupancy_pct": float}, ...]
    """
    try:
        conn = get_conn(cfg)
        cur  = conn.cursor()
        since = check_date - datetime.timedelta(days=days_back)
        cur.execute("""
            SELECT snapshot_date, otb_rooms, total_rooms, adr,
                   COALESCE(occ_pct, 0)
              FROM daily_snapshot
             WHERE tenant_id    = %s
               AND check_date   = %s
               AND snapshot_date >= %s
             ORDER BY snapshot_date ASC
        """, (tenant_id, check_date, since))
        rows = cur.fetchall()
        cur.close(); conn.close()
        return [
            {
                "snapshot_date":  str(r[0]),
                "otb_rooms":      int(r[1]),
                "total_rooms":    int(r[2]),
                "adr":            float(r[3]) if r[3] else 0.0,
                "occupancy_pct":  float(r[4]) if r[4] else round(r[1] / r[2] * 100, 1) if r[2] else 0.0,
            }
            for r in rows
        ]
    except Exception:
        return []

def get_pickup(cfg, tenant_id, check_date, days_back=1):
    """
    Pickup hesapla: bugün ile days_back gün öncesi arasındaki OTB farkı.
    Döner: {"otb_today": int, "otb_prev": int, "pickup": int, "pickup_pct": float}
    """
    today = datetime.date.today()
    prev  = today - datetime.timedelta(days=days_back)
    try:
        conn = get_conn(cfg)
        cur  = conn.cursor()
        cur.execute("""
            SELECT snapshot_date, otb_rooms
              FROM daily_snapshot
             WHERE tenant_id  = %s
               AND check_date = %s
               AND snapshot_date IN (%s, %s)
             ORDER BY snapshot_date DESC
        """, (tenant_id, check_date, today, prev))
        rows = {str(r[0]): int(r[1]) for r in cur.fetchall()}
        cur.close(); conn.close()
        otb_today = rows.get(str(today), 0)
        otb_prev  = rows.get(str(prev),  0)
        pickup    = otb_today - otb_prev
        pickup_pct = round(pickup / otb_prev * 100, 1) if otb_prev > 0 else 0.0
        return {"otb_today": otb_today, "otb_prev": otb_prev,
                "pickup": pickup, "pickup_pct": pickup_pct}
    except Exception:
        return {"otb_today": 0, "otb_prev": 0, "pickup": 0, "pickup_pct": 0.0}

def get_anemon_price_range(cfg, tenant_id, start_date, end_date,
                           hotel_name="Anemon Kent Ankara") -> dict:
    """
    Tarih aralığındaki her gün için Anemon'un en son bilinen fiyatını döner.
    Anemon o gün DOLU olsa bile önceki scrape'ten fiyat alır.
    Döner: {date_str: int}  — fiyat bulunamazsa anahtar yok
    """
    try:
        conn = get_conn(cfg)
        cur  = conn.cursor()
        cur.execute("""
            SELECT DISTINCT ON (p.date_of_stay)
                   p.date_of_stay, p.price
              FROM price_snapshots p
              JOIN hotels h ON h.id = p.hotel_id
             WHERE h.tenant_id    = %s
               AND h.name         = %s
               AND p.date_of_stay BETWEEN %s AND %s
               AND p.price        IS NOT NULL
               AND p.is_valid     = TRUE
             ORDER BY p.date_of_stay, p.scraped_at DESC
        """, (tenant_id, hotel_name, start_date, end_date))
        rows = cur.fetchall()
        cur.close(); conn.close()
        return {str(r[0]): int(r[1]) for r in rows}
    except Exception:
        return {}


def get_occ_for_range(cfg, tenant_id, start_date, end_date):
    """
    start_date ile end_date arasındaki her check_date için
    en son snapshot'tan doluluk/OTB bilgisi döner.
    Döner: {date_str: {"otb_rooms": int, "occ_pct": float, "adr": float}}
    """
    try:
        conn = get_conn(cfg)
        cur  = conn.cursor()
        cur.execute("""
            SELECT DISTINCT ON (check_date)
                   check_date, otb_rooms, COALESCE(occ_pct, 0), adr
              FROM daily_snapshot
             WHERE tenant_id  = %s
               AND check_date BETWEEN %s AND %s
             ORDER BY check_date, snapshot_date DESC
        """, (tenant_id, start_date, end_date))
        rows = cur.fetchall()
        cur.close(); conn.close()
        return {
            str(r[0]): {
                "otb_rooms": int(r[1]),
                "occ_pct":   float(r[2]),
                "adr":       float(r[3]) if r[3] else 0.0,
            }
            for r in rows
        }
    except Exception:
        return {}

def get_pickup_summary(cfg, tenant_id, start_date, end_date):
    """
    Tarih aralığı için pickup özeti.
    Döner: [{"check_date": str, "otb": int, "pickup_1d": int, "pickup_7d": int, "occupancy_pct": float}, ...]
    """
    today = datetime.date.today()
    try:
        conn = get_conn(cfg)
        cur  = conn.cursor()
        cur.execute("""
            WITH latest AS (
                SELECT DISTINCT ON (check_date)
                       check_date, otb_rooms, total_rooms, adr, COALESCE(occ_pct, 0) AS occ_pct
                  FROM daily_snapshot
                 WHERE tenant_id    = %s
                   AND check_date   BETWEEN %s AND %s
                   AND snapshot_date = %s
                 ORDER BY check_date, snapshot_date DESC
            ),
            prev1 AS (
                SELECT DISTINCT ON (check_date)
                       check_date, otb_rooms AS otb_1d
                  FROM daily_snapshot
                 WHERE tenant_id    = %s
                   AND check_date   BETWEEN %s AND %s
                   AND snapshot_date = %s - INTERVAL '1 day'
                 ORDER BY check_date, snapshot_date DESC
            ),
            prev7 AS (
                SELECT DISTINCT ON (check_date)
                       check_date, otb_rooms AS otb_7d
                  FROM daily_snapshot
                 WHERE tenant_id    = %s
                   AND check_date   BETWEEN %s AND %s
                   AND snapshot_date = %s - INTERVAL '7 days'
                 ORDER BY check_date, snapshot_date DESC
            )
            SELECT l.check_date,
                   l.otb_rooms,
                   l.total_rooms,
                   l.adr,
                   l.occ_pct,
                   COALESCE(l.otb_rooms - p1.otb_1d, 0) AS pickup_1d,
                   COALESCE(l.otb_rooms - p7.otb_7d, 0) AS pickup_7d
              FROM latest l
              LEFT JOIN prev1 p1 ON p1.check_date = l.check_date
              LEFT JOIN prev7 p7 ON p7.check_date = l.check_date
             ORDER BY l.check_date
        """, (tenant_id, start_date, end_date, today,
              tenant_id, start_date, end_date, today,
              tenant_id, start_date, end_date, today))
        rows = cur.fetchall()
        cur.close(); conn.close()
        return [
            {
                "check_date":    str(r[0]),
                "otb":           int(r[1]),
                "total_rooms":   int(r[2]),
                "adr":           float(r[3]) if r[3] else 0.0,
                "pickup_1d":     int(r[5]),
                "pickup_7d":     int(r[6]),
                "occupancy_pct": float(r[4]) if r[4] else round(r[1] / r[2] * 100, 1) if r[2] else 0.0,
            }
            for r in rows
        ]
    except Exception:
        return []
