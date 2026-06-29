# ============================================================
#  Trivago Revenue Intelligence — Analytics Engine
#  Piyasa analizi · Trend sorguları · CompSet tablosu
# ============================================================

import datetime
import re
import statistics

try:
    import psycopg2.extras
    PSYCOPG2_OK = True
except ImportError:
    PSYCOPG2_OK = False

import db


def quality_score(value=None, star_rating=None) -> float:
    """Return a bounded 1-10 competitive quality score."""
    try:
        score = float(value) if value is not None else float(star_rating or 0) * 2
    except (TypeError, ValueError):
        score = 5.0
    return min(10.0, max(1.0, score or 5.0))


def quality_adjusted_price(price, own_score, competitor_score) -> float:
    """Convert a competitor rate to the own hotel's comparable price level."""
    return float(price) * quality_score(own_score) / quality_score(competitor_score)


def quality_adjusted_benchmark(prices) -> float:
    """Use a robust center so one premium outlier cannot drive the recommendation."""
    return float(statistics.median(float(price) for price in prices))


def _price_from_text(value) -> "float | None":
    if not value:
        return None
    text = str(value)
    if not any(marker in text.upper() for marker in ("TL", "TRY", "₺")):
        return None
    try:
        price = float(re.sub(r"[^\d]", "", text) or 0)
        return price or None
    except Exception:
        return None

# ── LATEST SESSION ───────────────────────────────────────────

def _latest_session_id(cfg: dict, tenant_id: int) -> "int | None":
    try:
        conn = db.get_conn(cfg)
        cur  = conn.cursor()
        cur.execute("""
            SELECT id FROM scrape_sessions
             WHERE tenant_id=%s AND status='success'
             ORDER BY finished_at DESC LIMIT 1
        """, (tenant_id,))
        row = cur.fetchone()
        cur.close(); conn.close()
        return row[0] if row else None
    except Exception:
        return None

# ── COMPSET TABLE ─────────────────────────────────────────────

def compset_table(cfg: dict, own_hotel_id: int,
                  dates: "list[datetime.date] | None" = None,
                  tenant_id: int = 1) -> list:
    """
    CompSet tablosu için veri döner.
    Her (otel, tarih) çifti için en güncel fiyatı alır — session bağımsız.
    Her satır: {hotel_id, hotel_name, is_own, prices: {date_str: {price, avail}}, avg_price}
    dates parametresi verilmezse bugün + 7 gün (8 gün toplam).
    """
    if dates is None:
        today = datetime.date.today()
        dates = [today + datetime.timedelta(days=i) for i in range(8)]

    try:
        conn = db.get_conn(cfg)
        cur  = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

        # CompSet + kendi otel
        cur.execute("""
            SELECT h.id, h.name, h.is_own_property, h.star_rating, h.quality_score
              FROM competitor_sets cs
              JOIN hotels h ON h.id = cs.competitor_id
             WHERE cs.own_hotel_id = %s
             UNION
            SELECT id, name, TRUE, star_rating, quality_score FROM hotels WHERE id = %s
        """, (own_hotel_id, own_hotel_id))
        hotels = {r["id"]: dict(r) for r in cur.fetchall()}

        if not hotels:
            cur.close(); conn.close()
            return []

        hotel_ids = list(hotels.keys())

        # Her (otel, tarih) için en son fiyatı çek — session'dan bağımsız
        cur.execute("""
            SELECT DISTINCT ON (hotel_id, date_of_stay)
                   hotel_id, date_of_stay, price, availability,
                   COALESCE(scrape_status, 'OK') AS scrape_status
              FROM price_snapshots
             WHERE hotel_id     = ANY(%s)
               AND date_of_stay = ANY(%s)
               AND is_valid     = TRUE
             ORDER BY hotel_id, date_of_stay, scraped_at DESC
        """, (hotel_ids, dates))
        rows = cur.fetchall()
        cur.close(); conn.close()

        # Yapılandır
        price_map = {}  # {hotel_id: {date: {price, avail}}}
        for r in rows:
            hid  = r["hotel_id"]
            date = r["date_of_stay"]
            scrape_status = r["scrape_status"]
            fallback_price = _price_from_text(r["availability"])
            is_available_price = (
                (r["availability"] in ("available", "low") or fallback_price)
                and scrape_status in ("OK", "LOW_AVAIL")
                and (r["price"] or fallback_price)
            )
            price_map.setdefault(hid, {})[date] = {
                "price": float(r["price"] or fallback_price) if is_available_price else None,
                "avail": "available" if fallback_price else r["availability"],
                "status": scrape_status,
            }

        result = []
        for hid, hinfo in hotels.items():
            h_prices = price_map.get(hid, {})
            price_vals = [v["price"] for v in h_prices.values() if v["price"]]
            result.append({
                "hotel_id":   hid,
                "hotel_name": hinfo["name"],
                "is_own":     hinfo["is_own_property"],
                "star_rating": hinfo["star_rating"],
                "quality_score": quality_score(hinfo["quality_score"], hinfo["star_rating"]),
                "prices":     {str(d): h_prices.get(d, {}) for d in dates},
                "avg_price":  round(sum(price_vals) / len(price_vals)) if price_vals else None,
            })

        # Bugünün fiyatına göre sırala (kendi otel her zaman üstte)
        today = datetime.date.today()
        result.sort(key=lambda x: (
            0 if x["is_own"] else 1,
            x["prices"].get(str(today), {}).get("price") or 99999
        ))
        return result

    except Exception:
        return []

# ── MARKET STATS ─────────────────────────────────────────────

def market_stats(cfg: dict, own_hotel_id: int,
                 date_of_stay: datetime.date,
                 tenant_id: int = 1) -> dict:
    """
    Belirli bir tarih için piyasa istatistikleri.
    {market_avg, market_min, market_max, own_price, position_pct,
     sold_out_count, comp_count}
    Session bağımsız — her otel için en son fiyatı kullanır.
    """
    try:
        conn = db.get_conn(cfg)
        cur  = conn.cursor()
        cur.execute(
            "SELECT quality_score, star_rating FROM hotels WHERE tenant_id=%s AND id=%s",
            (tenant_id, own_hotel_id),
        )
        own_quality_row = cur.fetchone()
        own_quality = quality_score(
            own_quality_row[0] if own_quality_row else None,
            own_quality_row[1] if own_quality_row else None,
        )

        # Her (otel, tarih) için en güncel kaydı al — session bağımsız
        cur.execute("""
            SELECT h.id, h.name, h.is_own_property, h.star_rating, h.quality_score,
                   p.price, p.availability,
                   COALESCE(p.scrape_status, 'OK') AS scrape_status
              FROM (
                SELECT DISTINCT ON (hotel_id)
                       hotel_id, price, availability,
                       scrape_status
                  FROM price_snapshots
                 WHERE date_of_stay = %s
                   AND is_valid     = TRUE
                 ORDER BY hotel_id, scraped_at DESC
              ) p
              JOIN hotels h ON h.id = p.hotel_id
             WHERE h.tenant_id = %s
               AND (h.id = %s
                    OR EXISTS (
                        SELECT 1 FROM competitor_sets cs
                         WHERE cs.own_hotel_id   = %s
                           AND cs.competitor_id  = h.id
                    ))
        """, (date_of_stay, tenant_id, own_hotel_id, own_hotel_id))
        rows = cur.fetchall()
        cur.close(); conn.close()

        if not rows:
            return {}

        own_price   = None
        comp_prices = []
        adjusted_prices = []
        quality_comparisons = []
        sold_out    = 0
        total_comps = 0

        for hid, hname, is_own, star_rating, hotel_quality, price, avail, scrape_status in rows:
            if is_own:
                if scrape_status in ("OK", "LOW_AVAIL"):
                    own_price = float(price) if price else None
            else:
                total_comps += 1
                if avail == "sold_out" or scrape_status == "SOLD_OUT":
                    sold_out += 1
                # Sadece güvenilir snapshot'lardan fiyat al
                if scrape_status in ("OK", "LOW_AVAIL") and price:
                    raw_price = float(price)
                    competitor_quality = quality_score(hotel_quality, star_rating)
                    adjusted_price = quality_adjusted_price(raw_price, own_quality, competitor_quality)
                    comp_prices.append(raw_price)
                    adjusted_prices.append(adjusted_price)
                    quality_comparisons.append({
                        "hotel_id": hid,
                        "hotel_name": hname,
                        "raw_price": round(raw_price),
                        "quality_score": competitor_quality,
                        "comparable_price": round(adjusted_price),
                    })

        if not comp_prices:
            return {}

        avg = sum(comp_prices) / len(comp_prices)
        mn  = min(comp_prices)
        mx  = max(comp_prices)
        adjusted_avg = sum(adjusted_prices) / len(adjusted_prices)
        adjusted_benchmark = quality_adjusted_benchmark(adjusted_prices)

        # Pozisyon yüzdesi: kaçıncı en ucuz
        position_pct = None
        if own_price:
            below = sum(1 for p in comp_prices if p < own_price)
            position_pct = round(below / len(comp_prices) * 100)

        return {
            "market_avg":       round(avg),
            "market_min":       round(mn),
            "market_max":       round(mx),
            "quality_adjusted_avg": round(adjusted_avg),
            "quality_adjusted_benchmark": round(adjusted_benchmark),
            "quality_adjusted_min": round(min(adjusted_prices)),
            "quality_adjusted_max": round(max(adjusted_prices)),
            "own_quality_score": own_quality,
            "quality_comparisons": quality_comparisons,
            "own_price":        round(own_price) if own_price else None,
            "position_pct":     position_pct,
            "sold_out_count":   sold_out,
            "comp_count":       len(comp_prices),
            "total_comp_count": total_comps,
        }

    except Exception:
        return {}

# ── PRICE TREND ───────────────────────────────────────────────

def price_trend(cfg: dict, own_hotel_id: int,
                days: int = 30, tenant_id: int = 1) -> list:
    """
    Önümüzdeki `days` gün için en güncel fiyatları döner — session bağımsız.
    [{date, own_price, market_avg, market_min, market_max}]
    """
    today = datetime.date.today()
    end   = today + datetime.timedelta(days=days - 1)

    try:
        conn = db.get_conn(cfg)
        cur  = conn.cursor()
        cur.execute("""
            SELECT
                p.date_of_stay,
                MAX(CASE WHEN h.is_own_property THEN p.price END)         AS own_price,
                ROUND(AVG(CASE WHEN NOT h.is_own_property THEN p.price END), 0) AS market_avg,
                MIN(CASE WHEN NOT h.is_own_property THEN p.price END)     AS market_min,
                MAX(CASE WHEN NOT h.is_own_property THEN p.price END)     AS market_max
            FROM (
                SELECT DISTINCT ON (hotel_id, date_of_stay)
                       hotel_id, date_of_stay, price
                  FROM price_snapshots
                 WHERE date_of_stay BETWEEN %s AND %s
                   AND is_valid = TRUE
                 ORDER BY hotel_id, date_of_stay, scraped_at DESC
            ) p
            JOIN hotels h ON h.id = p.hotel_id
            WHERE h.tenant_id = %s
              AND (h.id = %s
                   OR EXISTS (
                       SELECT 1 FROM competitor_sets cs
                        WHERE cs.own_hotel_id  = %s
                          AND cs.competitor_id = h.id
                   ))
            GROUP BY p.date_of_stay
            ORDER BY p.date_of_stay
        """, (today, end, tenant_id, own_hotel_id, own_hotel_id))
        rows = cur.fetchall()
        cur.close(); conn.close()

        return [
            {
                "date":       str(r[0]),
                "own_price":  float(r[1]) if r[1] else None,
                "market_avg": float(r[2]) if r[2] else None,
                "market_min": float(r[3]) if r[3] else None,
                "market_max": float(r[4]) if r[4] else None,
            }
            for r in rows
        ]
    except Exception:
        return []

# ── HISTORICAL TREND (geçmiş scraping'ler) ───────────────────

def historical_trend(cfg: dict, own_hotel_id: int,
                     target_date: datetime.date,
                     lookback_days: int = 30) -> list:
    """
    Belirli bir konaklama tarihi için son N günde nasıl fiyat gördük?
    [{snapshot_date, own_price, market_avg}]
    """
    since = datetime.date.today() - datetime.timedelta(days=lookback_days)

    try:
        conn = db.get_conn(cfg)
        cur  = conn.cursor()
        cur.execute("""
            SELECT
                DATE(p.scraped_at)                                        AS snap_date,
                MAX(CASE WHEN h.is_own_property THEN p.price END)         AS own_price,
                ROUND(AVG(CASE WHEN NOT h.is_own_property THEN p.price END), 0) AS mkt_avg
            FROM price_snapshots p
            JOIN hotels h ON h.id = p.hotel_id
            LEFT JOIN competitor_sets cs ON cs.competitor_id = h.id
                  AND cs.own_hotel_id = %s
            WHERE p.date_of_stay = %s
              AND DATE(p.scraped_at) >= %s
              AND p.is_valid = TRUE
              AND (h.id = %s OR cs.own_hotel_id = %s)
            GROUP BY DATE(p.scraped_at)
            ORDER BY DATE(p.scraped_at)
        """, (own_hotel_id, target_date, since, own_hotel_id, own_hotel_id))
        rows = cur.fetchall()
        cur.close(); conn.close()

        return [
            {
                "snapshot_date": str(r[0]),
                "own_price":     float(r[1]) if r[1] else None,
                "market_avg":    float(r[2]) if r[2] else None,
            }
            for r in rows
        ]
    except Exception:
        return []

# ── WEEKDAY ANALYSIS ─────────────────────────────────────────

def weekday_analysis(cfg: dict, own_hotel_id: int,
                     lookback_days: int = 90) -> dict:
    """
    Hafta içi / hafta sonu ortalama fiyat karşılaştırması.
    {weekday: {own_avg, market_avg}, weekend: {...}}
    """
    since = datetime.date.today() - datetime.timedelta(days=lookback_days)

    try:
        conn = db.get_conn(cfg)
        cur  = conn.cursor()
        cur.execute("""
            SELECT
                CASE WHEN EXTRACT(DOW FROM p.date_of_stay) IN (0,6)
                     THEN 'weekend' ELSE 'weekday' END  AS day_type,
                ROUND(AVG(CASE WHEN h.is_own_property THEN p.price END),  0) AS own_avg,
                ROUND(AVG(CASE WHEN NOT h.is_own_property THEN p.price END), 0) AS mkt_avg,
                COUNT(DISTINCT p.date_of_stay) AS days
            FROM price_snapshots p
            JOIN hotels h ON h.id = p.hotel_id
            LEFT JOIN competitor_sets cs ON cs.competitor_id = h.id
                  AND cs.own_hotel_id = %s
            WHERE p.date_of_stay >= %s
              AND p.is_valid = TRUE
              AND (h.id = %s OR cs.own_hotel_id = %s)
            GROUP BY day_type
        """, (own_hotel_id, since, own_hotel_id, own_hotel_id))
        rows = cur.fetchall()
        cur.close(); conn.close()

        result = {}
        for day_type, own_avg, mkt_avg, days in rows:
            result[day_type] = {
                "own_avg":    float(own_avg)  if own_avg  else None,
                "market_avg": float(mkt_avg)  if mkt_avg  else None,
                "days":       days,
            }
        return result
    except Exception:
        return {}

# ── BOOKING WINDOW CURVE ─────────────────────────────────────

def booking_window_curve(cfg: dict, own_hotel_id: int,
                         lookback_days: int = 60) -> list:
    """
    Konaklama tarihine kaç gün kaldığında fiyat nasıl değişmiş?
    [{days_before, avg_price, sample_count}]
    """
    since = datetime.date.today() - datetime.timedelta(days=lookback_days)

    try:
        conn = db.get_conn(cfg)
        cur  = conn.cursor()
        cur.execute("""
            SELECT
                (p.date_of_stay - DATE(p.scraped_at))  AS days_before,
                ROUND(AVG(p.price), 0)                  AS avg_price,
                COUNT(*)                                AS sample_count
            FROM price_snapshots p
            WHERE p.hotel_id    = %s
              AND p.is_valid    = TRUE
              AND p.scraped_at >= %s
              AND (p.date_of_stay - DATE(p.scraped_at)) BETWEEN 0 AND 60
            GROUP BY days_before
            ORDER BY days_before
        """, (own_hotel_id, since))
        rows = cur.fetchall()
        cur.close(); conn.close()

        return [
            {
                "days_before":   int(r[0]),
                "avg_price":     float(r[1]) if r[1] else None,
                "sample_count":  int(r[2]),
            }
            for r in rows
        ]
    except Exception:
        return []

# ── VOLATILITY ────────────────────────────────────────────────

def volatility_report(cfg: dict, own_hotel_id: int,
                      lookback_days: int = 90, tenant_id: int = 1) -> list:
    """
    CompSet'teki her otel için fiyat değişkenliği raporu.
    [{hotel_name, avg_price, std_dev, volatility_pct, min_price, max_price}]
    """
    since = datetime.date.today() - datetime.timedelta(days=lookback_days)

    try:
        conn = db.get_conn(cfg)
        cur  = conn.cursor()
        cur.execute("""
            SELECT
                h.name,
                h.is_own_property,
                ROUND(AVG(p.price), 0)                              AS avg_price,
                ROUND(STDDEV(p.price), 0)                           AS std_dev,
                ROUND(STDDEV(p.price) / NULLIF(AVG(p.price),0)*100, 1) AS vol_pct,
                MIN(p.price)                                        AS min_price,
                MAX(p.price)                                        AS max_price
            FROM price_snapshots p
            JOIN hotels h ON h.id = p.hotel_id
            LEFT JOIN competitor_sets cs ON cs.competitor_id = h.id
                  AND cs.own_hotel_id = %s
            WHERE p.date_of_stay >= %s
              AND p.is_valid = TRUE
              AND (h.id = %s OR cs.own_hotel_id = %s)
            GROUP BY h.id, h.name, h.is_own_property
            ORDER BY avg_price
        """, (own_hotel_id, since, own_hotel_id, own_hotel_id))
        rows = cur.fetchall()
        cur.close(); conn.close()

        return [
            {
                "hotel_name":    r[0],
                "is_own":        r[1],
                "avg_price":     float(r[2]) if r[2] else None,
                "std_dev":       float(r[3]) if r[3] else None,
                "volatility_pct": float(r[4]) if r[4] else None,
                "min_price":     float(r[5]) if r[5] else None,
                "max_price":     float(r[6]) if r[6] else None,
            }
            for r in rows
        ]
    except Exception:
        return []

# ── GRAFIK GEÇMİŞİ ───────────────────────────────────────────

def compset_history(cfg: dict, own_hotel_id: int,
                    lookback_days: int = 30,
                    tenant_id: int = 1) -> dict:
    """
    Grafik sekmesi için Sheets formatında geçmiş verir.
    {otel_adı: [(zaman_etiketi, fiyat_int), ...]}
    """
    since = datetime.datetime.now() - datetime.timedelta(days=lookback_days)
    try:
        conn = db.get_conn(cfg)
        cur  = conn.cursor()
        cur.execute("""
            SELECT h.name, p.scraped_at, p.price
              FROM price_snapshots p
              JOIN hotels h ON h.id = p.hotel_id
              LEFT JOIN competitor_sets cs ON cs.competitor_id = h.id
                    AND cs.own_hotel_id = %s
             WHERE (h.id = %s OR cs.own_hotel_id = %s)
               AND p.scraped_at >= %s
               AND p.is_valid = TRUE
             ORDER BY h.name, p.scraped_at
        """, (own_hotel_id, own_hotel_id, own_hotel_id, since))
        rows = cur.fetchall()
        cur.close(); conn.close()
        # Önce slot bazında en son fiyatı tut: {hotel: {label: price}}
        raw = {}
        for name, scraped_at, price in rows:
            if price is None:
                continue
            slot_hour = (scraped_at.hour // 3) * 3
            label = f"{scraped_at.strftime('%d.%m')} {slot_hour:02d}:00"
            raw.setdefault(name, {})[label] = int(price)  # aynı slot → son fiyat
        # Sıralı listeye dönüştür
        history = {}
        for name, slot_map in raw.items():
            history[name] = sorted(slot_map.items())  # tarihe göre sıralı
        return history
    except Exception:
        return {}


# ── GEÇMİŞ FİYAT (belirli konaklama tarihi) ─────────────────

def price_history_by_date(cfg: dict, own_hotel_id: int,
                          date_of_stay: "datetime.date",
                          lookback_days: int = 30,
                          tenant_id: int = 1) -> dict:
    """
    Belirli bir konaklama tarihi için geçmişte yapılan tüm çekimleri döner.
    Her otel için slot bazında fiyat listesi verir.
    {hotel_name: [(zaman_etiketi, fiyat_int), ...]}
    """
    since = datetime.datetime.now() - datetime.timedelta(days=lookback_days)
    try:
        conn = db.get_conn(cfg)
        cur  = conn.cursor()
        cur.execute("""
            SELECT h.name, p.scraped_at, p.price
              FROM price_snapshots p
              JOIN hotels h ON h.id = p.hotel_id
              LEFT JOIN competitor_sets cs ON cs.competitor_id = h.id
                    AND cs.own_hotel_id = %s
             WHERE (h.id = %s OR cs.own_hotel_id = %s)
               AND p.date_of_stay = %s
               AND p.scraped_at  >= %s
               AND p.is_valid     = TRUE
             ORDER BY h.name, p.scraped_at
        """, (own_hotel_id, own_hotel_id, own_hotel_id, date_of_stay, since))
        rows = cur.fetchall()
        cur.close(); conn.close()

        raw = {}
        for name, scraped_at, price in rows:
            if price is None:
                continue
            slot_hour = (scraped_at.hour // 3) * 3
            label = f"{scraped_at.strftime('%d.%m')} {slot_hour:02d}:00"
            raw.setdefault(name, {})[label] = int(price)  # aynı slot → son fiyat

        history = {}
        for name, slot_map in raw.items():
            history[name] = sorted(slot_map.items())
        return history
    except Exception:
        return {}


# ── LATEST PRICES (startup / DB load) ────────────────────────

def get_latest_prices(cfg: dict, tenant_id: int = 1) -> dict:
    """
    Her otel için en son scraped_at kaydındaki fiyatı döner (session bağımsız).
    {otel_adı: "2.800 TL", ...} formatında döner.
    Hata durumunda exception fırlatır — caller loglamalı.
    """
    conn = db.get_conn(cfg)
    cur  = conn.cursor()
    cur.execute("""
        SELECT DISTINCT ON (p.hotel_id)
               h.name, p.price, p.availability
          FROM price_snapshots p
          JOIN hotels h ON h.id = p.hotel_id
         WHERE h.tenant_id = %s
           AND p.is_valid  = TRUE
         ORDER BY p.hotel_id, p.scraped_at DESC
    """, (tenant_id,))
    rows = cur.fetchall()
    cur.close(); conn.close()
    result = {}
    for name, price, avail in rows:
        if price and avail not in ("sold_out", "error"):
            result[name] = f"{int(price):,} TL".replace(",", ".")
        elif avail == "sold_out":
            result[name] = "SOLD_OUT"
    return result
