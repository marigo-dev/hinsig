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


def run_for_date(cfg: dict, own_hotel_id: int,
                 date_of_stay: datetime.date,
                 occupancy_pct: int = 65,
                 base_price: Optional[float] = None,
                 tenant_id: int = 1) -> Optional[dict]:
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
        market_avg     = stats["market_avg"],
        market_min     = stats["market_min"],
        market_max     = stats["market_max"],
        occupancy_pct  = occupancy_pct,
        days_to_stay   = max(0, days_to_stay),
        day_of_week    = date_of_stay.weekday(),
        sold_out_count = sold_out_count,
        comp_count     = stats.get("comp_count", 1),
        base_price     = base_price,
    )

    result = recommend(md)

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
