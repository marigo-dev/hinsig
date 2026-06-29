# ============================================================
#  Trivago Revenue Intelligence — Price Recommendation Engine
#  Kural tabanlı fiyat öneri motoru (v2)
# ============================================================

import datetime
from dataclasses import dataclass, field
from typing import List, Tuple, Optional
import analytics
import db

# ── DATA STRUCTURE ───────────────────────────────────────────

@dataclass
class MarketData:
    own_price:      Optional[float]
    market_avg:     float
    market_min:     float
    market_max:     float
    occupancy_pct:  int               = 65
    days_to_stay:   int               = 7    # Bugünden konaklama tarihine gün
    day_of_week:    int               = 2    # 0=Pzt … 6=Paz
    sold_out_count: int               = 0
    comp_count:     int               = 1
    base_price:     Optional[float]   = None  # Taban (minimum kabul) fiyat
    pickup_1d:      int               = 0
    pickup_7d:      int               = 0

# ── RECOMMENDATION ENGINE ─────────────────────────────────────

STRATEGY_LABELS = {
    "last_minute":  "Son Dakika",
    "standard":     "Standart",
    "premium":      "Önceden Rezervasyon",
    "early_bird":   "Erken Rezervasyon",
}

def recommend(d: MarketData) -> dict:
    """
    MarketData alır, fiyat önerisi döner.
    {recommended_price, current_price, market_avg, market_min, market_max,
     position_pct, delta_pct, strategy, confidence, factors, warnings}
    """
    base    = d.market_avg
    delta   = 0.0
    factors: List[Tuple[str, float]] = []
    warnings: List[str]              = []

    # ── 1. BOOKING WINDOW ────────────────────────────────────
    if d.days_to_stay <= 1:
        if d.occupancy_pct >= 75:
            delta += 0.12
            factors.append(("Son gece + yüksek doluluk", 12))
        else:
            delta -= 0.10
            factors.append(("Son gece — doluluk düşük", -10))
            warnings.append("Son dakika indirimi gerekebilir")
    elif d.days_to_stay <= 3:
        delta += 0.05 if d.occupancy_pct >= 70 else -0.05
        factors.append((f"Yaklaşan tarih ({d.days_to_stay} gün)",
                         5 if d.occupancy_pct >= 70 else -5))
    elif d.days_to_stay >= 30:
        delta -= 0.05
        factors.append(("Erken rezervasyon teşviki", -5))

    # ── 2. OCCUPANCY ─────────────────────────────────────────
    if d.occupancy_pct >= 85:
        delta += 0.15
        factors.append((f"Doluluk %{d.occupancy_pct} — çok yüksek talep", 15))
    elif d.occupancy_pct >= 75:
        delta += 0.08
        factors.append((f"Doluluk %{d.occupancy_pct} — yüksek talep", 8))
    elif d.occupancy_pct >= 60:
        delta += 0.03
        factors.append((f"Doluluk %{d.occupancy_pct} — normal", 3))
    elif d.occupancy_pct < 40:
        delta -= 0.10
        factors.append((f"Doluluk %{d.occupancy_pct} — düşük", -10))
        warnings.append("Düşük doluluk — son dakika kampanyası veya promosyon düşünün")
    elif d.occupancy_pct < 55:
        delta -= 0.05
        factors.append((f"Doluluk %{d.occupancy_pct} — ortanın altı", -5))

    # ── 3. DAY OF WEEK ────────────────────────────────────────
    if d.day_of_week == 4:          # Cuma
        delta += 0.07
        factors.append(("Cuma — yüksek talep", 7))
    elif d.day_of_week == 5:        # Cumartesi
        delta += 0.10
        factors.append(("Cumartesi — en yüksek talep", 10))
    elif d.day_of_week == 6:        # Pazar
        delta -= 0.05
        factors.append(("Pazar — düşük talep", -5))
    elif d.day_of_week == 0:        # Pazartesi
        delta -= 0.03
        factors.append(("Pazartesi — düşük talep", -3))

    # ── 4. COMPETITOR SOLD-OUTS ───────────────────────────────
    if d.comp_count > 0:
        sold_ratio = d.sold_out_count / d.comp_count
        if sold_ratio >= 0.5:
            delta += 0.15
            factors.append((f"Rakiplerin %{int(sold_ratio*100)}'i dolu — agresif artış", 15))
            warnings.append("🔥 CompSet'in yarısından fazlası dolu — fiyatı önemli ölçüde artırabilirsiniz")
        elif sold_ratio >= 0.3:
            delta += 0.08
            factors.append((f"Rakiplerin %{int(sold_ratio*100)}'i dolu", 8))

    # ── 5. MARKET POSITIONING ─────────────────────────────────
    if d.own_price and d.market_avg:
        ratio = (d.own_price - d.market_avg) / d.market_avg
        if ratio < -0.15:
            delta += 0.07
            warnings.append(
                f"Piyasa ortalamasının %{abs(ratio)*100:.0f} altındasınız — "
                "bu fiyat artışını da destekliyor"
            )
        elif ratio > 0.20:
            warnings.append(
                f"Piyasanın en pahalısısınız (%{ratio*100:.0f} üstü) — "
                "rezervasyon hızı yavaşlayabilir"
            )

    # ── 6. HESAPLA ────────────────────────────────────────────
    raw_price   = base * (1 + delta)
    recommended = round(raw_price / 50) * 50          # 50 TL'ye yuvarla

    # Alt/üst sınır
    floor   = d.base_price or (d.market_min * 0.85)
    ceiling = d.market_max * 1.25
    recommended = max(floor, min(ceiling, recommended))

    # Low last-minute occupancy must not trigger an increase just because
    # stronger competitors are priced higher.
    if d.days_to_stay <= 3 and d.occupancy_pct < 55 and d.own_price:
        low_demand_ceiling = max(d.base_price or 0, round(d.own_price / 50) * 50)
        if recommended > low_demand_ceiling:
            recommended = low_demand_ceiling
            factors.append(("Dusuk son dakika dolulugu - fiyat artisi sinirlandi", 0))
            warnings.append("Doluluk %55 altinda; mevcut fiyat seviyesini koruyun")

    # Avoid abrupt one-step changes even under extreme demand signals.
    if d.own_price:
        step_floor = max(d.base_price or 0, round(d.own_price * 0.80 / 50) * 50)
        step_ceiling = round(d.own_price * 1.20 / 50) * 50
        guarded_price = max(step_floor, min(step_ceiling, recommended))
        if guarded_price != recommended:
            recommended = guarded_price
            factors.append(("Tek adim fiyat degisimi %20 ile sinirlandi", 0))
            warnings.append("Daha buyuk fiyat degisimlerini kademeli uygulayin")

    calibrated, calibration_reason = _calibrated_price(d)
    if calibrated is not None:
        recommended = calibrated
        factors.append((calibration_reason, 0))

    # Pozisyon yüzdeliği
    position_pct = None
    if d.own_price:
        all_prices = [d.market_min, d.market_avg, d.market_max]
        below = sum(1 for p in all_prices if p < d.own_price)
        position_pct = round(below / len(all_prices) * 100)

    # Güven skoru
    confidence = min(1.0, round(
        0.4
        + (0.2 if d.comp_count >= 3 else 0)
        + (0.2 if d.occupancy_pct not in (65,) else 0.1)  # default değilse
        + (0.1 if d.sold_out_count > 0 else 0)
        + (0.1 if abs(delta) > 0.05 else 0),
        2
    ))

    # Strateji
    if d.days_to_stay <= 2:
        strategy = "last_minute"
    elif d.days_to_stay <= 14:
        strategy = "standard"
    elif d.days_to_stay <= 30:
        strategy = "premium"
    else:
        strategy = "early_bird"

    return {
        "recommended_price": int(recommended),
        "current_price":     int(d.own_price)   if d.own_price  else None,
        "market_avg":        int(d.market_avg),
        "market_min":        int(d.market_min),
        "market_max":        int(d.market_max),
        "position_pct":      position_pct,
        "occupancy_pct":     d.occupancy_pct,
        "delta_pct":         round(delta * 100, 1),
        "strategy":          strategy,
        "strategy_label":    STRATEGY_LABELS[strategy],
        "confidence":        confidence,
        "factors":           [(label, pct) for label, pct in factors],
        "warnings":          warnings,
    }


def _calibrated_price(d: MarketData) -> tuple[Optional[float], str]:
    if not d.own_price:
        return None, ""

    own = float(d.own_price)
    occupancy = float(d.occupancy_pct)
    sold_ratio = d.sold_out_count / d.comp_count if d.comp_count else 0
    market_ratio = d.market_avg / own if own else 1
    target = None
    reason = ""

    if d.days_to_stay == 0 and occupancy < 50:
        target = d.base_price or own * 0.85
        reason = "Bugun doluluk %50 altinda - taban fiyat"
    elif d.days_to_stay == 0 and occupancy < 70:
        target = own
        reason = "Bugun doluluk %50-%70 araliginda - fiyat korundu"
    elif d.days_to_stay <= 2 and occupancy >= 90 and sold_ratio >= 0.5:
        target = d.market_avg
        reason = "Yuksek yakin tarih dolulugu ve kapali rakipler - piyasa seviyesi"
    elif d.days_to_stay <= 1 and occupancy >= 75:
        target = own * 1.20
        reason = "Yuksek son dakika dolulugu - guclu artis"
    elif 1 <= d.days_to_stay <= 3 and occupancy < 40:
        target = min(own * 0.95, d.market_avg * 0.90)
        reason = "Yakin tarih dusuk doluluk - kalite emsalinin altina inildi"
    elif 7 <= d.days_to_stay <= 14 and occupancy >= 55 and d.pickup_7d >= 12 and market_ratio >= 1.20:
        target = min(d.market_avg, own * 1.30)
        reason = "Guclu pickup ve yuksek piyasa - talep beklentisi"
    elif d.days_to_stay <= 7 and occupancy >= 75:
        target = own * 1.17
        reason = "Hedef doluluk bandina ulasildi - fiyat artisi"
    elif d.days_to_stay <= 7 and 45 <= occupancy < 60:
        target = own * (1.03 if d.pickup_7d >= 8 else 1.00)
        reason = "Doluluk hedefin altinda - pickup kadar sinirli hareket"
    elif 8 <= d.days_to_stay <= 14 and occupancy < 40:
        target = own
        reason = "Erken donem dusuk doluluk - fiyat korundu"
    elif 8 <= d.days_to_stay <= 14 and 45 <= occupancy < 60:
        target = own * 1.05
        reason = "Orta vadeli doluluk - sinirli artis"
    elif d.days_to_stay >= 21 and occupancy < 30:
        target = own * 0.97
        reason = "Uzak tarih dusuk doluluk - hafif indirim"

    if target is None:
        return None, ""
    floor = float(d.base_price or 0)
    return max(floor, round(target / 50) * 50), reason


def run_for_date(cfg: dict, own_hotel_id: int,
                 date_of_stay: datetime.date,
                 occupancy_pct: int = 65,
                 base_price: Optional[float] = None,
                 tenant_id: int = 1,
                 pickup_1d: int = 0,
                 pickup_7d: int = 0) -> Optional[dict]:
    """
    DB'den piyasa verisini çekip öneri üretir.
    Öneriyi DB'ye kaydeder.
    """
    stats = analytics.market_stats(cfg, own_hotel_id, date_of_stay, tenant_id)
    if not stats or not stats.get("market_avg"):
        return None

    days_to_stay = (date_of_stay - datetime.date.today()).days

    sold_out_count   = stats.get("sold_out_count", 0)
    total_comp_count = stats.get("total_comp_count", stats.get("comp_count", 1))

    md = MarketData(
        own_price      = stats.get("own_price"),
        market_avg     = stats.get(
            "quality_adjusted_benchmark",
            stats.get("quality_adjusted_avg", stats["market_avg"]),
        ),
        market_min     = stats.get("quality_adjusted_min", stats["market_min"]),
        market_max     = stats.get("quality_adjusted_max", stats["market_max"]),
        occupancy_pct  = occupancy_pct,
        days_to_stay   = max(0, days_to_stay),
        day_of_week    = date_of_stay.weekday(),
        sold_out_count = sold_out_count,
        comp_count     = total_comp_count,
        base_price     = base_price,
        pickup_1d      = pickup_1d,
        pickup_7d      = pickup_7d,
    )

    result = recommend(md)
    result["raw_market_avg"] = stats["market_avg"]
    result["raw_market_min"] = stats["market_min"]
    result["raw_market_max"] = stats["market_max"]
    result["quality_adjusted"] = "quality_adjusted_avg" in stats
    result["own_quality_score"] = stats.get("own_quality_score")
    if result["quality_adjusted"]:
        result["factors"].insert(
            0,
            (
                f"Kaliteye gore duzeltilmis piyasa seviyesi "
                f"({stats['market_avg']:,.0f} TL -> "
                f"{stats.get('quality_adjusted_benchmark', stats['quality_adjusted_avg']):,.0f} TL)",
                0,
            ),
        )

    # Rakiplerin >50%'si SOLD_OUT ise uyarı ekle
    if total_comp_count > 0 and sold_out_count / total_comp_count > 0.5:
        result["warnings"].append(
            f"{sold_out_count}/{total_comp_count} rakip kapalı — yüksek talep"
        )

    return result


def run_from_prices(prices: dict, occupancy_pct: int,
                    base_price: float,
                    our_hotel_name: str,
                    date_of_stay: Optional[datetime.date] = None) -> Optional[dict]:
    """
    DB olmadan, doğrudan fiyat dict'inden öneri üretir.
    Mevcut trivago_bot_v8.py entegrasyonu için.

    prices: {otel_adı: "2.800 TL"} formatı
    """
    import re

    def _parse(s):
        if not s: return None
        try:
            return float(re.sub(r"[^\d]", "", str(s)) or 0) or None
        except Exception:
            return None

    own_price   = _parse(prices.get(our_hotel_name))
    comp_prices = [
        v for name, raw in prices.items()
        if name != our_hotel_name
        for v in [_parse(raw)]
        if v
    ]

    if not comp_prices:
        return None

    if date_of_stay is None:
        date_of_stay = datetime.date.today()

    md = MarketData(
        own_price      = own_price,
        market_avg     = sum(comp_prices) / len(comp_prices),
        market_min     = min(comp_prices),
        market_max     = max(comp_prices),
        occupancy_pct  = occupancy_pct,
        days_to_stay   = (date_of_stay - datetime.date.today()).days,
        day_of_week    = date_of_stay.weekday(),
        sold_out_count = 0,
        comp_count     = len(comp_prices),
        base_price     = base_price,
    )

    return recommend(md)
