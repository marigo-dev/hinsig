# ============================================================
#  Trivago Revenue Intelligence — Data Pipeline
#  Temizleme · Doğrulama · Normalizasyon · Kayıt
# ============================================================

import re
import datetime
import db

# ── CONSTANTS ────────────────────────────────────────────────

AVAIL_MAP = {
    "OK":        "available",
    "LOW_AVAIL": "low",
    "SOLD_OUT":  "sold_out",
    "NO_PRICE":   "sold_out",
    "WRONG_HOTEL": "sold_out",
    "REDIRECTED": "sold_out",
    "ERROR":     "error",
    "HATA":      "error",
}

CURRENCY_MAP = {
    "TL": "TRY", "TRY": "TRY", "₺": "TRY",
    "USD": "USD", "$": "USD",
    "EUR": "EUR", "€": "EUR",
}

PRICE_LIMITS = {
    "TRY": (300,   150_000),
    "USD": (10,    5_000),
    "EUR": (10,    5_000),
}

# ── PRICE PARSING & VALIDATION ───────────────────────────────

def parse_price(raw: str) -> "tuple[float | None, str]":
    """'2.800 TL' → (2800.0, 'TRY')  |  geçersizse (None, 'TRY')"""
    if not raw or raw in ("HATA", "Müsait değil", "—", ""):
        return None, "TRY"

    # Para birimi
    currency = "TRY"
    for sym, code in CURRENCY_MAP.items():
        if sym in raw.upper():
            currency = code
            break

    # Sayıyı çek: Türkçe format "2.800,50" veya "2800"
    clean = raw.replace(".", "").replace(",", "")
    m = re.search(r"\d+", clean)
    if not m:
        return None, currency

    try:
        price = float(m.group())
    except ValueError:
        return None, currency

    return price, currency

def is_valid_price(price: "float | None", currency: str = "TRY") -> bool:
    if price is None:
        return False
    lo, hi = PRICE_LIMITS.get(currency, (10, 500_000))
    return lo <= price <= hi

def normalize_availability(status: str) -> str:
    return AVAIL_MAP.get(status.upper() if status else "", "available")

# ── MAIN PIPELINE ENTRY ──────────────────────────────────────

def process_scrape_results(
    db_cfg:       dict,
    session_id:   int,
    results:      list,
    date_of_stay: datetime.date,
    tenant_id:    int = 1,
) -> dict:
    """
    _run_scrape'den gelen final listesini temizleyip DB'ye kaydeder.

    results elemanı:
        {name, price (raw str), status, our_hotel}

    Döner:
        {saved: int, skipped: int, errors: int}
    """
    saved = skipped = errors = 0

    for r in results:
        name      = r.get("name", "")
        raw_price = r.get("price", "")
        status    = r.get("status", "OK")

        # Hotel ID
        hotel_id = db.get_hotel_id_by_name(db_cfg, name, tenant_id)
        if hotel_id is None:
            errors += 1
            continue

        # Price parse & validate
        price, currency = parse_price(raw_price)
        avail           = normalize_availability(status)
        valid           = is_valid_price(price, currency)

        # Beklenen otel musait degilse veya fiyat baska karta aitse fiyat tasima.
        # Bu kaydi valid tutuyoruz ki dashboard eski son fiyat yerine "musait degil" gorsun.
        if status in ("SOLD_OUT", "NO_PRICE", "WRONG_HOTEL", "REDIRECTED"):
            price = None
            raw_price = "Müsait değil"
            avail = "sold_out"
            valid = True
        elif status in ("HATA", "ERROR"):
            price = None
            valid = True   # availability bilgisi değerli

        db.insert_price(
            db_cfg, session_id, hotel_id, date_of_stay,
            price, raw_price, avail, currency, valid,
            scrape_status=status
        )
        saved += 1

    return {"saved": saved, "skipped": skipped, "errors": errors}
