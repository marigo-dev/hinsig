# ============================================================
#  Hinsig — Booking Pace & Pickup Analysis Engine
#  pickup.py
# ============================================================

import datetime
import db

TOTAL_ROOMS   = 119   # Ibis Styles Ankara toplam oda
TREND_THRESH  = 0.10  # %10 fark → trend değişimi

# ── PICKUP MULTIPLIER ─────────────────────────────────────────

def pickup_multiplier(cfg: dict, tenant_id: int, check_date: datetime.date) -> dict:
    """
    Kural motorunda kullanılacak pickup katsayısını hesaplar.
    Döner: {"multiplier": float, "avg_daily_pickup": float,
            "expected_pickup": float, "trend": str, "confidence": float}
    """
    snaps = db.get_snapshots_for_date(cfg, tenant_id, check_date, days_back=14)
    if len(snaps) < 2:
        return {"multiplier": 1.0, "avg_daily_pickup": 0.0,
                "expected_pickup": 0.0, "trend": "stable", "confidence": 0.0}

    # Son 3 günlük ortalama günlük pickup
    recent = snaps[-3:] if len(snaps) >= 3 else snaps
    pickups = []
    for i in range(1, len(recent)):
        diff = recent[i]["otb_rooms"] - recent[i-1]["otb_rooms"]
        pickups.append(diff)
    avg_recent = sum(pickups) / len(pickups) if pickups else 0.0

    # Tüm geçmiş günlük ortalama pickup
    all_pickups = []
    for i in range(1, len(snaps)):
        diff = snaps[i]["otb_rooms"] - snaps[i-1]["otb_rooms"]
        all_pickups.append(diff)
    avg_expected = sum(all_pickups) / len(all_pickups) if all_pickups else 0.0

    # Katsayı hesabı
    if avg_expected > 0:
        ratio = avg_recent / avg_expected
    elif avg_recent > 0:
        ratio = 1.15
    elif avg_recent < 0:
        ratio = 0.90
    else:
        ratio = 1.0

    # Sınırla: 0.85 - 1.20
    multiplier = round(max(0.85, min(1.20, ratio)), 3)

    # Trend
    if ratio >= 1.0 + TREND_THRESH:
        trend = "accelerating"
    elif ratio <= 1.0 - TREND_THRESH:
        trend = "decelerating"
    else:
        trend = "stable"

    # Güven skoru (veri sayısına göre)
    confidence = round(min(1.0, len(snaps) / 10.0), 2)

    return {
        "multiplier":       multiplier,
        "avg_daily_pickup": round(avg_recent, 1),
        "expected_pickup":  round(avg_expected, 1),
        "trend":            trend,
        "confidence":       confidence,
    }


# ── PACE COMPARISON ───────────────────────────────────────────

def pace_comparison(cfg: dict, tenant_id: int, check_date: datetime.date,
                    compare_type: str = "last_week") -> dict:
    """
    Booking pace karşılaştırması.
    compare_type: 'last_week' | 'avg_30d'
    """
    today = datetime.date.today()
    days_out = (check_date - today).days

    snaps = db.get_snapshots_for_date(cfg, tenant_id, check_date, days_back=35)
    if not snaps:
        return {}

    # Bugünkü OTB
    current_snap = next((s for s in reversed(snaps) if s["snapshot_date"] == str(today)), None)
    if not current_snap:
        current_snap = snaps[-1] if snaps else None
    current_otb = current_snap["otb_rooms"] if current_snap else 0

    # Karşılaştırma OTB
    if compare_type == "last_week":
        prev_date = str(today - datetime.timedelta(days=7))
        prev_snap = next((s for s in snaps if s["snapshot_date"] == prev_date), None)
        compare_otb = prev_snap["otb_rooms"] if prev_snap else 0
    else:  # avg_30d
        last30 = [s["otb_rooms"] for s in snaps]
        compare_otb = int(sum(last30) / len(last30)) if last30 else 0

    pace_diff = current_otb - compare_otb
    pace_pct  = round(pace_diff / compare_otb * 100, 1) if compare_otb > 0 else 0.0

    if pace_pct >= TREND_THRESH * 100:
        trend = "accelerating"
    elif pace_pct <= -TREND_THRESH * 100:
        trend = "decelerating"
    else:
        trend = "stable"

    return {
        "current_otb": current_otb,
        "compare_otb": compare_otb,
        "pace_diff":   pace_diff,
        "pace_pct":    pace_pct,
        "trend":       trend,
        "days_out":    days_out,
    }


# ── PACE REPORT ───────────────────────────────────────────────

TREND_ICON = {
    "accelerating": "↑↑",
    "stable":       "→",
    "decelerating": "↓↓",
}

def generate_pace_report(cfg: dict, tenant_id: int,
                         start_date: datetime.date,
                         end_date:   datetime.date) -> list:
    """
    Tarih aralığı için detaylı pace raporu.
    """
    GUN = ["Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz"]
    today = datetime.date.today()
    rows  = db.get_pickup_summary(cfg, tenant_id, start_date, end_date)
    report = []
    for r in rows:
        try:
            cd = datetime.date.fromisoformat(r["check_date"])
        except Exception:
            continue
        occ   = r["occupancy_pct"]
        p1d   = r["pickup_1d"]
        p7d   = r["pickup_7d"]
        days_out = (cd - today).days

        # Trend
        if p1d > 3 and p7d > 10:
            trend = "accelerating"
        elif p1d <= 0 and p7d <= 2:
            trend = "decelerating"
        else:
            trend = "stable"

        # Aksiyon
        if occ >= 80 or (trend == "accelerating" and days_out > 3):
            action = "Fiyat artır"
            reason = f"Doluluk %{occ:.0f}" if occ >= 80 else "Pickup hızlanıyor"
        elif (trend == "decelerating" and days_out <= 7) or occ < 40:
            action = "Fiyat düşür"
            reason = "Son dakika — düşük talep" if days_out <= 3 else f"Pickup yavaşladı, doluluk %{occ:.0f}"
        else:
            action = "Koru"
            reason = "Dengeli talep"

        report.append({
            "check_date":    r["check_date"],
            "day_name":      GUN[cd.weekday()],
            "days_out":      days_out,
            "otb_rooms":     r["otb"],
            "occupancy_pct": occ,
            "pickup_1d":     p1d,
            "pickup_7d":     p7d,
            "trend":         trend,
            "trend_icon":    TREND_ICON[trend],
            "action":        action,
            "action_reason": reason,
        })
    return report


# ── PICKUP ALERTS ─────────────────────────────────────────────

def detect_pickup_alerts(cfg: dict, tenant_id: int,
                          start_date: datetime.date,
                          end_date:   datetime.date) -> list:
    """
    Pickup bazlı uyarı üret.
    """
    today  = datetime.date.today()
    rows   = db.get_pickup_summary(cfg, tenant_id, start_date, end_date)
    alerts = []

    for r in rows:
        try:
            cd = datetime.date.fromisoformat(r["check_date"])
        except Exception:
            continue
        days_out = (cd - today).days
        occ  = r["occupancy_pct"]
        p1d  = r["pickup_1d"]
        p7d  = r["pickup_7d"]
        otb  = r["otb"]
        total = r.get("total_rooms", TOTAL_ROOMS)

        # Pickup spike: normalin 2x+ üzerinde
        snaps = db.get_snapshots_for_date(cfg, tenant_id, cd, days_back=14)
        if len(snaps) >= 3:
            all_p = [snaps[i]["otb_rooms"] - snaps[i-1]["otb_rooms"] for i in range(1, len(snaps))]
            avg_normal = sum(all_p) / len(all_p) if all_p else 0
            if avg_normal > 0 and p1d >= avg_normal * 2.0 and p1d >= 5:
                alerts.append({
                    "alert_type": "pickup_spike",
                    "date_of_stay": cd,
                    "severity":   "warning",
                    "message":    (f"🔥 {cd.strftime('%d.%m.%Y')} için talep patlaması! "
                                   f"Pickup: +{p1d} oda (normal: +{avg_normal:.0f})"),
                })

        # Pickup drop: son 3 gün sıfır/negatif
        if len(snaps) >= 3:
            last3 = [snaps[i]["otb_rooms"] - snaps[i-1]["otb_rooms"] for i in range(-3, 0) if i < len(snaps)]
            if all(p <= 0 for p in last3) and days_out > 3:
                alerts.append({
                    "alert_type": "pickup_drop",
                    "date_of_stay": cd,
                    "severity":   "warning",
                    "message":    (f"⚠ {cd.strftime('%d.%m.%Y')} için pickup durdu. "
                                   f"Son 3 gün: 0 oda. Promosyon düşünün."),
                })

        # High occupancy approaching
        if occ >= 80 and days_out >= 7:
            alerts.append({
                "alert_type": "high_occ_upcoming",
                "date_of_stay": cd,
                "severity":   "info",
                "message":    (f"💰 {cd.strftime('%d.%m.%Y')} %{occ:.0f} dolu, "
                               f"{days_out} gün kaldı — fiyat artırma fırsatı"),
            })

        # Last minute low
        if days_out <= 3 and occ < 40:
            alerts.append({
                "alert_type": "last_minute_low",
                "date_of_stay": cd,
                "severity":   "critical",
                "message":    (f"🚨 {cd.strftime('%d.%m.%Y')} {days_out} güne kala "
                               f"%{occ:.0f} dolu — son dakika kampanyası"),
            })

    return alerts


# ── OPERA PMS PDF PARSER ──────────────────────────────────────

def parse_opera_pdf(pdf_path: str) -> list:
    """
    Opera PMS 'History and Forecast' PDF raporunu okuyup OTB verisi döner.
    Döner: [{"check_date": date, "otb_rooms": int, "otb_revenue": float, "adr": float}, ...]

    PDF satır formatı:
      16.03.26 Mon 29 15 0 1 29 0 0 0 47.54% 80,208.01 2,765.79 44 0 0 47
      ^date    ^day ^OTB                ^occ%  ^revenue  ^adr
    """
    try:
        import pdfplumber
    except ImportError:
        raise RuntimeError("pdfplumber yüklü değil: pip install pdfplumber")

    import re
    DATE_RE = re.compile(
        r'^(\d{2}\.\d{2}\.\d{2})\s+\w{2,4}\s+(\d+)'   # tarih gün otb
        r'(?:\s+\d+){7}'                                 # 7 sütun atla
        r'\s+([\d]+[\.,]?\d*)%'                          # occ%
        r'\s+([\d,\.]+)'                                 # room revenue
        r'\s+([\d,\.]+)'                                 # ADR
    )

    results = []
    skipped = []
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            text = page.extract_text() or ""
            for line in text.splitlines():
                stripped = line.strip()
                m = DATE_RE.match(stripped)
                if not m:
                    # Tarih ile başlayan satırları logla
                    if stripped and stripped[:2].isdigit() and len(stripped) > 5 and stripped[2] == '.':
                        skipped.append(stripped[:60])
                    continue
                try:
                    check_date  = datetime.datetime.strptime(m.group(1), "%d.%m.%y").date()
                    otb_rooms   = int(m.group(2))
                    occ_pct     = float(m.group(3).replace(",", "."))
                    revenue_s   = m.group(4).replace(",", "")
                    adr_s       = m.group(5).replace(",", "")
                    otb_revenue = float(revenue_s)
                    adr         = float(adr_s)
                    total_rooms  = round(otb_rooms * 100 / occ_pct) if occ_pct else TOTAL_ROOMS
                    results.append({
                        "check_date":   check_date,
                        "otb_rooms":    otb_rooms,
                        "total_rooms":   total_rooms,
                        "occ_pct":      occ_pct,
                        "otb_revenue":  otb_revenue,
                        "adr":          adr,
                        "source":       "opera_pdf",
                    })
                except Exception as exc:
                    skipped.append(f"PARSE_ERR {stripped[:60]}: {exc}")
                    continue

    return results, skipped
