# ============================================================
#  Trivago Revenue Intelligence — Alert Engine
#  Fiyat düşüşü · Doluluk · Piyasa konumu uyarıları
# ============================================================

import datetime
import db

# ── THRESHOLDS ───────────────────────────────────────────────

PRICE_DROP_THRESHOLD   = 0.10   # %10 düşüş → kritik alert
PRICE_SURGE_THRESHOLD  = 0.15   # %15 artış → bilgi
BELOW_MARKET_THRESHOLD = 0.12   # Piyasa ortalamasının %12 altı → uyarı
ABOVE_MARKET_THRESHOLD = 0.20   # Piyasa ortalamasının %20 üstü → uyarı

# ── ALERT DETECTION ──────────────────────────────────────────

def detect(cfg: dict, session_id: int, results: list,
           date_of_stay: datetime.date,
           tenant_id: int = 1) -> list:
    """
    Scraping sonuçlarını analiz edip alert listesi döner.

    results: pipeline'dan gelen final listesi
             [{name, price (str), status, our_hotel}]
    """
    import re

    def _parse(s):
        if not s:
            return None
        try:
            return float(re.sub(r"[^\d]", "", str(s)) or 0) or None
        except Exception:
            return None

    alert_list = []
    own_price  = None
    comp_prices = []

    for r in results:
        price_val  = _parse(r.get("price", ""))
        hotel_id   = db.get_hotel_id_by_name(cfg, r["name"], tenant_id)
        if not hotel_id:
            continue

        # ── SOLD OUT ─────────────────────────────────────────
        if r.get("status") == "SOLD_OUT":
            alert_list.append({
                "tenant_id":  tenant_id,
                "hotel_id":   hotel_id,
                "alert_type": "sold_out",
                "date_of_stay": date_of_stay,
                "message":    f"🔥 {r['name']} — {date_of_stay} için DOLU (fiyat artırma fırsatı)",
                "severity":   "warning",
            })

        # ── LOW AVAILABILITY ─────────────────────────────────
        elif r.get("status") == "LOW_AVAIL":
            alert_list.append({
                "tenant_id":  tenant_id,
                "hotel_id":   hotel_id,
                "alert_type": "low_avail",
                "date_of_stay": date_of_stay,
                "message":    f"⚠ {r['name']} — {date_of_stay} son odalar (yüksek talep)",
                "severity":   "info",
            })

        # ── PRICE DROP / SURGE ───────────────────────────────
        if price_val:
            last = db.get_last_price(cfg, hotel_id, date_of_stay,
                                     exclude_session=session_id)
            if last and last > 0:
                change_pct = (price_val - last) / last

                if change_pct <= -PRICE_DROP_THRESHOLD:
                    pct_str = f"{abs(change_pct)*100:.0f}"
                    alert_list.append({
                        "tenant_id":   tenant_id,
                        "hotel_id":    hotel_id,
                        "alert_type":  "price_drop",
                        "date_of_stay": date_of_stay,
                        "old_price":   last,
                        "new_price":   price_val,
                        "change_pct":  round(change_pct * 100, 1),
                        "message":     (f"📉 {r['name']} fiyatını "
                                        f"{last:,.0f} → {price_val:,.0f} TL'ye düşürdü "
                                        f"(-%{pct_str})"),
                        "severity":    "critical",
                    })

                elif change_pct >= PRICE_SURGE_THRESHOLD:
                    pct_str = f"{change_pct*100:.0f}"
                    alert_list.append({
                        "tenant_id":   tenant_id,
                        "hotel_id":    hotel_id,
                        "alert_type":  "price_surge",
                        "date_of_stay": date_of_stay,
                        "old_price":   last,
                        "new_price":   price_val,
                        "change_pct":  round(change_pct * 100, 1),
                        "message":     (f"📈 {r['name']} fiyatını "
                                        f"{last:,.0f} → {price_val:,.0f} TL'ye artırdı "
                                        f"(+%{pct_str})"),
                        "severity":    "info",
                    })

        # Piyasa hesabı için topla
        if r.get("our_hotel"):
            own_price = price_val
        elif price_val:
            comp_prices.append(price_val)

    # ── BELOW / ABOVE MARKET ─────────────────────────────────
    if own_price and comp_prices:
        market_avg = sum(comp_prices) / len(comp_prices)
        ratio = (own_price - market_avg) / market_avg
        own_id = db.get_hotel_id_by_name(cfg, _get_own_name(results), tenant_id)

        if ratio <= -BELOW_MARKET_THRESHOLD:
            alert_list.append({
                "tenant_id":  tenant_id,
                "hotel_id":   own_id,
                "alert_type": "below_market",
                "date_of_stay": date_of_stay,
                "old_price":  market_avg,
                "new_price":  own_price,
                "change_pct": round(ratio * 100, 1),
                "message":    (f"⬇ Fiyatınız ({own_price:,.0f} TL) piyasa ortalamasının "
                               f"({market_avg:,.0f} TL) %{abs(ratio)*100:.0f} altında"),
                "severity":   "warning",
            })

        elif ratio >= ABOVE_MARKET_THRESHOLD:
            alert_list.append({
                "tenant_id":  tenant_id,
                "hotel_id":   own_id,
                "alert_type": "above_market",
                "date_of_stay": date_of_stay,
                "old_price":  market_avg,
                "new_price":  own_price,
                "change_pct": round(ratio * 100, 1),
                "message":    (f"⬆ Fiyatınız ({own_price:,.0f} TL) piyasa ortalamasının "
                               f"(%{ratio*100:.0f}) üstünde — rezervasyon riski"),
                "severity":   "warning",
            })

    return alert_list


def _get_own_name(results: list) -> str:
    for r in results:
        if r.get("our_hotel"):
            return r.get("name", "")
    return ""


def run(cfg: dict, session_id: int, results: list,
        date_of_stay: datetime.date, tenant_id: int = 1) -> list:
    """Alert'leri tespit edip DB'ye kaydeder. Kaydedilen listeyi döner."""
    alert_list = detect(cfg, session_id, results, date_of_stay, tenant_id)
    if alert_list:
        db.save_alerts(cfg, alert_list)
    return alert_list


# ── GELECEK TARİH UYARILARI ────────────────────────────────────

FUTURE_DROP_THRESHOLD    = 0.15   # %15 düşüş → kritik
FUTURE_ABOVE_THRESHOLD   = 0.20   # %20 üstü → uyarı
FUTURE_SOLDOUT_MIN       = 3      # 3+ rakip dolu → yüksek talep


def detect_future(cfg: dict, results_by_date: dict,
                  tenant_id: int = 1) -> list:
    """
    Gelecek tarih fiyatlarını analiz edip uyarı listesi döner.

    results_by_date: {iso_date_str: {hotel_name: price_int | "DOLU"}}
    """
    import re

    OUR_NAME   = "Ibis Styles Ankara"
    alert_list = []

    own_id = db.get_own_hotel_id(cfg, tenant_id)

    for date_str, prices in results_by_date.items():
        try:
            check_date = datetime.date.fromisoformat(date_str)
        except Exception:
            continue

        our_raw  = prices.get(OUR_NAME)
        our_p    = our_raw if isinstance(our_raw, int) else None

        comp_prices = [v for k, v in prices.items()
                       if k != OUR_NAME and isinstance(v, int)]
        sold_out_n  = sum(1 for v in prices.values() if v == "DOLU")

        if not comp_prices:
            continue

        market_avg = sum(comp_prices) / len(comp_prices)

        # 1. 3+ rakip SOLD_OUT → yüksek talep fırsatı
        if sold_out_n >= FUTURE_SOLDOUT_MIN:
            alert_list.append({
                "tenant_id":    tenant_id,
                "hotel_id":     own_id,
                "alert_type":   "future_high_demand",
                "date_of_stay": check_date,
                "message": (f"🔥 {check_date.strftime('%d.%m.%Y')} — "
                            f"{sold_out_n} rakip dolu, yüksek talep! "
                            f"Fiyat artırma fırsatı."),
                "severity": "warning",
            })

        if our_p and own_id:
            # 2. Kendi fiyatımız bir önceki gözleme göre %15+ düştü
            last = db.get_last_price(cfg, own_id, check_date)
            if last and last > 0:
                chg = (our_p - last) / last
                if chg <= -FUTURE_DROP_THRESHOLD:
                    alert_list.append({
                        "tenant_id":    tenant_id,
                        "hotel_id":     own_id,
                        "alert_type":   "future_price_drop",
                        "date_of_stay": check_date,
                        "old_price":    last,
                        "new_price":    our_p,
                        "change_pct":   round(chg * 100, 1),
                        "message": (f"📉 {check_date.strftime('%d.%m.%Y')} fiyatınız "
                                    f"{last:,.0f} → {our_p:,.0f} TL "
                                    f"(-%{abs(chg)*100:.0f})").replace(",", "."),
                        "severity": "critical",
                    })

            # 3. Piyasa ortalamasının %20 üstündeyiz
            ratio = (our_p - market_avg) / market_avg
            if ratio >= FUTURE_ABOVE_THRESHOLD:
                alert_list.append({
                    "tenant_id":    tenant_id,
                    "hotel_id":     own_id,
                    "alert_type":   "future_above_market",
                    "date_of_stay": check_date,
                    "old_price":    market_avg,
                    "new_price":    our_p,
                    "change_pct":   round(ratio * 100, 1),
                    "message": (f"⬆ {check_date.strftime('%d.%m.%Y')} fiyatınız "
                                f"({our_p:,.0f} TL) piyasa ort. "
                                f"%{ratio*100:.0f} üstünde").replace(",", "."),
                    "severity": "warning",
                })

    return alert_list


def run_future(cfg: dict, results_by_date: dict,
               tenant_id: int = 1) -> list:
    """Gelecek tarih uyarılarını tespit edip DB'ye kaydeder."""
    alert_list = detect_future(cfg, results_by_date, tenant_id)
    if alert_list:
        db.save_alerts(cfg, alert_list)
    return alert_list


def run_pickup_alerts(cfg: dict, tenant_id: int = 1) -> list:
    """Pickup uyarılarını tespit edip DB'ye kaydeder."""
    import pickup as _pickup_mod
    today      = datetime.date.today()
    start_date = today + datetime.timedelta(days=1)
    end_date   = today + datetime.timedelta(days=30)
    alert_list = _pickup_mod.detect_pickup_alerts(cfg, tenant_id, start_date, end_date)
    # hotel_id ekle (kendi otelimiz)
    own_id = db.get_own_hotel_id(cfg, tenant_id)
    for a in alert_list:
        a["hotel_id"]  = own_id
        a["tenant_id"] = tenant_id
    if alert_list:
        db.save_alerts(cfg, alert_list)
    return alert_list
