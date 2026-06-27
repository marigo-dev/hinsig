# Hinsig — Otel Fiyat Takip ve Öneri Sistemi (Revize)
# Önceki: trivago_bot_v8.py
# ============================================================
#  Hinsig v9.1
#  Ibis Styles Ankara — Ankara Otel Piyasası
#
#  Özellikler:
#    - Trivago'dan canlı fiyat çekme (Selenium)
#    - Kural tabanlı fiyat öneri motoru
#    - Fiyat değişim uyarısı
#    - Otomatik zamanlama
#    - Sold-out / redirect doğrulama
#
#  Gereksinimler:
#    pip install selenium webdriver-manager
# ============================================================

import time
import datetime
import re
import os
import logging
import db as _db
import pipeline as _pipeline
import analytics as _analytics
import alerts as _alerts
import recommender as _recommender
import pickup as _pickup

import sys
import threading
import json
try:
    import requests as _requests
    REQUESTS_OK = True
except ImportError:
    REQUESTS_OK = False

try:
    import undetected_chromedriver as _uc
    UC_OK = True
except ImportError:
    UC_OK = False

try:
    from bs4 import BeautifulSoup as _BS
    BS4_OK = True
except ImportError:
    BS4_OK = False

try:
    import openpyxl as _openpyxl
    XLSX_OK = True
except ImportError:
    XLSX_OK = False

try:
    import matplotlib
    import matplotlib.ticker
    matplotlib.use("TkAgg")
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    MPLOT_OK = True
except ImportError:
    MPLOT_OK = False
import tkinter as tk
from tkinter import ttk
from tkinter.scrolledtext import ScrolledText
from tkinter import messagebox

try:
    import gspread
    GSPREAD_OK = True
except ImportError:
    GSPREAD_OK = False

try:
    from selenium import webdriver
    from selenium.webdriver.common.by import By
    from selenium.webdriver.chrome.service import Service as ChromeService
    from selenium.webdriver.support.ui import WebDriverWait
    from selenium.webdriver.support import expected_conditions as EC
    from webdriver_manager.chrome import ChromeDriverManager
    SELENIUM_OK = True
except ImportError:
    SELENIUM_OK = False

# ============================================================
#  AYARLAR
# ============================================================

SHEET_ID               = "1vv2sF1z08Ez4kmoCRw9NDHxT3WN1J09EonkRpoQyKsI"
FIYAT_SHEET            = "Sayfa1"
AUTO_REFRESH_MINUTES   = 60
MAX_RETRIES            = 2
WAIT_TIMEOUT           = 20
PRICE_CHANGE_THRESHOLD = 200       # TL

# ============================================================
#  KURAL MOTORU AYARLARI
# ============================================================

# Asla bu fiyatın altına inme (TL)
# Veri: ort. ADR 2.897 TL, bireysel min ~2.554 TL (12.02.26)
TABAN_FIYAT = 2500

# Rakip maksimumunun kaç katına kadar çıkılabilir
TAVAN_KATSAYI = 1.05

# Birincil rakip — fiyat bu otelin altında konumlanır
# Anemon bulunamazsa genel rakip ortalamasına fallback yapılır
ANEMON_ADI   = "Anemon Kent Ankara"
ANEMON_HEDEF = 0.95   # Anemon fiyatının %95'i hedeflenir (~%5 altı)

# Fallback: Anemon yoksa rakip ortalamasının bu oranı alınır
MARKA_HEDEF = 0.93

# Doluluk eşiği → katsayı (yüksekten düşüğe)
# Bu otelin genel ortalaması ~%59 — eşikler buna göre ayarlandı
OCC_ESIKLER = [
    (85, 1.25),  # Kritik dolu → +%25  (bu otel için %85+ nadirdir)
    (75, 1.15),  # Yüksek      → +%15
    (65, 1.08),  # İyi         → +%8   (ortalamanın üstü)
    (55, 1.03),  # Normal      → +%3   (otelin normal bölgesi ~%59)
    (45, 1.00),  # Nötr
    (35, 0.95),  # Düşük       → -%5
    (25, 0.90),  # Çok düşük   → -%10
    (0,  0.85),  # Kritik düşük→ -%15
]

# Gün katsayıları — Gerçek PMS verisi (01.01.26–12.03.26, 71 gün):
#   Cum.tesi %67.9 > Perşembe %64.8 > Çarş. %62.6 > Salı %58.4 >
#   Cuma %56.4 > Pazar %55.2* > Pazartesi %44.8
#   (*Pazar: tur grubu etkisiyle şişmiş — bireysel retail talep daha düşük)
#   Not: Cuma iş seyahatçisi ÇIKIŞ günü — beklenenin altında kaldı
GUN_KATSAYI = {
    0: 0.93,   # Pazartesi  → Ort. %44.8 — haftanın en düşük günü
    1: 1.02,   # Salı       → Ort. %58.4 — orta; en yüksek ADR (3.064 TL)
    2: 1.05,   # Çarşamba   → Ort. %62.6 — iyi
    3: 1.10,   # Perşembe   → Ort. %64.8 — 2. en yoğun gün
    4: 1.00,   # Cuma       → Ort. %56.4 — iş seyahatçisi çıkış günü, değişken
    5: 1.12,   # Cumartesi  → Ort. %67.9 — haftanın zirvesi
    6: 0.95,   # Pazar      → Bireysel retail düşük; tur grubu Trivago dışı ayrı kontrat
}

GUN_ADLARI = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]

# ============================================================
#  OTEL LİSTESİ
# ============================================================

HOTEL_DEFS = [
    {"name": "Ibis Styles Ankara",       "id": "100-41442660",  "slug": "otel-ibis-styles-ankara",                    "our_hotel": True},
    {"name": "Mercure Kızılay",          "id": "100-4048474",   "slug": "otel-mercure-ankara-k%C4%B1z%C4%B1lay",      "our_hotel": False},
    {"name": "The Wings / Neva Palas",   "id": "100-80302",     "slug": "the-wings-hotels-neva-palas-ankara",         "our_hotel": False},
    {"name": "Anemon Kent Ankara",       "id": "100-3554146",   "slug": "anemon-kent-ankara-otel",                    "our_hotel": False},
    {"name": "Holiday Inn Kavaklıdere",  "id": "100-2282300",   "slug": "otel-holiday-inn-ankara-kavaklidere-by-ihg", "our_hotel": False},
    {"name": "Demora Hotel Ankara",      "id": "100-2432156",   "slug": "demora-hotel-ankara",                        "our_hotel": False},
    {"name": "Q Hotel Ankara",           "id": "100-12853012",  "slug": "q-hotel-ankara",                             "our_hotel": False},
]

def build_hotel_list(target_date: datetime.date = None):
    """
    HOTEL_DEFS'ten Trivago URL listesi üretir.
    target_date=None → bugün (varsayılan, geriye uyumlu).
    """
    if target_date is None:
        target_date = datetime.date.today()
    checkout = target_date + datetime.timedelta(days=1)
    dp = f"dr-{target_date.strftime('%Y%m%d')}-{checkout.strftime('%Y%m%d')}-s"
    hotels = []
    for i, h in enumerate(HOTEL_DEFS):
        url = (f"https://www.trivago.com.tr/tr/lm/{h['slug']}"
               f"?search={h['id']};{dp};drs-40;rc-1-1")
        hotels.append({"name": h["name"], "url": url, "id": h["id"],
                        "row": i + 2, "our_hotel": h["our_hotel"]})
    return hotels, dp

# ============================================================
#  FİYAT TEMİZLEME
# ============================================================

def temizle_fiyat(raw: str) -> str:
    if not raw or raw in ("HATA", "Müsait değil"):
        return raw
    m = re.search(r"([\d.,]+)\s*(TL|₺|\$|€|USD|EUR)", raw, re.IGNORECASE)
    if m:
        sayi_str = m.group(1).replace(".", "").replace(",", "")
        try:
            return f"{int(sayi_str):,} TL".replace(",", ".")
        except Exception:
            return m.group(0)
    m = re.search(r"[\d.,]{3,}", raw)
    if m:
        sayi_str = m.group(0).replace(".", "").replace(",", "")
        try:
            val = int(sayi_str)
            if val > 0:
                return f"{val:,} TL".replace(",", ".")
        except Exception:
            pass
    return raw

def parse_price_int(s: str):
    """Fiyat stringinden int çıkarır. Başarısızsa None döner."""
    if not s or s in ("HATA", "Müsait değil"):
        return None
    try:
        val = int(re.sub(r"[^\d]", "", s))
        return val if val > 0 else None
    except Exception:
        return None

# ============================================================
#  KURAL MOTORU
# ============================================================

def fiyat_oneri_hesapla(prices: dict, doluluk: int, taban: int,
                        pickup_data: dict = None,
                        hedef_tarih: datetime.date = None,
                        anemon_ref: int = None) -> dict:
    """
    Kural tabanlı fiyat önerisi hesaplar.

    prices      : {otel_adı: fiyat_str}
    doluluk     : 0-100 int
    taban       : int TL — minimum fiyat
    hedef_tarih : hangi güne göre hesaplanacak (None → bugün)
    anemon_ref  : Anemon DOLU/yok ise kullanılacak son bilinen fiyat (DB'den)

    Döndürür:
      oneri, bizim, anemon_fiyat, rakip_ort, rakip_min, rakip_min_otel,
      rakip_max, rakip_max_otel, konum_pct,
      faktorler [(etiket, delta_pct, renk)],
      uyarilar [str]
    """
    OUR_NAME = "Ibis Styles Ankara"

    our_val   = parse_price_int(prices.get(OUR_NAME, ""))
    comp_vals = {
        name: parse_price_int(p)
        for name, p in prices.items()
        if name != OUR_NAME and parse_price_int(p)
    }

    if not comp_vals and anemon_ref is None:
        return None

    rakip_ort      = int(sum(comp_vals.values()) / len(comp_vals)) if comp_vals else 0
    rakip_min_otel = min(comp_vals, key=comp_vals.get) if comp_vals else None
    rakip_max_otel = max(comp_vals, key=comp_vals.get) if comp_vals else None
    rakip_min      = comp_vals[rakip_min_otel] if rakip_min_otel else 0
    rakip_max      = comp_vals[rakip_max_otel] if rakip_max_otel else 0

    faktorler = []

    # — Hedef fiyat: Anemon her zaman birincil referans
    # Önce anlık veri, yoksa DB'den gelen son bilinen fiyat (anemon_ref)
    anemon_val  = comp_vals.get(ANEMON_ADI)
    anemon_used = anemon_val or anemon_ref

    if anemon_val:
        hedef         = anemon_val * ANEMON_HEDEF
        referans_txt  = f"Anemon {anemon_val:,} TL → hedef -%{int((1-ANEMON_HEDEF)*100)}".replace(",", ".")
        referans_renk = "blue"
    elif anemon_ref:
        hedef         = anemon_ref * ANEMON_HEDEF
        referans_txt  = f"Anemon (son bilinen) {anemon_ref:,} TL → hedef -%{int((1-ANEMON_HEDEF)*100)}".replace(",", ".")
        referans_renk = "blue"
    elif comp_vals:
        hedef         = rakip_ort * MARKA_HEDEF
        referans_txt  = f"Anemon yok — rakip ort. {rakip_ort:,} TL".replace(",", ".")
        referans_renk = "orange"
    else:
        return None
    faktorler.append((referans_txt, 0, referans_renk))

    # — Doluluk katsayısı
    occ_mult = 0.85
    for esik, mult in OCC_ESIKLER:
        if doluluk >= esik:
            occ_mult = mult
            break
    delta_occ = (occ_mult - 1) * 100
    faktorler.append((
        f"Doluluk %{doluluk}",
        delta_occ,
        "green" if occ_mult >= 1.08 else ("orange" if occ_mult >= 1.0 else "red")
    ))

    # — Gün katsayısı (hedef_tarih verilmişse o günü, yoksa bugünü kullan)
    bugun    = hedef_tarih if hedef_tarih else datetime.date.today()
    gun_mult = GUN_KATSAYI[bugun.weekday()]
    delta_gun = (gun_mult - 1) * 100
    faktorler.append((
        GUN_ADLARI[bugun.weekday()],
        delta_gun,
        "green" if gun_mult >= 1.05 else ("muted" if gun_mult >= 1.0 else "red")
    ))

    # — Pickup katsayısı (veri varsa)
    pickup_mult = 1.0
    if pickup_data and pickup_data.get("confidence", 0) > 0.3:
        pickup_mult = pickup_data["multiplier"]
        delta_pickup = (pickup_mult - 1) * 100
        trend_lbl = {"accelerating": "Hızlanıyor ↑",
                     "stable":       "Stabil →",
                     "decelerating": "Yavaşlıyor ↓"}.get(pickup_data.get("trend","stable"), "?")
        faktorler.append((
            f"Pickup ({trend_lbl})",
            delta_pickup,
            "green" if pickup_mult >= 1.05 else ("orange" if pickup_mult >= 0.98 else "red")
        ))

    # — Hesap
    oneri_raw = hedef * occ_mult * gun_mult * pickup_mult
    oneri_raw = max(oneri_raw, taban)
    oneri_raw = min(oneri_raw, rakip_max * TAVAN_KATSAYI)
    oneri     = int(round(oneri_raw / 50) * 50)

    # — Konumlandırma: Anemon'a göre (yoksa rakip ort.)
    ref_price = anemon_used or (rakip_ort if rakip_ort else None)
    konum_pct = round(our_val / ref_price * 100, 1) if (our_val and ref_price) else None

    # — Uyarılar
    uyarilar = []
    if our_val:
        if our_val <= rakip_min:
            uyarilar.append(
                f"En ucuz siz siniz ({our_val:,} TL) — fiyat artırma fırsatı".replace(",", "."))
        elif our_val >= rakip_max:
            uyarilar.append("Piyasanın en pahalısı sizsiniz — rezervasyon riski")

        diff = oneri - our_val
        if diff >= 200:
            uyarilar.append(
                f"Fiyatınızı {diff:,} TL artırmanızı öneririz".replace(",", "."))
        elif diff <= -200:
            uyarilar.append(
                f"Fiyatınızı {abs(diff):,} TL düşürmenizi öneririz".replace(",", "."))
        else:
            uyarilar.append("Mevcut fiyatınız öneriye yakın — değişiklik gerekmeyebilir")

    if doluluk >= 80:
        uyarilar.append(f"Yüksek doluluk (%{doluluk}) — fiyat baskısı uygulayabilirsiniz")
    elif doluluk < 35:
        uyarilar.append(f"Düşük doluluk (%{doluluk}) — promosyon veya son dakika indirimi düşünülebilir")

    if gun_mult >= 1.10:
        uyarilar.append("Cuma günü yüksek talep beklenir — erken rezervasyon avantajı")
    elif gun_mult < 0.95:
        uyarilar.append("Pazar günü talep düşük — esnek fiyatlandırma önerilebilir")

    return {
        "oneri":           oneri,
        "bizim":           our_val,
        "anemon_fiyat":    anemon_used,   # Anemon referans fiyatı (anlık veya son bilinen)
        "rakip_ort":       rakip_ort,
        "rakip_min":       rakip_min,
        "rakip_min_otel":  rakip_min_otel,
        "rakip_max":       rakip_max,
        "rakip_max_otel":  rakip_max_otel,
        "konum_pct":       konum_pct,
        "faktorler":       faktorler,
        "uyarilar":        uyarilar,
    }

# ============================================================
#  SELENIUM
# ============================================================

_prev_prices: dict = {}

def _fold_tr_text(text: str) -> str:
    if not text:
        return ""
    table = str.maketrans({
        "\u00fc": "u", "\u00dc": "u",
        "\u0131": "i", "I": "i", "\u0130": "i",
        "\u015f": "s", "\u015e": "s",
        "\u011f": "g", "\u011e": "g",
        "\u00f6": "o", "\u00d6": "o",
        "\u00e7": "c", "\u00c7": "c",
    })
    return text.translate(table).lower()

def _selected_date_soldout_text(driver, expected_terms=None) -> str:
    """
    Alternative date suggestions may contain prices; when the selected-date
    card is unavailable, those prices must not be used for this scrape.
    """
    try:
        sold_cards = driver.execute_script(
            """
            const nodes = Array.from(document.querySelectorAll(
              '[data-testid="deal-not-available"], [data-testid="no-deal-available-button"]'
            ));
            const cards = [];
            for (const node of nodes) {
              let card = node;
              for (let i = 0; i < 12 && card; i += 1) {
                const hasName = !!card.querySelector('[data-testid="item-name-link"], [itemprop="name"]');
                const hasSold = !!card.querySelector('[data-testid="deal-not-available"], [data-testid="no-deal-available-button"]');
                if (hasName && hasSold) break;
                card = card.parentElement;
              }
              cards.push((card || node).innerText || node.innerText || '');
            }
            return cards;
            """
        ) or []
    except Exception:
        sold_cards = []

    if not sold_cards:
        return ""

    expected_terms = [t for t in (expected_terms or []) if t]
    for text in sold_cards:
        folded = _fold_tr_text(text)
        if not expected_terms or any(term in folded for term in expected_terms):
            return text
    return ""

def _expected_hotel_card_info(driver, expected_terms=None, expected_hotel_id="") -> dict:
    clean_id = expected_hotel_id.split("-", 1)[-1] if expected_hotel_id and "-" in expected_hotel_id else expected_hotel_id
    try:
        return driver.execute_script(
            """
            const terms = arguments[0] || [];
            const cleanId = arguments[1] || '';
            const fold = (value) => (value || '')
              .toLowerCase()
              .replaceAll('ü', 'u').replaceAll('ı', 'i').replaceAll('i̇', 'i')
              .replaceAll('ş', 's').replaceAll('ğ', 'g')
              .replaceAll('ö', 'o').replaceAll('ç', 'c');
            const matches = (text) => !terms.length || terms.some((term) => fold(text).includes(term));
            const links = Array.from(document.querySelectorAll(
              '[data-testid="item-name-link"], [itemprop="name"], a[href*="/tr/srl/"], a[href*="/tr/lm/"]'
            ));
            for (const link of links) {
              const href = link.getAttribute('href') || '';
              const nameText = link.innerText || link.textContent || '';
              if (cleanId && href.includes(cleanId) || matches(nameText)) {
                let card = link;
                for (let i = 0; i < 14 && card; i += 1) {
                  const hasName = !!card.querySelector('[data-testid="item-name-link"], [itemprop="name"]');
                  const hasPrice = !!card.querySelector('[data-testid="recommended-price"]');
                  const hasSold = !!card.querySelector('[data-testid="deal-not-available"], [data-testid="no-deal-available-button"]');
                  if (hasName && (hasPrice || hasSold)) break;
                  card = card.parentElement;
                }
                card = card || link;
                const soldNode = card.querySelector('[data-testid="deal-not-available"], [data-testid="no-deal-available-button"]');
                const priceNode = card.querySelector('[data-testid="recommended-price"]');
                return {
                  found: true,
                  soldOut: !!soldNode,
                  priceText: priceNode ? (priceNode.innerText || priceNode.textContent || '') : '',
                  priceInSuggestion: priceNode ? !!priceNode.closest('[data-testid="date-suggestions"], [data-testid="horizontal-scroll-row"]') : false,
                  cardText: (card.innerText || '').slice(0, 1800)
                };
              }
            }
            return {found: false, soldOut: false, priceText: '', priceInSuggestion: false, cardText: ''};
            """,
            expected_terms or [],
            clean_id or "",
        ) or {}
    except Exception:
        return {}

def scrape_price_with_retry(driver, wait, url,
                            expected_hotel_name="", expected_hotel_id="",
                            retries=MAX_RETRIES):
    """Returns (price_or_msg, status, note)
    status: OK | LOW_AVAIL | SOLD_OUT | REDIRECTED | WRONG_HOTEL | NO_PRICE | ERROR"""
    PRICE_SEL    = 'div[data-testid="recommended-price"]'
    SOLD_XPATH   = ('//h3[contains(text(),'
                    '"Bu konaklama, seçtiğiniz tarihler için müsait değil")]')
    SOLD_CSS     = "h3.tODn3R.Vw8Twc.eDxTx6"
    SOLD_KEYWORDS = [
        "müsait değil",
        "musait degil",
        "seçtiğiniz tarihler için müsait değil",
        "not available",
        "sold out",
        "tükendi",
        "tukendi",
        "uygun değil",
        "uygun degil",
    ]
    LOW_XPATHS   = [
        '//*[contains(translate(text(),"ABCDEFGHIJKLMNOPQRSTUVWXYZ","abcdefghijklmnopqrstuvwxyz"),"son") and contains(text(),"oda")]',
        '//*[contains(text(),"Sınırlı müsaitlik")]',
        '//*[contains(text(),"az oda")]',
    ]
    # Otel adından keyword çıkar (doğrulama için)
    name_keyword = expected_hotel_name.split("/")[0].split()[0].lower() if expected_hotel_name else ""
    expected_terms = [
        _fold_tr_text(part)
        for part in expected_hotel_name.replace("/", " ").replace("-", " ").split()
        if len(part) > 2 and part.lower() not in {"hotel", "otel", "the", "ankara"}
    ] or ([name_keyword] if name_keyword else [])
    other_hotel_terms = [
        h["name"].replace("/", " ").replace("-", " ").lower()
        for h in HOTEL_DEFS
        if h.get("name") != expected_hotel_name
    ]

    for attempt in range(retries + 1):
        try:
            if attempt > 0:
                time.sleep(3)
            driver.get(url)
            try:
                wait.until(EC.presence_of_element_located((By.TAG_NAME, "body")))
            except Exception:
                pass

            # Doğrulama 1: Sold-out banner
            try:
                card_info = _expected_hotel_card_info(driver, expected_terms, expected_hotel_id)
                if card_info.get("found") and card_info.get("soldOut"):
                    note = "Beklenen otelin kartinda musait degil bilgisi bulundu"
                    logging.info(f"[VALIDATION] {expected_hotel_name}: SOLD_OUT - {note}")
                    return "Müsait değil", "SOLD_OUT", note
                sold_text = _selected_date_soldout_text(driver, expected_terms)
                if sold_text:
                    note = "Secilen tarih icin musait degil karti bulundu"
                    logging.info(f"[VALIDATION] {expected_hotel_name}: SOLD_OUT - {note}")
                    return "Müsait değil", "SOLD_OUT", note
                sold_h3 = driver.find_element(By.CSS_SELECTOR, SOLD_CSS)
                if "musait degil" in _fold_tr_text(sold_h3.text):
                    note = "Müsait değil h3 etiketi bulundu"
                    logging.info(f"[VALIDATION] {expected_hotel_name}: SOLD_OUT - {note}")
                    return "Müsait değil", "SOLD_OUT", note
            except Exception:
                pass
            try:
                driver.find_element(By.XPATH, SOLD_XPATH)
                note = "Sold-out banner bulundu"
                logging.info(f"[VALIDATION] {expected_hotel_name}: SOLD_OUT - {note}")
                return "Müsait değil", "SOLD_OUT", note
            except Exception:
                pass
            try:
                body_text = _fold_tr_text(driver.find_element(By.TAG_NAME, "body").text)
                folded_keywords = [_fold_tr_text(keyword) for keyword in SOLD_KEYWORDS]
                has_many_cards = driver.execute_script(
                    'return document.querySelectorAll(\'[data-testid="item-name-link"], [itemprop="name"]\').length > 1'
                )
                if not has_many_cards and any(keyword in body_text for keyword in folded_keywords):
                    note = "Sayfada müsait değil metni bulundu"
                    logging.info(f"[VALIDATION] {expected_hotel_name}: SOLD_OUT - {note}")
                    return "Müsait değil", "SOLD_OUT", note
            except Exception:
                pass

            # Doğrulama 2: URL'de beklenen otel ID'si var mı?
            if expected_hotel_id:
                current_url = driver.current_url
                clean_id = expected_hotel_id.split("-", 1)[-1] if "-" in expected_hotel_id else expected_hotel_id
                if clean_id not in current_url and expected_hotel_id not in current_url:
                    note = f"URL yönlendirmesi: beklenen={expected_hotel_id}"
                    logging.warning(f"[VALIDATION] {expected_hotel_name}: REDIRECTED - {note}")
                    return "Müsait değil", "REDIRECTED", note

            # Doğrulama 3: Sayfa başlığında otel adı keyword'ü var mı?
            if name_keyword:
                page_title = ""
                try:
                    h1 = driver.find_element(By.TAG_NAME, "h1")
                    page_title = h1.text.lower()
                except Exception:
                    pass
                if not page_title:
                    try:
                        hn = driver.find_element(By.CSS_SELECTOR, '[data-testid="hotel-name"]')
                        page_title = hn.text.lower()
                    except Exception:
                        pass
                if page_title and name_keyword not in page_title:
                    note = f"Başlık uyuşmuyor: '{page_title[:60]}'"
                    logging.warning(f"[VALIDATION] {expected_hotel_name}: WRONG_HOTEL - {note}")
                    return "Müsait değil", "WRONG_HOTEL", note

            card_info = _expected_hotel_card_info(driver, expected_terms, expected_hotel_id)
            if card_info.get("found"):
                if card_info.get("soldOut"):
                    note = "Beklenen otelin kartinda musait degil bilgisi bulundu"
                    logging.info(f"[VALIDATION] {expected_hotel_name}: SOLD_OUT - {note}")
                    return "Müsait değil", "SOLD_OUT", note
                if card_info.get("priceInSuggestion"):
                    note = "Beklenen otel fiyati alternatif tarih onerisi bolumunde"
                    logging.warning(f"[VALIDATION] {expected_hotel_name}: NO_PRICE - {note}")
                    return "Müsait değil", "NO_PRICE", note
                scoped_price = temizle_fiyat((card_info.get("priceText") or "").strip())
                if scoped_price:
                    for xpath in LOW_XPATHS:
                        try:
                            warn_el = driver.find_element(By.XPATH, xpath)
                            warn_txt = warn_el.text.strip()
                            if warn_txt:
                                return scoped_price, "LOW_AVAIL", warn_txt
                        except Exception:
                            pass
                    return scoped_price, "OK", ""
                note = "Beklenen otelin kartinda secilen tarih fiyati bulunamadi"
                logging.warning(f"[VALIDATION] {expected_hotel_name}: NO_PRICE - {note}")
                return "Müsait değil", "NO_PRICE", note

            if expected_terms:
                has_any_result_card = driver.execute_script(
                    'return document.querySelectorAll(\'[data-testid="item-name-link"], [itemprop="name"]\').length > 0'
                )
                if has_any_result_card:
                    note = "Beklenen otel karti bulunamadi; sayfa geneli fiyat alinmadi"
                    logging.warning(f"[VALIDATION] {expected_hotel_name}: NO_PRICE - {note}")
                    return "Müsait değil", "NO_PRICE", note

            el  = wait.until(EC.visibility_of_element_located(
                (By.CSS_SELECTOR, PRICE_SEL)))
            try:
                card_info = _expected_hotel_card_info(driver, expected_terms, expected_hotel_id)
                if card_info.get("found"):
                    if card_info.get("soldOut"):
                        note = "Beklenen otelin kartinda musait degil bilgisi bulundu"
                        logging.info(f"[VALIDATION] {expected_hotel_name}: SOLD_OUT - {note}")
                        return "Müsait değil", "SOLD_OUT", note
                    scoped_price = temizle_fiyat((card_info.get("priceText") or "").strip())
                    if scoped_price and not card_info.get("priceInSuggestion"):
                        return scoped_price, "OK", ""
                    note = "Beklenen otel kartinda secilen tarih fiyati yok"
                    logging.warning(f"[VALIDATION] {expected_hotel_name}: NO_PRICE - {note}")
                    return "Müsait değil", "NO_PRICE", note
                if expected_terms:
                    has_any_result_card = driver.execute_script(
                        'return document.querySelectorAll(\'[data-testid="item-name-link"], [itemprop="name"]\').length > 0'
                    )
                    if has_any_result_card:
                        note = "Beklenen otel karti bulunamadi; sayfa geneli fiyat alinmadi"
                        logging.warning(f"[VALIDATION] {expected_hotel_name}: NO_PRICE - {note}")
                        return "Müsait değil", "NO_PRICE", note

                price_in_date_suggestion = driver.execute_script(
                    """
                    const el = arguments[0];
                    return !!el.closest('[data-testid="date-suggestions"], [data-testid="horizontal-scroll-row"]');
                    """,
                    el,
                )
                if price_in_date_suggestion:
                    note = "Fiyat alternatif tarih onerisi bolumunde"
                    logging.warning(f"[VALIDATION] {expected_hotel_name}: NO_PRICE - {note}")
                    return "Müsait değil", "NO_PRICE", note

                sold_text = _selected_date_soldout_text(driver, expected_terms)
                if sold_text:
                    note = "Secilen tarih icin musait degil karti bulundu"
                    logging.info(f"[VALIDATION] {expected_hotel_name}: SOLD_OUT - {note}")
                    return "Müsait değil", "SOLD_OUT", note

                nearest_text = driver.execute_script(
                    """
                    const el = arguments[0];
                    let node = el;
                    let best = '';
                    for (let i = 0; i < 8 && node; i += 1) {
                        const text = (node.innerText || '').toLowerCase();
                        if (text.length > best.length) best = text;
                        node = node.parentElement;
                    }
                    return best.slice(0, 1500);
                    """,
                    el,
                )
                nearest_text = _fold_tr_text(nearest_text)
                price_card_has_expected = any(term and term in nearest_text for term in expected_terms)
                price_card_has_other_hotel = any(_fold_tr_text(term) in nearest_text for term in other_hotel_terms)
                if price_card_has_other_hotel and not price_card_has_expected:
                    note = "Fiyat beklenen otelin kartinda degil"
                    logging.warning(f"[VALIDATION] {expected_hotel_name}: NO_PRICE - {note}")
                    return "Müsait değil", "NO_PRICE", note
            except Exception:
                pass
            txt = temizle_fiyat(el.text.strip())
            if txt:
                for xpath in LOW_XPATHS:
                    try:
                        warn_el = driver.find_element(By.XPATH, xpath)
                        warn_txt = warn_el.text.strip()
                        if warn_txt:
                            return txt, "LOW_AVAIL", warn_txt
                    except Exception:
                        pass
                return txt, "OK", ""
        except Exception:
            try:
                driver.find_element(By.XPATH, SOLD_XPATH)
                note = "Sold-out banner (except path)"
                logging.info(f"[VALIDATION] {expected_hotel_name}: SOLD_OUT - {note}")
                return "Müsait değil", "SOLD_OUT", note
            except Exception:
                pass
            try:
                sold_text = _selected_date_soldout_text(driver, expected_terms)
                if sold_text:
                    note = "Secilen tarih icin musait degil karti bulundu (except path)"
                    logging.info(f"[VALIDATION] {expected_hotel_name}: SOLD_OUT - {note}")
                    return "Müsait değil", "SOLD_OUT", note
            except Exception:
                pass
            try:
                body_text = _fold_tr_text(driver.find_element(By.TAG_NAME, "body").text)
                folded_keywords = [_fold_tr_text(keyword) for keyword in SOLD_KEYWORDS]
                has_many_cards = driver.execute_script(
                    'return document.querySelectorAll(\'[data-testid="item-name-link"], [itemprop="name"]\').length > 1'
                )
                if not has_many_cards and any(keyword in body_text for keyword in folded_keywords):
                    note = "Müsait değil metni (except path)"
                    logging.info(f"[VALIDATION] {expected_hotel_name}: SOLD_OUT - {note}")
                    return "Müsait değil", "SOLD_OUT", note
            except Exception:
                pass
    return "HATA", "ERROR", ""

def scrape_hotels_rating(driver, hotel_name):
    """Google Maps'te otel adıyla arama yapıp puan ve yorum sayısını çeker."""
    try:
        import urllib.parse
        # "The Wings / Neva Palas" gibi isimlerde "/" den önceki kısmı al
        clean_name = hotel_name.split("/")[0].strip()
        query = urllib.parse.quote(clean_name + " Ankara otel")
        driver.get(f"https://www.google.com/maps/search/{query}?hl=tr")

        # Sayfa yüklenene kadar bekle
        try:
            WebDriverWait(driver, 10).until(
                EC.presence_of_element_located((By.TAG_NAME, "body"))
            )
        except Exception:
            pass
        time.sleep(3)

        # Eğer arama listesi gösterildiyse ilk sonuca tıkla
        try:
            first = WebDriverWait(driver, 5).until(
                EC.element_to_be_clickable(
                    (By.XPATH, '//a[contains(@href,"/maps/place/")]'))
            )
            first.click()
            time.sleep(3)
        except Exception:
            pass

        score = None
        count = None

        # 1. DENEME: Google Maps'in bilinen CSS sınıfları
        # Puan genellikle class="fontDisplayLarge" veya "MW4etd" içinde
        for sel in ["span.MW4etd", "div.fontDisplayLarge",
                    "span[jslog*='review'] span",
                    "div.F7nice span[aria-hidden='true']"]:
            try:
                el = driver.find_element(By.CSS_SELECTOR, sel)
                txt = el.text.strip().replace(",", ".")
                if re.match(r"^[1-5](\.\d)?$", txt):
                    score = txt
                    break
            except Exception:
                pass

        # Yorum sayısı genellikle class="UY7F9" ya da "F7nice" içinde
        for sel in ["span.UY7F9", "div.F7nice span[aria-label]",
                    "button[jsaction*='review'] span",
                    "span[aria-label*='yorum']", "span[aria-label*='review']"]:
            try:
                el = driver.find_element(By.CSS_SELECTOR, sel)
                aria = el.get_attribute("aria-label") or ""
                txt  = el.text.strip()
                # aria-label içinden sayı çek ("1.234 yorum" gibi)
                m = re.search(r"([\d.,]+)", aria or txt)
                if m:
                    count = m.group(1).replace(".", "").replace(",", "")
                    break
            except Exception:
                pass

        # 2. DENEME: Eğer CSS sınıfları bulunamazsa ham metne regex uygula
        if not score or not count:
            body = driver.find_element(By.TAG_NAME, "body").text
            if not score:
                for pat in [r"\b([1-5][,\.]\d)\b", r"\b([1-5])\s*/\s*5\b"]:
                    m = re.search(pat, body[:3000])
                    if m:
                        candidate = m.group(1).replace(",", ".")
                        # Koordinat veya yıl değil, gerçek puan olduğunu doğrula
                        val = float(candidate)
                        if 1.0 <= val <= 5.0:
                            score = candidate
                            break
            if not count:
                for pat in [r"\(([\d.]+)\s*(?:yorum|değerlendirme|review)?\)",
                            r"([\d.]+)\s*(?:yorum|değerlendirme|review)"]:
                    m = re.search(pat, body[:5000], re.IGNORECASE)
                    if m:
                        count = m.group(1).replace(".", "").replace(",", "")
                        break

        return score or "—", count or "—"
    except Exception as e:
        return "HATA", str(e)


ETKINLIK_FILE = "etkinlikler.json"

def etkinlik_yukle(app_path: str) -> list:
    path = os.path.join(app_path, ETKINLIK_FILE)
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return []

def check_change(name: str, new_raw: str):
    global _prev_prices
    try:
        new_val = int(re.sub(r"[^\d]", "", new_raw)) or None
    except Exception:
        new_val = None
    change = None
    old    = _prev_prices.get(name)
    if old and new_val:
        diff = new_val - old
        if abs(diff) >= PRICE_CHANGE_THRESHOLD:
            change = f"{'▲' if diff > 0 else '▼'} {abs(diff):,} TL".replace(",", ".")
    if new_val:
        _prev_prices[name] = new_val
    return change

# ============================================================
#  SHEETS
# ============================================================

def get_gc(creds_file):
    if not GSPREAD_OK:
        return None, "gspread eksik (pip install gspread)"
    if not os.path.exists(creds_file):
        return None, "credentials.json bulunamadı"
    try:
        return gspread.service_account(filename=creds_file), None
    except Exception as e:
        return None, str(e)

# ============================================================
#  E-POSTA
# ============================================================

EMAIL_CONFIG_FILE = "email_config.json"

EMAIL_CONFIG_DEFAULTS = {
    "php_url":      "https://ispolar.app/send_mail.php",
    "php_key":      "trivago_ibis_2026",
    "recipient":    "",
    "email_gonderildi_bugun": None,
    "send_hour":    8,
    "enabled":      False,
    "tg_token":       "",
    "tg_chat_id":     "",
    "tg_enabled":     False,
    "report_fiyat":   True,
    "report_oneri":   True,
    "report_uyarilar": True,
    "report_analiz":  False,
    "report_pickup":  True,
    # Gece otomatik gelecek fiyat taraması
    "auto_future_scan":      False,
    "future_scan_hour":      2,      # gece 02:00
    "future_scan_days":      30,
    "future_tarama_bugun":   None,   # son tarama tarihi (YYYY-MM-DD)
}

def load_email_config(app_path: str) -> dict:
    path = os.path.join(app_path, EMAIL_CONFIG_FILE)
    cfg  = dict(EMAIL_CONFIG_DEFAULTS)
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                cfg.update(json.load(f))
        except Exception:
            pass
    return cfg

def save_email_config(app_path: str, cfg: dict):
    path = os.path.join(app_path, EMAIL_CONFIG_FILE)
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception:
        pass

def email_raporu_olustur(prices: dict, oneri_sonuc, doluluk: int,
                         report_cfg: dict = None,
                         alerts_list: list = None,
                         analiz_data: dict = None) -> str:
    """Günlük sabah raporu için HTML e-posta gövdesi üretir.

    report_cfg anahtarları: report_fiyat, report_oneri, report_uyarilar, report_analiz
    alerts_list: [{"message": str, "severity": str}]
    analiz_data: market_stats() çıktısı  {market_avg, market_min, market_max, own_price, ...}
    """
    if report_cfg is None:
        report_cfg = {}

    show_fiyat    = report_cfg.get("report_fiyat",    True)
    show_oneri    = report_cfg.get("report_oneri",    True)
    show_uyarilar = report_cfg.get("report_uyarilar", True)
    show_analiz   = report_cfg.get("report_analiz",   False)
    show_pickup   = report_cfg.get("report_pickup",   True)

    now   = datetime.datetime.now().strftime("%d %B %Y  %H:%M")
    bugun = GUN_ADLARI[datetime.date.today().weekday()]

    sections_html = ""

    # ── 1. FİYAT TABLOSU ─────────────────────────────────────────
    if show_fiyat:
        rows_html = ""
        for hdef in HOTEL_DEFS:
            name   = hdef["name"]
            fiyat  = prices.get(name, "—") if prices else "—"
            is_our = hdef.get("our_hotel", False)
            bg     = "#1a3a5c" if is_our else "#0f2540"
            star   = "★ " if is_our else "• "
            bold   = "font-weight:bold;" if is_our else ""
            rows_html += (
                f'<tr style="background:{bg};">'
                f'<td style="padding:7px 12px;{bold}color:#e2e8f0;">{star}{name}</td>'
                f'<td style="padding:7px 12px;text-align:right;{bold}color:#e2b96f;">{fiyat}</td>'
                f'</tr>\n'
            )
        sections_html += f"""
  <h3 style="color:#e2b96f;">Rekabet Tablosu</h3>
  <table>
    <tr><th>Otel</th><th style="text-align:right;">Trivago Fiyatı</th></tr>
    {rows_html}
  </table>"""

    # ── 2. FİYAT ÖNERİSİ ─────────────────────────────────────────
    if show_oneri:
        if oneri_sonuc:
            oneri     = oneri_sonuc["oneri"]
            bizim     = oneri_sonuc["bizim"]
            rakip_ort = oneri_sonuc["rakip_ort"]
            faktorler = oneri_sonuc["faktorler"]
            uyarilar  = oneri_sonuc["uyarilar"]

            diff_txt = ""
            if bizim:
                diff = oneri - bizim
                if diff > 0:
                    diff_txt = (f'<span style="color:#4ade80;"> (+{diff:,} TL artış önerisi)'
                                .replace(",", ".") + "</span>")
                elif diff < 0:
                    diff_txt = (f'<span style="color:#fb923c;"> ({diff:,} TL düşüş önerisi)'
                                .replace(",", ".") + "</span>")
                else:
                    diff_txt = '<span style="color:#94a3b8;"> (değişiklik yok)</span>'

            faktor_rows = ""
            for etiket, delta, renk in faktorler:
                if renk == "blue":
                    faktor_rows += f'<li style="color:#60a5fa;">⭐ {etiket}</li>\n'
                else:
                    isaret = "+" if delta >= 0 else ""
                    color  = "#4ade80" if renk == "green" else ("#f87171" if renk == "red" else "#e2e8f0")
                    faktor_rows += (f'<li style="color:{color};">'
                                    f'{etiket}  <b>{isaret}{delta:.1f}%</b></li>\n')

            uyari_rows = "".join(
                f'<li style="color:#fb923c;">{u}</li>\n' for u in uyarilar)

            sections_html += f"""
  <h3 style="color:#e2b96f;margin-top:24px;">📊 Fiyat Önerisi</h3>
  <p style="font-size:32px;font-weight:bold;color:#e2b96f;margin:6px 0;">
      {str(oneri).replace(",", ".")} TL{diff_txt}
  </p>
  <p style="color:#94a3b8;">Rakip ort.: {str(rakip_ort).replace(",", ".")} TL &nbsp;|&nbsp; Doluluk: %{doluluk} &nbsp;|&nbsp; {bugun}</p>
  <h4 style="color:#94a3b8;margin-top:16px;">Uygulanan Faktörler</h4>
  <ul style="line-height:1.8;padding-left:20px;">{faktor_rows}</ul>
  <h4 style="color:#94a3b8;margin-top:16px;">Değerlendirme</h4>
  <ul style="line-height:1.8;padding-left:20px;">{uyari_rows}</ul>"""
        else:
            sections_html += '<p style="color:#f87171;margin-top:16px;">Öneri hesaplanamadı — yeterli rakip verisi yok.</p>'

    # ── 3. AKTİF UYARILAR ────────────────────────────────────────
    if show_uyarilar:
        items = alerts_list or []
        if items:
            sev_color = {"critical": "#f87171", "warning": "#fb923c", "info": "#60a5fa"}
            alert_rows = "".join(
                f'<li style="color:{sev_color.get(a.get("severity","info"), "#e2e8f0")};margin-bottom:4px;">'
                f'{a.get("message", "")}</li>\n'
                for a in items
            )
            sections_html += f"""
  <h3 style="color:#e2b96f;margin-top:24px;">🔔 Aktif Uyarılar ({len(items)})</h3>
  <ul style="line-height:1.8;padding-left:20px;">{alert_rows}</ul>"""
        else:
            sections_html += """
  <h3 style="color:#e2b96f;margin-top:24px;">🔔 Aktif Uyarılar</h3>
  <p style="color:#4ade80;">✓ Herhangi bir kritik uyarı bulunmuyor.</p>"""

    # ── 4. PİYASA ANALİZİ ÖZETİ ──────────────────────────────────
    if show_analiz and analiz_data:
        m_avg  = analiz_data.get("market_avg")
        m_min  = analiz_data.get("market_min")
        m_max  = analiz_data.get("market_max")
        own_p  = analiz_data.get("own_price")
        pos    = analiz_data.get("position_pct")
        sol    = analiz_data.get("sold_out_count", 0)
        cnt    = analiz_data.get("comp_count", 0)

        pos_txt  = f"%{pos} piyasanın üstünde" if pos is not None else "—"
        own_txt  = f"{own_p:,.0f} TL".replace(",", ".") if own_p else "—"
        avg_txt  = f"{m_avg:,.0f} TL".replace(",", ".") if m_avg else "—"
        min_txt  = f"{m_min:,.0f} TL".replace(",", ".") if m_min else "—"
        max_txt  = f"{m_max:,.0f} TL".replace(",", ".") if m_max else "—"

        sections_html += f"""
  <h3 style="color:#e2b96f;margin-top:24px;">📈 Piyasa Analizi Özeti</h3>
  <table style="width:100%;border-collapse:collapse;margin-top:8px;">
    <tr><td style="padding:5px 10px;color:#94a3b8;">Kendi Fiyatınız</td>
        <td style="padding:5px 10px;color:#e2b96f;text-align:right;">{own_txt}</td></tr>
    <tr style="background:#0f2540;"><td style="padding:5px 10px;color:#94a3b8;">Piyasa Ortalaması</td>
        <td style="padding:5px 10px;color:#e2e8f0;text-align:right;">{avg_txt}</td></tr>
    <tr><td style="padding:5px 10px;color:#94a3b8;">Piyasa En Düşük</td>
        <td style="padding:5px 10px;color:#4ade80;text-align:right;">{min_txt}</td></tr>
    <tr style="background:#0f2540;"><td style="padding:5px 10px;color:#94a3b8;">Piyasa En Yüksek</td>
        <td style="padding:5px 10px;color:#f87171;text-align:right;">{max_txt}</td></tr>
    <tr><td style="padding:5px 10px;color:#94a3b8;">Konum</td>
        <td style="padding:5px 10px;color:#e2e8f0;text-align:right;">{pos_txt}</td></tr>
    <tr style="background:#0f2540;"><td style="padding:5px 10px;color:#94a3b8;">Dolu Rakip</td>
        <td style="padding:5px 10px;color:#e2e8f0;text-align:right;">{sol} / {cnt}</td></tr>
  </table>"""

    # ── 5. PICKUP & PACE ─────────────────────────────────────────
    if show_pickup:
        try:
            from db import get_pickup_summary as _get_pickup_summary
            tenant_id  = 1
            today_date = datetime.date.today()
            start_p    = today_date + datetime.timedelta(days=1)
            end_p      = today_date + datetime.timedelta(days=7)
            pu_rows    = _get_pickup_summary({}, tenant_id, start_p, end_p)
        except Exception:
            pu_rows = []

        if pu_rows:
            pu_html = ""
            for r in pu_rows:
                occ  = r.get("occupancy_pct", 0)
                p1d  = r.get("pickup_1d", 0)
                p7d  = r.get("pickup_7d", 0)
                p1_s = f"+{p1d}" if p1d >= 0 else str(p1d)
                p7_s = f"+{p7d}" if p7d >= 0 else str(p7d)
                occ_color = "#4ade80" if occ >= 70 else ("#fb923c" if occ >= 40 else "#f87171")
                pu_html += (
                    f'<tr>'
                    f'<td style="padding:5px 10px;color:#94a3b8;">{r["check_date"]}</td>'
                    f'<td style="padding:5px 10px;color:{occ_color};text-align:right;">%{occ:.0f}</td>'
                    f'<td style="padding:5px 10px;color:#e2e8f0;text-align:right;">{r.get("otb",0)} oda</td>'
                    f'<td style="padding:5px 10px;color:#60a5fa;text-align:right;">{p1_s}</td>'
                    f'<td style="padding:5px 10px;color:#a78bfa;text-align:right;">{p7_s}</td>'
                    f'</tr>\n'
                )
            sections_html += f"""
  <h3 style="color:#e2b96f;margin-top:24px;">📊 Pickup & Pace — Önümüzdeki 7 Gün</h3>
  <table style="width:100%;border-collapse:collapse;margin-top:8px;">
    <tr>
      <th style="text-align:left;">Tarih</th>
      <th style="text-align:right;">Doluluk</th>
      <th style="text-align:right;">OTB</th>
      <th style="text-align:right;">Pickup 1g</th>
      <th style="text-align:right;">Pickup 7g</th>
    </tr>
    {pu_html}
  </table>"""
        else:
            sections_html += """
  <h3 style="color:#e2b96f;margin-top:24px;">📊 Pickup & Pace</h3>
  <p style="color:#94a3b8;">OTB verisi girilmemiş. Pickup &amp; Pace sekmesinden veri girin.</p>"""

    html = f"""<!DOCTYPE html>
<html>
<head><meta charset="utf-8">
<style>
  body {{ font-family: Arial, sans-serif; background:#0d1b2a; color:#e2e8f0; margin:0; padding:20px; }}
  .card {{ background:#16213e; border-radius:10px; padding:20px; max-width:620px; margin:auto; }}
  h2 {{ color:#e2b96f; margin-top:0; }}
  table {{ border-collapse:collapse; width:100%; margin-top:10px; }}
  th {{ background:#0f3460; color:#94a3b8; padding:7px 12px; text-align:left; font-size:12px; }}
  .footer {{ color:#4a5568; font-size:11px; margin-top:20px; text-align:center; }}
</style>
</head>
<body>
<div class="card">
  <h2>🕷 Hinsig Sabah Raporu</h2>
  <p style="color:#94a3b8;margin-top:-10px;">{now} &nbsp;•&nbsp; {bugun}</p>

  {sections_html}

  <div class="footer">
    Hinsig v9.0 — Ibis Styles Ankara<br>
    Bu rapor otomatik olarak oluşturulmuştur.
  </div>
</div>
</body>
</html>"""
    return html

def email_gonder(cfg: dict, html: str, konu: str) -> str | None:
    """HTML e-postayı hosting PHP endpoint üzerinden gönderir. Hata varsa mesaj, yoksa None döner."""
    if not REQUESTS_OK:
        return "requests kütüphanesi yüklü değil. Komut: pip install requests"
    try:
        r = _requests.post(
            cfg.get("php_url", ""),
            data={
                "key":   cfg.get("php_key", ""),
                "konu":  konu,
                "html":  html,
                "alici": cfg.get("recipient", ""),
            },
            timeout=20
        )
        result = r.json()
        if result.get("status") == "success":
            return None
        return result.get("message", "Bilinmeyen hata")
    except Exception as e:
        return str(e)

def telegram_gonder(token: str, chat_id: str, mesaj: str) -> str | None:
    """Telegram Bot API üzerinden mesaj gönderir. Hata varsa mesaj, yoksa None döner."""
    if not REQUESTS_OK:
        return "requests kütüphanesi yüklü değil. Komut: pip install requests"
    if not token or not chat_id:
        return "Bot token ve chat ID zorunlu."
    try:
        r = _requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": mesaj},
            timeout=20,
        )
        data = r.json()
        if data.get("ok"):
            return None
        return data.get("description", "Bilinmeyen hata")
    except Exception as e:
        return str(e)

# ============================================================
#  RENK PALETİ
# ============================================================

C = {
    "bg":      "#0d1117",
    "surface": "#161b27",
    "card":    "#1e2535",
    "border":  "#2a3554",
    "nav":     "#101520",
    "nav_act": "#1a3a6e",
    "gold":    "#e8b84b",
    "green":   "#3dd68c",
    "red":     "#fc5c7d",
    "blue":    "#4e9af1",
    "orange":  "#f4a535",
    "purple":  "#a78bfa",
    "text":    "#e2e8f8",
    "muted":   "#8896b0",
}

# ============================================================
#  ANA UYGULAMA
# ============================================================

class App:
    def __init__(self, root):
        self.root = root
        self.root.title("Hinsig v9.0 — Ibis Styles Ankara")
        self.root.geometry("1120x780")
        self.root.configure(bg=C["bg"])
        self.root.resizable(True, True)

        self.scheduler_running      = False
        self.gc                     = None
        self.last_prices: dict      = {}
        self.last_avail:  dict      = {}
        self.last_ratings: dict     = {}
        self.etkinlikler: list      = []
        self._email_gonderildi_bugun: datetime.date | None  = None
        self._future_tarama_bugun:  datetime.date | None  = None
        self._active_frame: str     = "home"
        self._tg_polling            = False
        self._tg_scraping           = False   # Telegram tetikli çekim sürüyor mu
        self._last_scrape_log_id: int | None = None
        self._last_analiz: dict | None       = None   # son analiz snapshot'ı

        if getattr(sys, "frozen", False):
            self.app_path = os.path.dirname(sys.executable)
        else:
            self.app_path = os.path.dirname(os.path.abspath(__file__))
        self.creds_file = os.path.join(self.app_path, "credentials.json")

        self.email_cfg   = load_email_config(self.app_path)
        self.db_cfg      = _db.load_db_config(self.app_path)
        self.etkinlikler = etkinlik_yukle(self.app_path)

        # "Bugün rapor gönderildi" / "Bugün tarama yapıldı" bayraklarını yükle
        def _load_date(key):
            try:
                v = self.email_cfg.get(key)
                return datetime.date.fromisoformat(v) if v else None
            except Exception:
                return None
        self._email_gonderildi_bugun = _load_date("email_gonderildi_bugun")
        self._future_tarama_bugun    = _load_date("future_tarama_bugun")

        self._build_ui()
        self._init_gc()
        self._print_welcome()
        # Telegram bot dinlemeyi otomatik başlat
        if self.email_cfg.get("tg_enabled") and self.email_cfg.get("tg_token"):
            self._tg_baslat()
        # Anasayfa için DB'den son fiyatları yükle
        if self.db_cfg.get("enabled"):
            self.root.after(800, self._startup_db_load)

    def _init_gc(self):
        gc, _ = get_gc(self.creds_file)
        self.gc = gc

    def _startup_db_load(self):
        """Açılışta DB'den son fiyatları arka planda yükler → ana sayfa kartlarını doldurur."""
        def _worker():
            try:
                tenant_id = self.db_cfg.get("tenant_id", 1)
                prices = _analytics.get_latest_prices(self.db_cfg, tenant_id)
                if prices:
                    self.last_prices = prices
                    self.root.after(0, self._home_guncelle)
                    self._slog(
                        f"✓ DB'den {len(prices)} otel fiyatı yüklendi.\n", "info")
                else:
                    self._slog("ℹ DB bağlantısı başarılı fakat henüz fiyat verisi yok.\n", "info")
            except Exception as e:
                self._slog(f"⚠ DB yükleme hatası: {e}\n", "err")
        threading.Thread(target=_worker, daemon=True).start()

    # ----------------------------------------------------------
    #  UI
    # ----------------------------------------------------------

    def _build_ui(self):
        # ── Sidebar (sol) ─────────────────────────────────────────
        self._sidebar = tk.Frame(self.root, bg=C["nav"], width=170)
        self._sidebar.pack(side=tk.LEFT, fill=tk.Y)
        self._sidebar.pack_propagate(False)

        # Logo alanı
        logo_frm = tk.Frame(self._sidebar, bg=C["nav"], pady=18)
        logo_frm.pack(fill=tk.X)
        tk.Label(logo_frm, text="🏨", font=("Helvetica", 22),
                 bg=C["nav"], fg=C["gold"]).pack()
        tk.Label(logo_frm, text="Hinsig",
                 font=("Helvetica", 11, "bold"),
                 bg=C["nav"], fg=C["gold"]).pack()
        tk.Label(logo_frm, text="Ibis Styles Ankara",
                 font=("Helvetica", 7),
                 bg=C["nav"], fg=C["muted"]).pack()

        tk.Frame(self._sidebar, bg=C["border"], height=1).pack(fill=tk.X, padx=12, pady=4)

        # Nav butonları
        self._nav_btns = {}
        nav_items = [
            ("home",      "🏠", "Ana Sayfa"),
            ("scraper",   "🕷", "Fiyat Botu"),
            ("oneri",     "📊", "Fiyat Önerisi"),
            ("gelecek",   "📆", "Gelecek Fiyatlar"),
            ("puan",      "⭐", "Puan Takibi"),
            ("grafik",    "📈", "Grafik"),
            ("gecmis",    "🗓", "Geçmiş Fiyatlar"),

            ("gelir",     "💡", "Gelir Paneli"),
            ("analiz",    "🔍", "Piyasa Analizi"),
            ("uyarilar",  "🔔", "Uyarılar"),
            ("email",     "⚙",  "Ayarlar"),
        ]
        for key, icon, label in nav_items:
            btn = tk.Button(
                self._sidebar,
                text=f"  {icon}  {label}",
                font=("Helvetica", 9),
                bg=C["nav"], fg=C["text"],
                relief=tk.FLAT, anchor=tk.W,
                padx=12, pady=9, cursor="hand2",
                activebackground=C["nav_act"],
                activeforeground=C["gold"],
                command=lambda k=key: self._show_frame(k))
            btn.pack(fill=tk.X)
            self._nav_btns[key] = btn

        tk.Frame(self._sidebar, bg=C["border"], height=1).pack(
            fill=tk.X, padx=12, pady=(0, 4), side=tk.BOTTOM)

        # ── İçerik alanı (sağ) ────────────────────────────────────
        self._content = tk.Frame(self.root, bg=C["bg"])
        self._content.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        # Frame stack oluştur
        self.frames = {}
        for key in ("home", "scraper", "oneri", "gelecek", "puan", "grafik", "gecmis", "gelir", "analiz", "uyarilar", "email"):
            f = tk.Frame(self._content, bg=C["bg"])
            self.frames[key] = f

        # Eski referansları koru (compat)
        self.tab_scraper = self.frames["scraper"]
        self.tab_oneri   = self.frames["oneri"]
        self.tab_puan    = self.frames["puan"]
        self.tab_grafik  = self.frames["grafik"]
        self.tab_email   = self.frames["email"]

        # Her frame'i oluştur
        self._build_home_frame()
        self._build_scraper_tab()
        self._build_oneri_tab()
        self._build_gelecek_frame()
        self._build_puan_tab()
        self._build_grafik_tab()
        self._build_gecmis_tab()

        self._build_gelir_tab()
        self._build_analiz_tab()
        self._build_uyarilar_tab()
        self._build_email_tab()

        # Varsayılan: Ana Sayfa
        self._show_frame("home")

    def _show_frame(self, key: str):
        for f in self.frames.values():
            f.pack_forget()
        self.frames[key].pack(fill=tk.BOTH, expand=True)
        self._active_frame = key
        # Nav buton renkleri
        for k, btn in self._nav_btns.items():
            if k == key:
                btn.config(bg=C["nav_act"], fg=C["gold"],
                           font=("Helvetica", 9, "bold"))
            else:
                btn.config(bg=C["nav"], fg=C["text"],
                           font=("Helvetica", 9))
        # Ana sayfa kartlarını güncelle
        if key == "home":
            self.root.after(100, self._home_guncelle)
        if key == "gecmis":
            self.root.after(150, self._gecmis_yukle)

    # ----------------------------------------------------------
    #  ANA SAYFA
    # ----------------------------------------------------------

    def _build_home_frame(self):
        t = self.frames["home"]

        # Başlık
        hdr = tk.Frame(t, bg=C["surface"], pady=16, padx=20)
        hdr.pack(fill=tk.X)
        tk.Label(hdr, text="Hinsig",
                 font=("Helvetica", 18, "bold"),
                 bg=C["surface"], fg=C["gold"]).pack(side=tk.LEFT)
        tk.Label(hdr, text="  v9.0",
                 font=("Helvetica", 10),
                 bg=C["surface"], fg=C["muted"]).pack(side=tk.LEFT, pady=(6, 0))
        self._home_saat_lbl = tk.Label(hdr, text="",
                 font=("Courier New", 10),
                 bg=C["surface"], fg=C["muted"])
        self._home_saat_lbl.pack(side=tk.RIGHT)

        # Kart grid alanı
        grid = tk.Frame(t, bg=C["bg"])
        grid.pack(fill=tk.BOTH, expand=True, padx=16, pady=12)
        grid.columnconfigure((0, 1, 2), weight=1, uniform="col")
        grid.rowconfigure((0, 1), weight=1, uniform="row")

        def kart(parent, row, col, icon, baslik, bg_acc=None):
            bg_acc = bg_acc or C["card"]
            f = tk.Frame(parent, bg=C["surface"],
                         highlightbackground=C["border"],
                         highlightthickness=1)
            f.grid(row=row, column=col, sticky="nsew", padx=6, pady=6)
            tk.Label(f, text=icon, font=("Helvetica", 22),
                     bg=C["surface"], fg=bg_acc).pack(pady=(14, 2))
            tk.Label(f, text=baslik, font=("Helvetica", 8),
                     bg=C["surface"], fg=C["muted"]).pack()
            val_lbl = tk.Label(f, text="—",
                               font=("Helvetica", 14, "bold"),
                               bg=C["surface"], fg=C["text"])
            val_lbl.pack(pady=(4, 4))
            sub_lbl = tk.Label(f, text="",
                               font=("Courier New", 7),
                               bg=C["surface"], fg=C["muted"])
            sub_lbl.pack(pady=(0, 12))
            return val_lbl, sub_lbl

        self._hcard = {}
        self._hcard["fiyat"],    self._hcard["fiyat_s"]    = kart(grid, 0, 0, "🏷", "Bizim Fiyatımız",    C["gold"])
        self._hcard["anemon"],   self._hcard["anemon_s"]   = kart(grid, 0, 1, "🏁", "Anemon Farkı",       C["blue"])
        self._hcard["rakip"],    self._hcard["rakip_s"]    = kart(grid, 0, 2, "📉", "En Ucuz Rakip",      C["orange"])
        self._hcard["zamanlayici"], self._hcard["zaman_s"] = kart(grid, 1, 0, "⏱", "Zamanlayıcı",        C["green"])
        self._hcard["doluluk"],  self._hcard["doluluk_s"]  = kart(grid, 1, 1, "🛏", "Bugün Doluluk",      C["purple"])
        self._hcard["email_s2"], self._hcard["email_s3"]   = kart(grid, 1, 2, "📧", "Sabah Raporu",       C["muted"])

        # Hızlı eylem butonları
        act = tk.Frame(t, bg=C["surface"], pady=10, padx=16)
        act.pack(fill=tk.X, side=tk.BOTTOM)
        tk.Label(act, text="Hızlı İşlem:", font=("Helvetica", 8),
                 bg=C["surface"], fg=C["muted"]).pack(side=tk.LEFT, padx=(0, 10))
        for label, key, clr in [
            ("🕷 Fiyat Çek",   "scraper",  C["green"]),
            ("📊 Öneri",       "oneri",    C["gold"]),
            ("⭐ Puanlar",     "puan",     C["purple"]),
            ("📧 E-posta",     "email",    C["muted"]),
        ]:
            tk.Button(act, text=label, font=("Helvetica", 8),
                      bg=clr, fg="#0a0a0a" if clr != C["muted"] else C["text"],
                      relief=tk.FLAT, padx=10, pady=5, cursor="hand2",
                      command=lambda k=key: self._show_frame(k)
                      ).pack(side=tk.LEFT, padx=4)
        tk.Button(act, text="📄 History & Forecast Yükle",
                  font=("Helvetica", 8),
                  bg="#1a1a2a", fg=C["gold"],
                  relief=tk.FLAT, padx=10, pady=5, cursor="hand2",
                  command=self._pickup_pdf_yukle).pack(side=tk.LEFT, padx=4)

        self._home_guncelle()

    def _home_guncelle(self):
        """Ana sayfa kartlarını canlı verilerle günceller."""
        now = datetime.datetime.now()
        if hasattr(self, "_home_saat_lbl"):
            self._home_saat_lbl.config(
                text=now.strftime("%d %B %Y  %H:%M"))

        # last_prices boşsa DB'den taze yükle (sadece bir kez, _startup_db_load ile çakışmamak için)
        if not self.last_prices and self.db_cfg.get("enabled"):
            def _bg():
                try:
                    p = _analytics.get_latest_prices(
                        self.db_cfg, self.db_cfg.get("tenant_id", 1))
                    if p:
                        self.last_prices = p
                        self.root.after(0, self._home_guncelle)
                except Exception as e:
                    self._slog(f"⚠ Ana sayfa DB yüklenemedi: {e}\n", "err")
            threading.Thread(target=_bg, daemon=True).start()
            self.root.after(60000, self._home_guncelle)
            return

        # Bizim fiyatımız
        ibis = next((p for h, p in self.last_prices.items()
                     if "Ibis" in h or "ibis" in h), None)
        if ibis:
            self._hcard["fiyat"].config(text=ibis, fg=C["gold"])
            self._hcard["fiyat_s"].config(text="Trivago güncel fiyat")
        else:
            self._hcard["fiyat"].config(text="—", fg=C["muted"])
            self._hcard["fiyat_s"].config(text="Henüz çekilmedi")

        # Anemon farkı
        ibis_int   = parse_price_int(ibis) if ibis else None
        anemon_str = next((p for h, p in self.last_prices.items()
                           if "Anemon" in h), None)
        anemon_int = parse_price_int(anemon_str) if anemon_str else None
        if ibis_int and anemon_int:
            fark = ibis_int - anemon_int
            sign = "+" if fark > 0 else ""
            clr  = C["red"] if fark > 0 else C["green"]
            self._hcard["anemon"].config(
                text=f"{sign}{fark:,} TL".replace(",", "."), fg=clr)
            self._hcard["anemon_s"].config(
                text=f"Anemon: {anemon_str}")
        else:
            self._hcard["anemon"].config(text="—", fg=C["muted"])
            self._hcard["anemon_s"].config(text="Veri yok")

        # En ucuz rakip
        comp_prices = {h: parse_price_int(p)
                       for h, p in self.last_prices.items()
                       if "Ibis" not in h and parse_price_int(p)}
        if comp_prices:
            min_h = min(comp_prices, key=comp_prices.get)
            min_v = comp_prices[min_h]
            self._hcard["rakip"].config(
                text=f"{min_v:,} TL".replace(",", "."), fg=C["orange"])
            self._hcard["rakip_s"].config(text=min_h.split()[0])
        else:
            self._hcard["rakip"].config(text="—", fg=C["muted"])
            self._hcard["rakip_s"].config(text="Veri yok")

        # Zamanlayıcı
        if self.scheduler_running:
            self._hcard["zamanlayici"].config(text="Aktif ✓", fg=C["green"])
            mins = self.interval_var.get() if hasattr(self, "interval_var") else "—"
            self._hcard["zaman_s"].config(text=f"Her {mins} dakika")
        else:
            self._hcard["zamanlayici"].config(text="Pasif", fg=C["muted"])
            self._hcard["zaman_s"].config(text="Başlatılmadı")

        # Bugünün doluluğu (daily_snapshot'tan)
        if self.db_cfg.get("enabled"):
            try:
                snaps = _db.get_snapshots_for_date(
                    self.db_cfg, self.db_cfg.get("tenant_id", 1),
                    datetime.date.today(), days_back=1)
                if snaps:
                    occ = snaps[-1].get("occupancy_pct", 0)
                    otb = snaps[-1].get("otb_rooms", 0)
                    self._hcard["doluluk"].config(text=f"%{occ:.0f}", fg=C["purple"])
                    self._hcard["doluluk_s"].config(text=f"{otb} oda")
                else:
                    self._hcard["doluluk"].config(text="—", fg=C["muted"])
                    self._hcard["doluluk_s"].config(text="PDF yükleyin")
            except Exception:
                self._hcard["doluluk"].config(text="—", fg=C["muted"])
                self._hcard["doluluk_s"].config(text="DB bağlı değil")
        else:
            self._hcard["doluluk"].config(text="—", fg=C["muted"])
            self._hcard["doluluk_s"].config(text="DB bağlı değil")

        # E-posta
        send_h = self.email_cfg.get("send_hour", 8)
        enabled = self.email_cfg.get("enabled", False)
        self._hcard["email_s2"].config(
            text="Aktif ✓" if enabled else "Pasif",
            fg=C["green"] if enabled else C["muted"])
        self._hcard["email_s3"].config(
            text=f"Her gün {send_h:02d}:00" if enabled else "—")

        # Her 60 saniyede bir güncelle
        self.root.after(60000, self._home_guncelle)

    # ---------- SEKME 1: SCRAPER ----------

    def _build_scraper_tab(self):
        t = self.tab_scraper

        ctrl = tk.Frame(t, bg=C["surface"], pady=7, padx=10)
        ctrl.pack(fill=tk.X, padx=8, pady=(8, 3))

        self.scrape_btn = tk.Button(
            ctrl, text="▶  FİYATLARI ÇEK",
            font=("Helvetica", 10, "bold"),
            bg=C["green"], fg="#0a0a0a",
            relief=tk.FLAT, padx=14, pady=6, cursor="hand2",
            command=self._start_scrape)
        self.scrape_btn.pack(side=tk.LEFT, padx=(0, 10))

        tk.Label(ctrl, text="Her", bg=C["surface"],
                 fg=C["text"], font=("Helvetica", 9)).pack(side=tk.LEFT)
        self.interval_var = tk.IntVar(value=AUTO_REFRESH_MINUTES)
        tk.Spinbox(ctrl, from_=5, to=1440, width=4,
                   textvariable=self.interval_var,
                   font=("Courier New", 9), bg=C["card"], fg=C["gold"],
                   relief=tk.FLAT, justify=tk.CENTER).pack(side=tk.LEFT, padx=3)
        tk.Label(ctrl, text="dk'da bir", bg=C["surface"],
                 fg=C["text"], font=("Helvetica", 9)).pack(side=tk.LEFT, padx=(0, 8))

        self.sched_btn = tk.Button(
            ctrl, text="⏱  Döngüyü Başlat",
            font=("Helvetica", 9), bg=C["blue"], fg="white",
            relief=tk.FLAT, padx=10, pady=6, cursor="hand2",
            command=self._toggle_scheduler)
        self.sched_btn.pack(side=tk.LEFT)

        self.scraper_status = tk.Label(
            t, text="Durum: Hazır.", font=("Courier New", 8),
            bg=C["bg"], fg=C["muted"], anchor=tk.W)
        self.scraper_status.pack(fill=tk.X, padx=12)

        # ── Fiyat Tablosu (son çekim sonuçları) ──────────────────
        _fst = ttk.Style()
        _fst.configure("SP.Treeview",
            background=C["surface"], foreground=C["text"],
            fieldbackground=C["surface"], rowheight=22,
            font=("Courier New", 9))
        _fst.configure("SP.Treeview.Heading",
            background=C["card"], foreground=C["muted"],
            font=("Helvetica", 8, "bold"), relief="flat")
        _fst.map("SP.Treeview",
            background=[("selected", C["blue"])],
            foreground=[("selected", "white")])

        _SCOLS = ("otel", "fiyat", "durum")
        self._scraper_tree = ttk.Treeview(
            t, columns=_SCOLS, show="headings",
            style="SP.Treeview", selectmode="none",
            height=len(HOTEL_DEFS))
        self._scraper_tree.heading("otel",  text="Otel",   anchor=tk.W)
        self._scraper_tree.heading("fiyat", text="Fiyat",  anchor=tk.CENTER)
        self._scraper_tree.heading("durum", text="Durum",  anchor=tk.CENTER)
        self._scraper_tree.column("otel",   width=200, minwidth=140, anchor=tk.W,      stretch=True)
        self._scraper_tree.column("fiyat",  width=100, minwidth=80,  anchor=tk.CENTER, stretch=False)
        self._scraper_tree.column("durum",  width=130, minwidth=100, anchor=tk.CENTER, stretch=False)
        self._scraper_tree.tag_configure("ok",           foreground=C["text"],   background=C["surface"])
        self._scraper_tree.tag_configure("low_avail",    foreground=C["orange"], background=C["surface"])
        self._scraper_tree.tag_configure("sold_out",     foreground=C["muted"],  background=C["surface"])
        self._scraper_tree.tag_configure("redirected",   foreground=C["red"],    background=C["surface"])
        self._scraper_tree.tag_configure("error",        foreground=C["red"],    background=C["surface"])
        self._scraper_tree.tag_configure("no_price",     foreground=C["muted"],  background=C["surface"])
        self._scraper_tree.tag_configure("ours_ok",      foreground=C["green"],  background=C["card"],
                                         font=("Courier New", 9, "bold"))
        self._scraper_tree.pack(fill=tk.X, padx=8, pady=(3, 2))
        # Boş satırlar
        for h in HOTEL_DEFS:
            self._scraper_tree.insert("", tk.END, iid=h["name"],
                values=(("★ " if h["our_hotel"] else "• ") + h["name"], "—", "—"),
                tags=("ours_ok" if h["our_hotel"] else "ok",))

        self.scraper_log = ScrolledText(
            t, state=tk.DISABLED, wrap=tk.WORD,
            font=("Courier New", 9), bg="#0d0d1a",
            fg="#c8d0e0", relief=tk.FLAT)
        self.scraper_log.pack(fill=tk.BOTH, expand=True, padx=8, pady=(2, 8))
        self._tag_scraper()

    def _tag_scraper(self):
        l = self.scraper_log
        l.tag_config("title", font=("Helvetica", 11, "bold"),
                     foreground=C["gold"], justify="center", spacing1=5)
        l.tag_config("our",   font=("Helvetica", 10, "bold"),
                     foreground=C["green"], spacing1=2)
        l.tag_config("comp",  font=("Courier New", 9),
                     foreground=C["text"], lmargin1=10, spacing1=1)
        l.tag_config("alert", font=("Helvetica", 9, "bold"),
                     foreground=C["orange"], lmargin1=10)
        l.tag_config("err",   font=("Courier New", 9), foreground=C["red"])
        l.tag_config("info",  font=("Courier New", 9), foreground=C["muted"])

    def _scraper_tablo_guncelle(self, final: list):
        STATUS_LABEL = {
            "OK":           ("—",           "ok"),
            "LOW_AVAIL":    ("Son odalar",  "low_avail"),
            "SOLD_OUT":     ("Kapalı",      "sold_out"),
            "REDIRECTED":   ("Doğrulanamadı", "redirected"),
            "WRONG_HOTEL":  ("Doğrulanamadı", "redirected"),
            "NO_PRICE":     ("—",           "no_price"),
            "ERROR":        ("Hata",        "error"),
        }
        for r in final:
            name   = r["name"]
            price  = r.get("price", "—")
            status = r.get("status", "OK")
            lbl, tag = STATUS_LABEL.get(status, (status, "ok"))
            is_own   = r.get("our_hotel", False)
            row_tag  = ("ours_ok" if is_own and status == "OK"
                        else tag)
            prefix   = "★ " if is_own else "• "
            try:
                self._scraper_tree.item(name, values=(prefix + name, price, lbl),
                                        tags=(row_tag,))
            except Exception:
                pass

    # ---------- SEKME 2: FİYAT ÖNERİSİ ----------

    def _build_oneri_tab(self):
        t = self.tab_oneri

        # --- Giriş paneli ---
        inp = tk.Frame(t, bg=C["surface"], padx=14, pady=10)
        inp.pack(fill=tk.X, padx=8, pady=(8, 4))

        tk.Label(inp, text="Doluluk (%):", font=("Helvetica", 9),
                 bg=C["surface"], fg=C["muted"]).grid(row=0, column=0, sticky=tk.W, padx=(0, 8))
        self.doluluk_var = tk.IntVar(value=65)
        sl = tk.Scale(inp, from_=0, to=100, orient=tk.HORIZONTAL,
                      variable=self.doluluk_var, length=200,
                      bg=C["surface"], fg=C["gold"], troughcolor=C["card"],
                      highlightthickness=0, font=("Helvetica", 8),
                      command=lambda _: self._guncelle_doluluk_label())
        sl.grid(row=0, column=1, padx=(0, 6))
        self.doluluk_lbl = tk.Label(inp, text="65%",
                                    font=("Courier New", 11, "bold"),
                                    bg=C["surface"], fg=C["gold"], width=5)
        self.doluluk_lbl.grid(row=0, column=2)
        self.doluluk_kaynak_lbl = tk.Label(inp, text="",
                                           font=("Helvetica", 7),
                                           bg=C["surface"], fg=C["muted"])
        self.doluluk_kaynak_lbl.grid(row=1, column=0, columnspan=3, sticky=tk.W)
        self._doluluk_db_guncelle()

        tk.Label(inp, text="Taban Fiyat (TL):", font=("Helvetica", 9),
                 bg=C["surface"], fg=C["muted"]).grid(row=0, column=3, sticky=tk.W, padx=(20, 8))
        self.taban_var = tk.StringVar(value=str(TABAN_FIYAT))
        tk.Entry(inp, textvariable=self.taban_var, width=8,
                 font=("Courier New", 10), bg=C["card"], fg=C["gold"],
                 relief=tk.FLAT, justify=tk.CENTER).grid(row=0, column=4)

        self.hesapla_btn = tk.Button(
            inp, text="⚙  HESAPLA",
            font=("Helvetica", 10, "bold"),
            bg=C["gold"], fg="#0a0a0a",
            relief=tk.FLAT, padx=14, pady=5, cursor="hand2",
            command=self._hesapla_oneri)
        self.hesapla_btn.grid(row=0, column=5, padx=(20, 0))

        tk.Button(
            inp, text="📥  DB'den Yükle",
            font=("Helvetica", 9),
            bg=C["card"], fg=C["blue"],
            relief=tk.FLAT, padx=10, pady=5, cursor="hand2",
            command=self._db_den_yukle
        ).grid(row=0, column=6, padx=(8, 0))

        self.oneri_status = tk.Label(inp, text="Önce fiyatları çekin veya DB'den yükleyin.",
                                     font=("Courier New", 8),
                                     bg=C["surface"], fg=C["muted"])
        self.oneri_status.grid(row=1, column=0, columnspan=7, sticky=tk.W, pady=(6, 0))

        # --- Öneri kutusu (büyük gösterim) ---
        self.oneri_frame = tk.Frame(t, bg=C["card"], padx=20, pady=14)
        self.oneri_frame.pack(fill=tk.X, padx=8, pady=(0, 6))

        self.oneri_lbl = tk.Label(
            self.oneri_frame, text="—",
            font=("Helvetica", 32, "bold"),
            bg=C["card"], fg=C["gold"])
        self.oneri_lbl.pack()

        self.oneri_alt_lbl = tk.Label(
            self.oneri_frame, text="Öneri hesaplanmadı",
            font=("Helvetica", 9),
            bg=C["card"], fg=C["muted"])
        self.oneri_alt_lbl.pack()

        # --- Detay log ---
        self.oneri_log = ScrolledText(
            t, state=tk.DISABLED, wrap=tk.WORD,
            font=("Courier New", 9), bg="#0d0d1a",
            fg="#c8d0e0", relief=tk.FLAT)
        self.oneri_log.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))
        self._tag_oneri()

    def _tag_oneri(self):
        l = self.oneri_log
        l.tag_config("baslik",   font=("Helvetica", 10, "bold"),
                     foreground=C["gold"], spacing1=6)
        l.tag_config("deger",    font=("Courier New", 10, "bold"),
                     foreground=C["green"])
        l.tag_config("uyari",    font=("Helvetica", 9, "bold"),
                     foreground=C["orange"], lmargin1=10, spacing1=2)
        l.tag_config("normal",   font=("Courier New", 9),
                     foreground=C["text"], lmargin1=10, spacing1=1)
        l.tag_config("iyi",      font=("Courier New", 9, "bold"),
                     foreground=C["green"], lmargin1=10, spacing1=1)
        l.tag_config("kotu",     font=("Courier New", 9, "bold"),
                     foreground=C["red"], lmargin1=10, spacing1=1)
        l.tag_config("bilgi",    font=("Courier New", 8),
                     foreground=C["muted"], lmargin1=10)

    # ---------- SEKME: GELECEK FİYATLAR ----------

    def _build_gelecek_frame(self):
        t = self.frames["gelecek"]

        # ── Başlık ──────────────────────────────────────────────
        hdr = tk.Frame(t, bg=C["surface"], pady=12, padx=16)
        hdr.pack(fill=tk.X)
        tk.Label(hdr, text="📆  Gelecek Fiyat Takibi",
                 font=("Helvetica", 13, "bold"),
                 bg=C["surface"], fg=C["gold"]).pack(side=tk.LEFT)

        # ── Hızlı seçim butonları ────────────────────────────────
        hizli_frm = tk.Frame(t, bg=C["surface"], pady=6, padx=14)
        hizli_frm.pack(fill=tk.X, padx=8, pady=(0, 2))
        tk.Label(hizli_frm, text="Hızlı seçim:",
                 font=("Helvetica", 8), bg=C["surface"],
                 fg=C["muted"]).pack(side=tk.LEFT, padx=(0, 8))
        for gun, label, clr in [
            (7,  "+7 Gün",  C["blue"]),
            (14, "+14 Gün", C["blue"]),
            (30, "+30 Gün", C["blue"]),
        ]:
            tk.Button(hizli_frm, text=label,
                      font=("Helvetica", 8),
                      bg=clr, fg="white",
                      relief=tk.FLAT, padx=10, pady=3, cursor="hand2",
                      command=lambda g=gun: self._gelecek_hizli(g)
                      ).pack(side=tk.LEFT, padx=3)

        # ── Tarih girişi + butonlar ───────────────────────────────
        ctrl = tk.Frame(t, bg=C["surface"], pady=8, padx=14)
        ctrl.pack(fill=tk.X, padx=8, pady=(0, 3))

        tk.Label(ctrl, text="Başlangıç:",
                 font=("Helvetica", 8), bg=C["surface"],
                 fg=C["muted"]).grid(row=0, column=0, sticky=tk.W, padx=(0, 4))
        self.gelecek_bas_var = tk.StringVar(value="")
        tk.Entry(ctrl, textvariable=self.gelecek_bas_var, width=12,
                 font=("Courier New", 9), bg=C["card"], fg=C["gold"],
                 relief=tk.FLAT, justify=tk.CENTER
                 ).grid(row=0, column=1, padx=(0, 12))

        tk.Label(ctrl, text="Bitiş:",
                 font=("Helvetica", 8), bg=C["surface"],
                 fg=C["muted"]).grid(row=0, column=2, sticky=tk.W, padx=(0, 4))
        self.gelecek_bit_var = tk.StringVar(value="")
        tk.Entry(ctrl, textvariable=self.gelecek_bit_var, width=12,
                 font=("Courier New", 9), bg=C["card"], fg=C["gold"],
                 relief=tk.FLAT, justify=tk.CENTER
                 ).grid(row=0, column=3, padx=(0, 12))

        self.gelecek_btn = tk.Button(
            ctrl, text="▶  Çek & Kaydet",
            font=("Helvetica", 9, "bold"),
            bg=C["green"], fg="#0a0a0a",
            relief=tk.FLAT, padx=12, pady=5, cursor="hand2",
            command=self._start_gelecek_scrape)
        self.gelecek_btn.grid(row=0, column=4, padx=(0, 8))

        tk.Button(ctrl, text="📂  DB'den Yükle",
                  font=("Helvetica", 9),
                  bg=C["card"], fg=C["blue"],
                  relief=tk.FLAT, padx=10, pady=5, cursor="hand2",
                  command=self._gelecek_db_yukle
                  ).grid(row=0, column=5, padx=(0, 8))

        tk.Button(ctrl, text="📧  Raporu Gönder",
                  font=("Helvetica", 9),
                  bg="#1a2a1a", fg=C["green"],
                  relief=tk.FLAT, padx=10, pady=5, cursor="hand2",
                  command=self._gelecek_mail_gonder
                  ).grid(row=0, column=6, padx=(0, 8))

        tk.Button(ctrl, text="📊  Grafik",
                  font=("Helvetica", 9),
                  bg="#1a1a2e", fg=C["purple"],
                  relief=tk.FLAT, padx=10, pady=5, cursor="hand2",
                  command=self._gelecek_grafik_goster
                  ).grid(row=0, column=7, padx=(0, 8))

        # Excel kaydet checkbox — ikinci satırda göster (yer darlığı)
        self._gelecek_excel_var = tk.BooleanVar(value=True)
        tk.Checkbutton(ctrl, text="Excel'e de kaydet",
                       variable=self._gelecek_excel_var,
                       font=("Helvetica", 8),
                       bg=C["surface"], fg=C["text"],
                       selectcolor=C["card"],
                       activebackground=C["surface"]
                       ).grid(row=1, column=4, columnspan=4, sticky=tk.W, pady=(2, 0))

        # EUR kuru satırı
        eur_frm = tk.Frame(t, bg=C["surface"], pady=5, padx=14)
        eur_frm.pack(fill=tk.X, padx=8, pady=(0, 2))
        tk.Label(eur_frm, text="€ EUR/TRY Kuru:",
                 font=("Helvetica", 8), bg=C["surface"],
                 fg=C["muted"]).pack(side=tk.LEFT, padx=(0, 6))
        self.eur_kur_var = tk.StringVar(value="38.00")
        tk.Entry(eur_frm, textvariable=self.eur_kur_var, width=8,
                 font=("Courier New", 9), bg=C["card"], fg=C["gold"],
                 relief=tk.FLAT, justify=tk.CENTER).pack(side=tk.LEFT, padx=(0, 6))
        tk.Button(eur_frm, text="🔄 Kur Çek",
                  font=("Helvetica", 8),
                  bg=C["card"], fg=C["blue"],
                  relief=tk.FLAT, padx=8, pady=2, cursor="hand2",
                  command=self._gelecek_eur_guncelle).pack(side=tk.LEFT, padx=(0, 10))
        self.eur_kur_lbl = tk.Label(eur_frm, text="",
                                    font=("Helvetica", 7),
                                    bg=C["surface"], fg=C["muted"])
        self.eur_kur_lbl.pack(side=tk.LEFT)

        # Tab açılışında kuru otomatik çek
        self.root.after(600, self._gelecek_eur_guncelle)

        # ── Durum etiketi ────────────────────────────────────────
        self.gelecek_status = tk.Label(
            t, text="Tarih aralığı seçin veya hızlı buton kullanın.",
            font=("Courier New", 8), bg=C["bg"], fg=C["muted"], anchor=tk.W)
        self.gelecek_status.pack(fill=tk.X, padx=12, pady=(2, 2))

        # ── Sonuç Treeview ───────────────────────────────────────
        tv_outer = tk.Frame(t, bg=C["bg"])
        tv_outer.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 2))

        _GCOLS = (["tarih", "gun"]
                  + [f"h{i}" for i in range(len(HOTEL_DEFS))]
                  + ["r_ort", "eur"])

        _st = ttk.Style()
        _st.configure("GF.Treeview",
            background=C["surface"], foreground=C["text"],
            fieldbackground=C["surface"], rowheight=24,
            font=("Courier New", 9))
        _st.configure("GF.Treeview.Heading",
            background=C["card"], foreground=C["muted"],
            font=("Helvetica", 8, "bold"), relief="flat")
        _st.map("GF.Treeview",
            background=[("selected", C["blue"])],
            foreground=[("selected", "white")])

        self._gelecek_tree = ttk.Treeview(
            tv_outer, columns=_GCOLS, show="headings",
            style="GF.Treeview", selectmode="browse")

        self._gelecek_tree.heading("tarih", text="Tarih",   anchor=tk.CENTER)
        self._gelecek_tree.heading("gun",   text="Gün",     anchor=tk.CENTER)
        self._gelecek_tree.column("tarih",  width=82,  minwidth=70, anchor=tk.CENTER, stretch=False)
        self._gelecek_tree.column("gun",    width=52,  minwidth=44, anchor=tk.CENTER, stretch=False)
        for i, h in enumerate(HOTEL_DEFS):
            short = h["name"].split()[0][:12]
            star  = "★ " if h["our_hotel"] else ""
            self._gelecek_tree.heading(f"h{i}", text=star + short, anchor=tk.CENTER)
            self._gelecek_tree.column(f"h{i}", width=80, minwidth=60,
                                      anchor=tk.CENTER, stretch=False)
        self._gelecek_tree.heading("r_ort", text="R.Ort.", anchor=tk.CENTER)
        self._gelecek_tree.column("r_ort", width=70, minwidth=55, anchor=tk.CENTER, stretch=False)
        self._gelecek_tree.heading("eur", text="Bizim €", anchor=tk.CENTER)
        self._gelecek_tree.column("eur", width=68, minwidth=55, anchor=tk.CENTER, stretch=False)

        # Satır renk etiketleri
        self._gelecek_tree.tag_configure("pos_cheap",
            foreground=C["green"],   background=C["surface"],
            font=("Courier New", 9, "bold"))
        self._gelecek_tree.tag_configure("pos_exp",
            foreground=C["orange"],  background=C["surface"])
        self._gelecek_tree.tag_configure("normal",
            foreground=C["text"],    background=C["surface"])
        self._gelecek_tree.tag_configure("alt",
            foreground=C["text"],    background="#0f1a2e")
        self._gelecek_tree.tag_configure("weekend",
            foreground=C["gold"],    background=C["surface"])

        gxsb = ttk.Scrollbar(tv_outer, orient=tk.HORIZONTAL,
                              command=self._gelecek_tree.xview)
        gysb = ttk.Scrollbar(tv_outer, orient=tk.VERTICAL,
                              command=self._gelecek_tree.yview)
        self._gelecek_tree.configure(
            xscrollcommand=gxsb.set, yscrollcommand=gysb.set)
        gxsb.pack(side=tk.BOTTOM, fill=tk.X)
        gysb.pack(side=tk.RIGHT,  fill=tk.Y)
        self._gelecek_tree.pack(fill=tk.BOTH, expand=True)
        self._gelecek_tree.bind("<Double-1>", self._gelecek_tarih_oneri)

        # ── Log (kompakt) ────────────────────────────────────────
        self.gelecek_log = ScrolledText(
            t, state=tk.DISABLED, wrap=tk.WORD,
            font=("Courier New", 8), bg="#0d0d1a",
            fg="#c8d0e0", relief=tk.FLAT, height=5)
        self.gelecek_log.pack(fill=tk.X, padx=8, pady=(0, 6))
        self._tag_gelecek()

    def _tag_gelecek(self):
        l = self.gelecek_log
        l.tag_config("title", font=("Helvetica", 10, "bold"),
                     foreground=C["gold"], justify="center", spacing1=4)
        l.tag_config("ok",    font=("Courier New", 9), foreground=C["green"])
        l.tag_config("err",   font=("Courier New", 9), foreground=C["red"])
        l.tag_config("info",  font=("Courier New", 9), foreground=C["muted"])
        l.tag_config("comp",  font=("Courier New", 9), foreground=C["text"], lmargin1=10)

    def _glog(self, text, tag=None):
        l = self.gelecek_log
        l.config(state=tk.NORMAL)
        (l.insert(tk.END, text, tag) if tag else l.insert(tk.END, text))
        l.see(tk.END)
        l.config(state=tk.DISABLED)

    def _start_gelecek_scrape(self):
        bas_str = self.gelecek_bas_var.get().strip()
        bit_str = self.gelecek_bit_var.get().strip()
        try:
            bas = datetime.datetime.strptime(bas_str, "%d.%m.%Y").date()
            bit = datetime.datetime.strptime(bit_str, "%d.%m.%Y").date()
        except ValueError:
            messagebox.showerror("Hata", "Tarih formatı hatalı.\nÖrnek: 20.03.2026")
            return
        if bit < bas:
            messagebox.showerror("Hata", "Bitiş tarihi başlangıçtan önce olamaz.")
            return
        gun_sayisi = (bit - bas).days + 1
        if gun_sayisi > 60:
            if not messagebox.askyesno(
                    "Uyarı",
                    f"{gun_sayisi} günlük tarih aralığı seçildi.\nİşlem uzun sürebilir. Devam edilsin mi?"):
                return
        self.gelecek_btn.config(state=tk.DISABLED)
        self.gelecek_log.config(state=tk.NORMAL)
        self.gelecek_log.delete(1.0, tk.END)
        self.gelecek_log.config(state=tk.DISABLED)
        threading.Thread(
            target=self._run_gelecek_scrape, args=(bas, bit), daemon=True).start()

    def _run_gelecek_scrape(self, bas: datetime.date, bit: datetime.date):
        driver = None
        results = {}   # {tarih_str: {otel_adı: fiyat_str}}
        try:
            if not SELENIUM_OK:
                self._glog("✗ Selenium eksik.\n", "err")
                return
            if not XLSX_OK:
                self._glog("✗ openpyxl eksik — pip install openpyxl\n", "err")
                return

            gun_sayisi = (bit - bas).days + 1
            tarihler   = [bas + datetime.timedelta(days=i) for i in range(gun_sayisi)]

            self._glog(f"Toplam {gun_sayisi} gün · {len(HOTEL_DEFS)} otel\n", "title")
            self._glog(f"{bas.strftime('%d.%m.%Y')} — {bit.strftime('%d.%m.%Y')}\n\n", "info")
            self.gelecek_status.config(text="Tarayıcı başlatılıyor...")

            svc  = ChromeService(ChromeDriverManager().install(),
                                  service_args=["--log-level=OFF"])
            opts = webdriver.ChromeOptions()
            opts.add_argument("--disable-gpu")
            opts.add_argument("--window-size=1920,1080")
            opts.add_argument("--log-level=3")
            opts.add_argument("--disable-extensions")
            opts.add_argument("--disable-blink-features=AutomationControlled")
            opts.add_experimental_option("excludeSwitches", ["enable-automation"])
            opts.add_experimental_option("useAutomationExtension", False)
            driver = webdriver.Chrome(service=svc, options=opts)
            driver.minimize_window()
            wait = WebDriverWait(driver, WAIT_TIMEOUT)
            self._glog("✓ Tarayıcı hazır.\n\n", "info")

            for tarih in tarihler:
                checkin   = tarih
                checkout  = tarih + datetime.timedelta(days=1)
                dp        = (f"dr-{checkin.strftime('%Y%m%d')}"
                             f"-{checkout.strftime('%Y%m%d')}-s")
                tarih_str = tarih.strftime("%d.%m.%Y")
                gun_adi   = GUN_ADLARI[tarih.weekday()]

                self._glog(f"\n📅 {tarih_str}  ({gun_adi})\n", "title")
                self.gelecek_status.config(
                    text=f"{tarih_str} ({tarihler.index(tarih)+1}/{gun_sayisi}) çekiliyor...")

                gun_prices = {}
                avail_dict = {}
                for h in HOTEL_DEFS:
                    url = (f"https://www.trivago.com.tr/tr/lm/{h['slug']}"
                           f"?search={h['id']};{dp};drs-40;rc-1-1")
                    self._glog(
                        f"  {'★' if h['our_hotel'] else '•'} {h['name']}... ", "comp")
                    price, status, _ = scrape_price_with_retry(
                        driver, wait, url,
                        expected_hotel_name=h["name"], expected_hotel_id=h["id"])
                    gun_prices[h["name"]] = price
                    avail_dict[h["name"]] = status
                    tag = "ok" if status == "OK" else ("err" if status == "ERROR" else "info")
                    self._glog(f"{price}\n", tag)
                    time.sleep(1.5)

                results[tarih_str] = gun_prices

                # DB'ye kaydet
                db_cfg = self.db_cfg
                if db_cfg.get("enabled"):
                    err = _db.save_future_prices(
                        db_cfg, db_cfg.get("tenant_id", 1),
                        tarih, gun_prices, avail_dict)
                    if err:
                        self._glog(f"  ⚠ DB hatası: {err}\n", "err")
                    else:
                        self._glog(f"  💾 DB'ye kaydedildi.\n", "info")

            # Uyarılar
            db_cfg = self.db_cfg
            if db_cfg.get("enabled") and results:
                iso_results = {}
                for ts, gp in results.items():
                    try:
                        d = datetime.datetime.strptime(ts, "%d.%m.%Y").date()
                        iso_results[d.isoformat()] = {
                            name: (parse_price_int(p) or "DOLU"
                                   if p in ("SOLD_OUT", "DOLU") else parse_price_int(p))
                            for name, p in gp.items()
                        }
                    except Exception:
                        pass
                try:
                    _alerts.run_future(db_cfg, iso_results,
                                       db_cfg.get("tenant_id", 1))
                except Exception as ae:
                    self._glog(f"  ⚠ Alert hatası: {ae}\n", "err")

            # Tablo güncelle
            self.root.after(0, lambda r=dict(results): self._gelecek_tablo_doldur(r))

            # Excel'e kaydet (isteğe bağlı)
            if self._gelecek_excel_var.get():
                self._glog("\n💾 Excel'e kaydediliyor...\n", "info")
                excel_yolu = self._gelecek_excel_kaydet(results, bas, bit)
                self._glog(f"✓ Kaydedildi: {excel_yolu}\n", "ok")
                self.gelecek_status.config(text=f"✓ Tamamlandı — {excel_yolu}")
                self.root.after(200, lambda: messagebox.showinfo(
                    "Tamamlandı", f"Excel dosyası oluşturuldu:\n{excel_yolu}"))
            else:
                self.gelecek_status.config(text=f"✓ Tamamlandı — {gun_sayisi} gün DB'ye kaydedildi.")

        except Exception as e:
            import traceback
            self._glog(f"\n✗ HATA: {e}\n", "err")
            self._glog(traceback.format_exc(), "err")
            self.gelecek_status.config(text=f"✗ Hata: {e}")
        finally:
            if driver:
                try:
                    driver.quit()
                except Exception:
                    pass
            self.gelecek_btn.config(state=tk.NORMAL)

    def _gelecek_excel_kaydet(self, results: dict,
                               bas: datetime.date, bit: datetime.date) -> str:
        from openpyxl.styles import Font, PatternFill, Alignment
        from openpyxl.utils import get_column_letter

        dosya_adi  = "gelecek fiyatlandırmalar.xlsx"
        dosya_yolu = os.path.join(self.app_path, dosya_adi)

        wb = _openpyxl.Workbook()
        ws = wb.active
        ws.title = f"{bas.strftime('%d.%m')}-{bit.strftime('%d.%m.%Y')}"

        # Stiller — aydınlık tema
        fill_title    = PatternFill("solid", fgColor="1F4E79")   # koyu mavi başlık
        fill_header   = PatternFill("solid", fgColor="2E75B6")   # orta mavi sütun başlığı
        fill_our      = PatternFill("solid", fgColor="E2EFDA")   # açık yeşil (bizim otel)
        fill_even     = PatternFill("solid", fgColor="FFFFFF")   # beyaz
        fill_odd      = PatternFill("solid", fgColor="F2F7FB")   # çok açık mavi

        font_title    = Font(bold=True, color="FFFFFF", size=13)
        font_sub      = Font(color="BDD7EE", size=9)
        font_hdr_gold = Font(bold=True, color="FFFFFF", size=9)
        font_hdr_our  = Font(bold=True, color="FFFFFF", size=9)
        font_normal   = Font(color="1F1F1F", size=9)
        font_our      = Font(bold=True, color="375623", size=9)

        center = Alignment(horizontal="center", vertical="center")

        # Satır 1: Başlık
        n_cols = len(HOTEL_DEFS) + 2
        title_end = get_column_letter(n_cols)
        ws.merge_cells(f"A1:{title_end}1")
        ws["A1"] = "Gelecek Fiyatlandırmalar — Ibis Styles Ankara"
        ws["A1"].font      = font_title
        ws["A1"].fill      = fill_title
        ws["A1"].alignment = center
        ws.row_dimensions[1].height = 24

        # Satır 2: Alt başlık
        ws.merge_cells(f"A2:{title_end}2")
        olusturma = datetime.datetime.now().strftime("%d.%m.%Y %H:%M")
        ws["A2"] = (f"{bas.strftime('%d.%m.%Y')} – {bit.strftime('%d.%m.%Y')}"
                    f"    |    Oluşturulma: {olusturma}")
        ws["A2"].font      = font_sub
        ws["A2"].fill      = fill_title
        ws["A2"].alignment = center
        ws.row_dimensions[2].height = 18

        # Satır 3: Sütun başlıkları
        ws["A3"] = "Tarih"
        ws["B3"] = "Gün"
        for cell in (ws["A3"], ws["B3"]):
            cell.font      = font_hdr_gold
            cell.fill      = fill_header
            cell.alignment = center

        for j, h in enumerate(HOTEL_DEFS):
            col = get_column_letter(j + 3)
            c = ws[f"{col}3"]
            c.value     = h["name"]
            c.font      = font_hdr_our if h["our_hotel"] else font_hdr_gold
            c.fill      = fill_our if h["our_hotel"] else fill_header
            c.alignment = center
        ws.row_dimensions[3].height = 28

        # Veri satırları
        for i, (tarih_str, gun_prices) in enumerate(results.items()):
            row_num  = i + 4
            row_fill = fill_even if i % 2 == 0 else fill_odd
            try:
                tarih_obj = datetime.datetime.strptime(tarih_str, "%d.%m.%Y").date()
                gun_adi   = GUN_ADLARI[tarih_obj.weekday()]
            except Exception:
                gun_adi = ""

            ws[f"A{row_num}"]           = tarih_str
            ws[f"A{row_num}"].font      = font_normal
            ws[f"A{row_num}"].fill      = row_fill
            ws[f"A{row_num}"].alignment = center

            ws[f"B{row_num}"]           = gun_adi
            ws[f"B{row_num}"].font      = font_normal
            ws[f"B{row_num}"].fill      = row_fill
            ws[f"B{row_num}"].alignment = center

            for j, h in enumerate(HOTEL_DEFS):
                col  = get_column_letter(j + 3)
                fiyat = gun_prices.get(h["name"], "—")
                c = ws[f"{col}{row_num}"]
                c.value     = fiyat
                c.font      = font_our if h["our_hotel"] else font_normal
                c.fill      = fill_our if h["our_hotel"] else row_fill
                c.alignment = center
            ws.row_dimensions[row_num].height = 18

        # Sütun genişlikleri
        ws.column_dimensions["A"].width = 14
        ws.column_dimensions["B"].width = 13
        for j, h in enumerate(HOTEL_DEFS):
            col = get_column_letter(j + 3)
            ws.column_dimensions[col].width = max(16, len(h["name"]) // 2 + 4)

        wb.save(dosya_yolu)
        return dosya_yolu

    # ----------------------------------------------------------
    #  GELECEK — YARDIMCI METODLAR
    # ----------------------------------------------------------

    def _gelecek_hizli(self, gun: int):
        """Hızlı seçim butonları: yarından itibaren N gün."""
        today = datetime.date.today()
        bas   = today + datetime.timedelta(days=1)
        bit   = today + datetime.timedelta(days=gun)
        self.gelecek_bas_var.set(bas.strftime("%d.%m.%Y"))
        self.gelecek_bit_var.set(bit.strftime("%d.%m.%Y"))

    def _gelecek_db_yukle(self):
        """DB'den tarih aralığı yükle, tabloya doldur."""
        db_cfg = self.db_cfg
        if not db_cfg.get("enabled"):
            messagebox.showwarning("DB Bağlı Değil",
                                   "Veritabanı bağlantısı etkin değil.")
            return
        bas_str = self.gelecek_bas_var.get().strip()
        bit_str = self.gelecek_bit_var.get().strip()
        try:
            bas = datetime.datetime.strptime(bas_str, "%d.%m.%Y").date()
            bit = datetime.datetime.strptime(bit_str, "%d.%m.%Y").date()
        except ValueError:
            bas = datetime.date.today() + datetime.timedelta(days=1)
            bit = datetime.date.today() + datetime.timedelta(days=30)

        self.gelecek_status.config(text="DB'den yükleniyor...")

        def _worker():
            try:
                results = _db.get_future_prices(
                    db_cfg, db_cfg.get("tenant_id", 1), bas, bit)
                self.root.after(0, lambda r=results: self._gelecek_tablo_doldur(r))
                self.root.after(0, lambda n=len(results): self.gelecek_status.config(
                    text=f"✓ DB'den {n} tarih yüklendi."))
            except Exception as e:
                self.root.after(0, lambda: self.gelecek_status.config(
                    text=f"✗ DB hatası: {e}"))

        threading.Thread(target=_worker, daemon=True).start()

    def _gelecek_tablo_doldur(self, results_by_date: dict):
        """results_by_date = {date_str: {hotel_name: int|'DOLU'}} → Treeview'i doldur."""
        try:
            eur_kur = float(self.eur_kur_var.get().replace(",", "."))
        except Exception:
            eur_kur = 38.0
        tree = self._gelecek_tree
        for row in tree.get_children():
            tree.delete(row)

        if not results_by_date:
            self.gelecek_status.config(text="Gösterilecek veri yok.")
            return

        def _to_date(s):
            for fmt in ("%Y-%m-%d", "%d.%m.%Y"):
                try:
                    return datetime.datetime.strptime(s, fmt).date()
                except ValueError:
                    pass
            return None

        sorted_dates = sorted(
            [(k, v) for k, v in results_by_date.items() if _to_date(k)],
            key=lambda x: _to_date(x[0]))

        our_hotel_name = next(
            (h["name"] for h in HOTEL_DEFS if h.get("our_hotel")), None)

        for idx, (date_str, prices) in enumerate(sorted_dates):
            d          = _to_date(date_str)
            tarih_fmt  = d.strftime("%d.%m.%Y")
            gun_adi    = GUN_ADLARI[d.weekday()]
            is_weekend = d.weekday() in (4, 5)   # Cuma, Cumartesi

            comp_prices = [
                prices.get(hdef["name"])
                for hdef in HOTEL_DEFS
                if not hdef.get("our_hotel")
                and isinstance(prices.get(hdef["name"]), int)
            ]
            r_ort = (f"{int(sum(comp_prices)/len(comp_prices)):,}".replace(",", ".")
                     if comp_prices else "—")

            row_vals = [tarih_fmt, gun_adi]
            for hdef in HOTEL_DEFS:
                p = prices.get(hdef["name"])
                if isinstance(p, int):
                    row_vals.append(f"{p:,}".replace(",", "."))
                elif p == "DOLU":
                    row_vals.append("DOLU")
                else:
                    row_vals.append("—")
            row_vals.append(r_ort)

            own_price = prices.get(our_hotel_name) if our_hotel_name else None
            # EUR karşılığı
            if isinstance(own_price, int) and eur_kur > 0:
                eur_val = round(own_price / eur_kur)
                row_vals.append(f"€{eur_val}")
            else:
                row_vals.append("—")

            if isinstance(own_price, int) and comp_prices:
                if own_price <= min(comp_prices):
                    tag = "pos_cheap"
                elif own_price >= max(comp_prices):
                    tag = "pos_exp"
                elif is_weekend:
                    tag = "weekend"
                elif idx % 2 == 1:
                    tag = "alt"
                else:
                    tag = "normal"
            elif is_weekend:
                tag = "weekend"
            elif idx % 2 == 1:
                tag = "alt"
            else:
                tag = "normal"

            tree.insert("", tk.END, values=row_vals, tags=(tag,))

    def _fetch_eur_kur(self) -> float:
        """EUR/TRY kurunu çeker. Önce fawazahmed0 (jsdelivr), sonra open.er-api dener."""
        import urllib.request, json
        URLS = [
            ("https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@latest/v1/currencies/eur.json",
             lambda d: float(d["eur"]["try"])),
            ("https://open.er-api.com/v6/latest/EUR",
             lambda d: float(d["rates"]["TRY"])),
        ]
        for url, extractor in URLS:
            try:
                with urllib.request.urlopen(url, timeout=6) as r:
                    data = json.loads(r.read())
                kur = extractor(data)
                if kur and kur > 1:
                    return kur
            except Exception:
                continue
        raise RuntimeError("Kur verisi alınamadı")

    def _gelecek_eur_guncelle(self):
        """EUR/TRY kurunu internetten çek (Gelecek Fiyatlar sekmesi)."""
        def _fetch():
            try:
                kur = self._fetch_eur_kur()
                self.root.after(0, lambda k=kur: (
                    self.eur_kur_var.set(f"{k:.2f}"),
                    self.eur_kur_lbl.config(
                        text=f"Güncellendi: 1€ = {k:.2f} TL", fg=C["green"])))
            except Exception as e:
                self.root.after(0, lambda err=str(e): self.eur_kur_lbl.config(
                    text=f"Hata: {err[:40]}", fg=C["red"]))
        threading.Thread(target=_fetch, daemon=True).start()

    def _gelecek_mail_gonder(self):
        """Mevcut gelecek fiyat tablosunu HTML olarak e-posta ile gönder."""
        cfg = self.email_cfg
        if not cfg.get("php_url") or not cfg.get("recipient"):
            messagebox.showwarning("Uyarı", "Ayarlar sekmesinden PHP URL ve alıcı e-posta girin.")
            return
        tree = self._gelecek_tree
        rows = [tree.item(r, "values") for r in tree.get_children()]
        if not rows:
            messagebox.showwarning("Uyarı", "Önce fiyatları yükleyin.")
            return

        try:
            eur_kur = float(self.eur_kur_var.get().replace(",", "."))
        except Exception:
            eur_kur = 0

        # Başlıklar
        headers = ["Tarih", "Gün"] + [h["name"].split()[0][:10] for h in HOTEL_DEFS] + ["R.Ort.", "Bizim €"]

        # HTML oluştur
        now_str = datetime.datetime.now().strftime("%d.%m.%Y %H:%M")
        header_cells = "".join(
            f'<th style="background:#1e3a5f;color:#e2b96f;padding:6px 10px;'
            f'font-size:11px;border:1px solid #1e2a45;">{h}</th>'
            for h in headers)

        data_rows_html = ""
        for i, row in enumerate(rows):
            bg = "#0d1526" if i % 2 == 0 else "#111c30"
            cells = "".join(
                f'<td style="padding:5px 9px;border:1px solid #1e2a45;'
                f'font-size:11px;text-align:center;">{v}</td>'
                for v in row)
            data_rows_html += f'<tr style="background:{bg};">{cells}</tr>\n'

        eur_info = f"<p style='color:#94a3b8;font-size:11px;'>EUR/TRY Kuru: {eur_kur:.2f}</p>" if eur_kur else ""

        html = f"""<!DOCTYPE html>
<html><head><meta charset="UTF-8"></head>
<body style="background:#0a0f1e;color:#e2e8f0;font-family:Arial,sans-serif;padding:20px;">
<div style="max-width:900px;margin:auto;">
  <h2 style="color:#e2b96f;border-bottom:1px solid #1e3a5f;padding-bottom:8px;">
    📆 Gelecek Fiyat Raporu</h2>
  <p style="color:#94a3b8;font-size:12px;">{now_str} &nbsp;•&nbsp; Ibis Styles Ankara</p>
  {eur_info}
  <table style="width:100%;border-collapse:collapse;margin-top:12px;">
    <thead><tr>{header_cells}</tr></thead>
    <tbody>{data_rows_html}</tbody>
  </table>
  <p style="color:#475569;font-size:10px;margin-top:16px;">
    Bu rapor Hinsig Revenue Intelligence tarafından otomatik oluşturulmuştur.</p>
</div></body></html>"""

        def _send():
            err = email_gonder(cfg, html, f"Gelecek Fiyat Raporu — {now_str}")
            if err:
                self.root.after(0, lambda e=err: messagebox.showerror("E-posta Hatası", e))
            else:
                self.root.after(0, lambda: messagebox.showinfo(
                    "E-posta", f"✅ Gelecek fiyat raporu gönderildi.\n{cfg['recipient']}"))
        threading.Thread(target=_send, daemon=True).start()

    def _gelecek_grafik_goster(self):
        """Mevcut gelecek fiyat tablosundan grafik oluşturur — ayrı pencerede açılır."""
        if not MPLOT_OK:
            messagebox.showerror("Hata", "matplotlib yüklü değil.\npip install matplotlib")
            return
        tree = self._gelecek_tree
        rows = [tree.item(r, "values") for r in tree.get_children()]
        if not rows:
            messagebox.showwarning("Uyarı", "Önce fiyatları yükleyin.")
            return

        try:
            eur_kur = float(self.eur_kur_var.get().replace(",", "."))
        except Exception:
            eur_kur = 0

        # Veriyi parse et: {hotel_name: [(tarih, fiyat), ...]}
        hotel_names = [h["name"] for h in HOTEL_DEFS]
        our_name    = next((h["name"] for h in HOTEL_DEFS if h.get("our_hotel")), None)
        tarihs      = []
        data        = {name: [] for name in hotel_names}

        for row in rows:
            tarih = row[0]  # "17.03.2026"
            tarihs.append(tarih)
            for i, hdef in enumerate(HOTEL_DEFS):
                val_str = row[2 + i]
                try:
                    val = int(val_str.replace(".", "").replace(",", ""))
                except Exception:
                    val = None
                data[hdef["name"]].append(val)

        # Grafik penceresi
        win = tk.Toplevel(self.root)
        win.title("Gelecek Fiyat Grafiği")
        win.configure(bg=C["bg"])
        win.geometry("1000x580")

        COLORS = ["#4ade80", "#e2b96f", "#60a5fa", "#fb923c",
                  "#f87171", "#a78bfa", "#34d399", "#f472b6"]

        fig = Figure(figsize=(8.5, 4.8), dpi=96, facecolor=C["bg"])
        fig.subplots_adjust(left=0.09, right=0.97, top=0.88, bottom=0.20)
        ax = fig.add_subplot(111, facecolor="#0d0d1a")

        ax.tick_params(axis="both", colors=C["muted"], labelsize=8)
        for spine in ax.spines.values():
            spine.set_edgecolor("#1e2a45")
        ax.set_title("Gelecek Fiyat Karşılaştırması", fontsize=12,
                     color=C["gold"], pad=10, fontweight="bold")
        ax.set_ylabel("Fiyat (TL)", fontsize=9, color=C["muted"])
        ax.grid(True, color="#1e2a45", alpha=0.6, linestyle="--", linewidth=0.8)
        ax.yaxis.set_major_formatter(
            matplotlib.ticker.FuncFormatter(
                lambda v, _: f"{int(v):,}".replace(",", ".")))

        x_pos  = list(range(len(tarihs)))
        plotted = []
        for idx, hdef in enumerate(HOTEL_DEFS):
            name = hdef["name"]
            vals = data[name]
            # None olanları atla ama x konumunu koru
            xs = [x_pos[i] for i, v in enumerate(vals) if v is not None]
            ys = [v           for v in vals            if v is not None]
            if not ys:
                continue
            clr = COLORS[idx % len(COLORS)]
            lw  = 2.8 if hdef.get("our_hotel") else 1.6
            ls  = "-"  if hdef.get("our_hotel") else "--"
            ax.plot(xs, ys, color=clr, linewidth=lw, linestyle=ls,
                    marker="o", markersize=4, zorder=3 if hdef.get("our_hotel") else 2)
            plotted.append((name, clr, ys[-1], hdef.get("our_hotel", False)))

        # X ekseni etiketleri
        step = max(1, len(tarihs) // 10)
        ax.set_xticks(x_pos[::step])
        ax.set_xticklabels(tarihs[::step], rotation=40, ha="right",
                           fontsize=7.5, color=C["muted"])

        # EUR ikinci eksen
        if eur_kur > 0:
            ax2 = ax.twinx()
            ylim = ax.get_ylim()
            ax2.set_ylim(ylim[0] / eur_kur, ylim[1] / eur_kur)
            ax2.set_ylabel("Fiyat (€)", fontsize=9, color=C["muted"])
            ax2.tick_params(colors=C["muted"], labelsize=8)
            ax2.yaxis.set_major_formatter(
                matplotlib.ticker.FuncFormatter(lambda v, _: f"€{int(v)}"))
            for spine in ax2.spines.values():
                spine.set_edgecolor("#1e2a45")

        # Sol: grafik
        chart_frm = tk.Frame(win, bg=C["bg"])
        chart_frm.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        canvas = FigureCanvasTkAgg(fig, master=chart_frm)
        canvas.draw()
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)

        # Sağ: legend
        leg_frm = tk.Frame(win, bg=C["surface"], width=190, padx=12, pady=14)
        leg_frm.pack(side=tk.LEFT, fill=tk.Y, padx=(4, 0))
        leg_frm.pack_propagate(False)
        tk.Label(leg_frm, text="Oteller", font=("Helvetica", 9, "bold"),
                 bg=C["surface"], fg=C["gold"]).pack(anchor=tk.W, pady=(0, 8))
        for name, clr, last_price, is_own in plotted:
            row_f = tk.Frame(leg_frm, bg=C["surface"])
            row_f.pack(fill=tk.X, pady=2)
            cv = tk.Canvas(row_f, width=22, height=3, bg=C["surface"], highlightthickness=0)
            cv.pack(side=tk.LEFT, padx=(0, 6))
            cv.create_line(0, 1, 22, 1, fill=clr, width=2 if is_own else 1)
            short = name.split()[0][:14]
            price_txt = f"  {last_price:,}₺".replace(",", ".") if last_price else ""
            lbl_text = f"{'★ ' if is_own else ''}{short}{price_txt}"
            tk.Label(row_f, text=lbl_text,
                     font=("Helvetica", 8, "bold" if is_own else "normal"),
                     bg=C["surface"],
                     fg=C["gold"] if is_own else C["text"]).pack(side=tk.LEFT)

        if eur_kur > 0:
            tk.Label(leg_frm, text=f"\n1€ = {eur_kur:.2f} TL",
                     font=("Helvetica", 7), bg=C["surface"],
                     fg=C["muted"]).pack(anchor=tk.W, pady=(10, 0))

    def _gelecek_tarih_oneri(self, event):
        """Çift tıklama → seçili tarih için fiyat önerisi popup."""
        sel = self._gelecek_tree.selection()
        if not sel:
            return
        vals = self._gelecek_tree.item(sel[0], "values")
        if not vals:
            return

        tarih_str = vals[0]   # dd.mm.yyyy
        try:
            hedef_tarih = datetime.datetime.strptime(tarih_str, "%d.%m.%Y").date()
        except ValueError:
            return

        # Satırdan fiyatları yeniden oluştur
        prices = {}
        for i, hdef in enumerate(HOTEL_DEFS):
            raw = vals[2 + i]    # 0=tarih, 1=gün, 2+i=otel
            prices[hdef["name"]] = raw if raw not in ("—", "DOLU") else ""

        doluluk = self.doluluk_var.get()
        try:
            taban = int(self.taban_var.get())
        except (ValueError, TypeError):
            taban = TABAN_FIYAT

        # Anemon referans fiyatı — özellikle DOLU günler için
        anemon_ref_price = None
        if self.db_cfg.get("enabled"):
            try:
                amap = _db.get_anemon_price_range(
                    self.db_cfg, self.db_cfg.get("tenant_id", 1),
                    hedef_tarih, hedef_tarih)
                anemon_ref_price = amap.get(hedef_tarih.isoformat())
            except Exception:
                pass

        sonuc = fiyat_oneri_hesapla(prices, doluluk, taban,
                                    hedef_tarih=hedef_tarih,
                                    anemon_ref=anemon_ref_price)
        if not sonuc:
            messagebox.showinfo("Öneri",
                                "Bu tarih için yeterli rakip verisi yok.")
            return

        gun_adi = GUN_ADLARI[hedef_tarih.weekday()]
        lines   = [
            f"📅 {tarih_str}  ({gun_adi})",
            "",
            f"💡 Önerilen Fiyat  : {sonuc['oneri']:,} TL".replace(",", "."),
        ]
        if sonuc.get("bizim"):
            lines.append(
                f"🏨 Mevcut Fiyatınız: {sonuc['bizim']:,} TL".replace(",", "."))
        lines += [
            f"📊 Rakip Ort.      : {sonuc['rakip_ort']:,} TL".replace(",", "."),
            f"   En Ucuz         : {sonuc['rakip_min']:,} TL ({sonuc['rakip_min_otel']})".replace(",", "."),
            f"   En Pahalı       : {sonuc['rakip_max']:,} TL ({sonuc['rakip_max_otel']})".replace(",", "."),
            "",
            "📌 Faktörler:",
        ]
        for lbl, delta, _ in sonuc["faktorler"]:
            sign = f"+{delta:.1f}" if delta >= 0 else f"{delta:.1f}"
            lines.append(f"  • {lbl}  ({sign}%)")
        if sonuc.get("uyarilar"):
            lines.append("")
            lines.append("⚠ Uyarılar:")
            for u in sonuc["uyarilar"]:
                lines.append(f"  • {u}")

        messagebox.showinfo(f"Fiyat Önerisi — {tarih_str}", "\n".join(lines))

    def _run_future_auto_scan(self):
        """Gece otomatik tarama — 30 günlük gelecek fiyat scrape (headless)."""
        db_cfg = self.db_cfg
        if not db_cfg.get("enabled") or not SELENIUM_OK:
            return

        cfg       = self.email_cfg
        days      = int(cfg.get("future_scan_days", 30))
        today     = datetime.date.today()
        bas       = today + datetime.timedelta(days=1)
        bit       = today + datetime.timedelta(days=days)
        tarihler  = [bas + datetime.timedelta(days=i)
                     for i in range((bit - bas).days + 1)]
        tenant_id = db_cfg.get("tenant_id", 1)
        iso_results: dict = {}

        driver = None
        try:
            svc  = ChromeService(ChromeDriverManager().install(),
                                  service_args=["--log-level=OFF"])
            opts = webdriver.ChromeOptions()
            opts.add_argument("--disable-gpu")
            opts.add_argument("--window-size=1920,1080")
            opts.add_argument("--log-level=3")
            opts.add_argument("--disable-extensions")
            opts.add_argument("--disable-blink-features=AutomationControlled")
            opts.add_experimental_option("excludeSwitches", ["enable-automation"])
            opts.add_experimental_option("useAutomationExtension", False)
            driver = webdriver.Chrome(service=svc, options=opts)
            driver.minimize_window()
            wait = WebDriverWait(driver, WAIT_TIMEOUT)

            for tarih in tarihler:
                dp = (f"dr-{tarih.strftime('%Y%m%d')}"
                      f"-{(tarih + datetime.timedelta(days=1)).strftime('%Y%m%d')}-s")
                gun_prices = {}
                avail_dict = {}

                for h in HOTEL_DEFS:
                    url = (f"https://www.trivago.com.tr/tr/lm/{h['slug']}"
                           f"?search={h['id']};{dp};drs-40;rc-1-1")
                    price_str, status, _ = scrape_price_with_retry(
                        driver, wait, url,
                        expected_hotel_name=h["name"], expected_hotel_id=h["id"])
                    gun_prices[h["name"]] = price_str
                    avail_dict[h["name"]] = status
                    time.sleep(1.2)

                _db.save_future_prices(
                    db_cfg, tenant_id, tarih, gun_prices, avail_dict)

                iso_results[tarih.isoformat()] = {
                    name: (parse_price_int(p) if status != "SOLD_OUT"
                           else "DOLU")
                    for name, p in gun_prices.items()
                    for status in [avail_dict.get(name, "OK")]
                }

            try:
                _alerts.run_future(db_cfg, iso_results, tenant_id)
            except Exception:
                pass

        except Exception:
            pass
        finally:
            if driver:
                try:
                    driver.quit()
                except Exception:
                    pass

        # Durum güncelle
        self._future_tarama_bugun = today
        self.email_cfg["future_tarama_bugun"] = str(today)
        save_email_config(self.app_path, self.email_cfg)

    def _guncelle_doluluk_label(self):
        self.doluluk_lbl.config(text=f"%{self.doluluk_var.get()}")

    def _doluluk_db_guncelle(self):
        """Bugünün doluluğunu daily_snapshot'tan çekip slider'ı günceller."""
        if not self.db_cfg.get("enabled"):
            return
        try:
            snaps = _db.get_snapshots_for_date(
                self.db_cfg, self.db_cfg.get("tenant_id", 1),
                datetime.date.today(), days_back=1)
            if snaps:
                occ = int(snaps[-1].get("occupancy_pct", 0))
                self.doluluk_var.set(occ)
                self.doluluk_lbl.config(text=f"%{occ}")
                self.doluluk_kaynak_lbl.config(
                    text=f"Opera PDF'den otomatik: %{occ}", fg=C["green"])
        except Exception:
            pass

    # ----------------------------------------------------------
    #  LOG
    # ----------------------------------------------------------

    def _slog(self, text, tag=None):
        l = self.scraper_log
        l.config(state=tk.NORMAL)
        (l.insert(tk.END, text, tag) if tag else l.insert(tk.END, text))
        l.see(tk.END)
        l.config(state=tk.DISABLED)

    def _olog(self, text, tag=None):
        l = self.oneri_log
        l.config(state=tk.NORMAL)
        (l.insert(tk.END, text, tag) if tag else l.insert(tk.END, text))
        l.see(tk.END)
        l.config(state=tk.DISABLED)

    def _oclear(self):
        self.oneri_log.config(state=tk.NORMAL)
        self.oneri_log.delete(1.0, tk.END)
        self.oneri_log.config(state=tk.DISABLED)

    # ----------------------------------------------------------
    #  HOŞGELDİN
    # ----------------------------------------------------------

    def _print_welcome(self):
        self._slog("=" * 50 + "\n", "info")
        self._slog("  Hinsig  v9.0\n", "title")
        self._slog(f"  {datetime.datetime.now().strftime('%d %B %Y  %H:%M')}\n", "info")
        self._slog("=" * 50 + "\n\n", "info")
        self._slog("Takip edilen oteller:\n", "info")
        for h in build_hotel_list()[0]:
            self._slog(
                f"  {'★' if h['our_hotel'] else '•'} {h['name']}\n",
                "our" if h["our_hotel"] else "comp")
        self._slog("\n▶ fiyatları çekmek için butona basın.\n", "info")
        self._slog("⏱ otomatik mod için zamanlayıcıyı başlatın.\n\n", "info")

    # ----------------------------------------------------------
    #  SCRAPER
    # ----------------------------------------------------------

    def _start_scrape(self):
        self.scrape_btn.config(state=tk.DISABLED)
        self.scraper_log.config(state=tk.NORMAL)
        self.scraper_log.delete(1.0, tk.END)
        self.scraper_log.config(state=tk.DISABLED)
        threading.Thread(target=self._run_scrape, daemon=True).start()

    def _run_scrape(self):
        driver     = None
        final      = []
        prices_out = {}
        change_out = {}
        # DB: çekim başlangıç kaydı
        db_cfg = self.db_cfg
        log_id = None
        if db_cfg.get("enabled"):
            log_id = _db.get_or_create_slot_session(
                db_cfg, db_cfg.get("tenant_id", 1), triggered_by="manual")
            self._last_scrape_log_id = log_id
        try:
            if not SELENIUM_OK:
                self._slog("✗ selenium eksik.\n", "err")
                return

            hotels, dp = build_hotel_list()
            now_str    = datetime.datetime.now().strftime("%d-%b-%Y %H:00")

            self._slog(f"\n⏰ {datetime.datetime.now().strftime('%H:%M:%S')}\n", "info")
            self._slog(f"📅 {dp}\n\n", "info")
            self.scraper_status.config(text="Tarayıcı başlatılıyor...")

            svc  = ChromeService(ChromeDriverManager().install(),
                                  service_args=["--log-level=OFF"])
            opts = webdriver.ChromeOptions()
            opts.add_argument("--disable-gpu")
            opts.add_argument("--window-size=1920,1080")
            opts.add_argument("--log-level=3")
            opts.add_argument("--disable-extensions")
            opts.add_argument("--disable-blink-features=AutomationControlled")
            opts.add_experimental_option("excludeSwitches", ["enable-automation"])
            opts.add_experimental_option("useAutomationExtension", False)
            driver = webdriver.Chrome(service=svc, options=opts)
            driver.minimize_window()
            wait = WebDriverWait(driver, WAIT_TIMEOUT)
            self._slog("✓ Tarayıcı hazır.\n\n", "info")

            alerts = []
            avail_out = {}
            for i, hotel in enumerate(hotels):
                name = hotel["name"]
                self.scraper_status.config(text=f"{name} ({i+1}/{len(hotels)})")
                self._slog(
                    f"{'★' if hotel['our_hotel'] else '•'} {name}\n",
                    "our" if hotel["our_hotel"] else "comp")

                price, status, avail_txt = scrape_price_with_retry(
                    driver, wait, hotel["url"],
                    expected_hotel_name=hotel["name"], expected_hotel_id=hotel.get("id", ""))
                change        = check_change(name, price)
                prices_out[name] = price
                change_out[name] = change or ""
                avail_out[name]  = status

                ctxt = f"  {change}" if change else ""
                avail_icon = {"OK": "✓", "SOLD_OUT": "🔥", "LOW_AVAIL": "⚠", "ERROR": "✗"}.get(status, "?")
                avail_label = f"  [{avail_txt}]" if avail_txt and status == "LOW_AVAIL" else ""
                stxt = f"   {avail_icon} {price}{ctxt}{avail_label}"
                log_tag = "alert" if (change or status in ("SOLD_OUT", "LOW_AVAIL")) else "info"
                self._slog(stxt + "\n", log_tag)
                if change:
                    alerts.append(f"{name}: {price} ({change})")
                if status == "SOLD_OUT" and not hotel["our_hotel"]:
                    alerts.append(f"🔥 {name} DOLU — fiyat artırma fırsatı!")
                elif status == "LOW_AVAIL" and not hotel["our_hotel"]:
                    alerts.append(f"⚠ {name} son odalar — talep yüksek!")
                final.append({"name": name, "price": price,
                               "status": status, "change": change,
                               "our_hotel": hotel["our_hotel"]})
                time.sleep(2)

            self.last_avail = avail_out

            self.last_prices = prices_out
            self.root.after(0, self._home_guncelle)   # ana sayfa kartlarını hemen güncelle
            self.root.after(0, lambda: self._scraper_tablo_guncelle(final))

            # Özet
            self._slog("\n" + "─" * 40 + "\n", "info")
            self._slog("  FİYAT ÖZETİ\n", "title")
            self._slog("─" * 40 + "\n", "info")
            our = next((r for r in final if r["our_hotel"]), None)
            if our:
                self._slog(f"★ {our['name']}: {our['price']}\n", "our")
            for r in final:
                if not r["our_hotel"]:
                    ct   = f"  {r['change']}" if r["change"] else ""
                    avail_badge = {"SOLD_OUT": " 🔥DOLU", "LOW_AVAIL": " ⚠SonOda", "OK": "", "ERROR": ""}.get(r["status"], "")
                    ltag = "alert" if (r["change"] or r["status"] in ("SOLD_OUT", "LOW_AVAIL")) else "comp"
                    self._slog(f"  • {r['name']}: {r['price']}{ct}{avail_badge}\n", ltag)

            # Müsaitlik uyarıları
            avail_alerts = [a for a in alerts if "DOLU" in a or "son odalar" in a]
            if avail_alerts:
                self._slog("\n🔥 MÜSAİTLİK UYARILARI:\n", "alert")
                for a in avail_alerts:
                    self._slog(f"  {a}\n", "alert")

            if alerts:
                msg = "\n".join(alerts)

                # Telegram uyarısı
                tg_cfg = self.email_cfg
                if tg_cfg.get("tg_enabled") and tg_cfg.get("tg_token") and tg_cfg.get("tg_chat_id"):
                    zaman = datetime.datetime.now().strftime("%H:%M")
                    tg_mesaj = (f"🏨 Hinsig Fiyat Uyarısı [{zaman}]\n"
                                + "\n".join(f"• {a}" for a in alerts))
                    threading.Thread(
                        target=telegram_gonder,
                        args=(tg_cfg["tg_token"], tg_cfg["tg_chat_id"], tg_mesaj),
                        daemon=True
                    ).start()

            self._slog(
                f"\n✓ {datetime.datetime.now().strftime('%H:%M:%S')}\n", "info")
            self.scraper_status.config(
                text=f"✓ Tamamlandı — {datetime.datetime.now().strftime('%H:%M')}")

            # DB: pipeline ile fiyatları kaydet + alert tespiti
            if db_cfg.get("enabled") and log_id and final:
                today = datetime.date.today()
                stats = _pipeline.process_scrape_results(
                    db_cfg, log_id, final, today,
                    tenant_id=db_cfg.get("tenant_id", 1))
                _db.close_session(db_cfg, log_id, "success",
                                  hotels_scraped=stats["saved"],
                                  error_count=stats["errors"])
                self._slog(
                    f"✓ DB: {stats['saved']} kayıt · {stats['skipped']} atlandı\n", "info")

                # Alert tespiti
                new_alerts = _alerts.run(
                    db_cfg, log_id, final, today,
                    tenant_id=db_cfg.get("tenant_id", 1))
                if new_alerts:
                    self._guncelle_uyari_badge(len(new_alerts))
                    # DB alertlerini Telegram'a gönder
                    tg_cfg = self.email_cfg
                    if (tg_cfg.get("tg_enabled")
                            and tg_cfg.get("tg_token")
                            and tg_cfg.get("tg_chat_id")):
                        kritik = [a for a in new_alerts
                                  if a.get("severity") in ("critical", "warning")]
                        if kritik:
                            zaman = datetime.datetime.now().strftime("%H:%M")
                            tg_mesaj = (
                                f"🔔 Hinsig Uyarılar [{zaman}]\n\n"
                                + "\n".join(f"• {a['message']}" for a in kritik)
                                + "\n\n✅ Onaylamak ve silmek için: /temizle"
                            )
                            threading.Thread(
                                target=telegram_gonder,
                                args=(tg_cfg["tg_token"],
                                      tg_cfg["tg_chat_id"], tg_mesaj),
                                daemon=True
                            ).start()

            # Fiyat önerisini otomatik güncelle
            self.root.after(300, self._hesapla_oneri)

        except Exception as e:
            self._slog(f"\n✗ HATA: {e}\n", "err")
            import traceback
            self._slog(traceback.format_exc(), "err")
            if db_cfg.get("enabled") and log_id:
                _db.close_session(db_cfg, log_id, "error", error=str(e))
        finally:
            if driver:
                try:
                    driver.quit()
                except Exception:
                    pass
            self.scrape_btn.config(state=tk.NORMAL)

    # ----------------------------------------------------------
    #  FİYAT ÖNERİSİ
    # ----------------------------------------------------------

    def _db_den_yukle(self):
        """DB'den en son fiyatları okuyup öneri hesaplar (her zaman DB'den taze veri)."""
        if not self.db_cfg.get("enabled"):
            self.oneri_status.config(text="⚠ Veritabanı aktif değil.")
            return
        self.oneri_status.config(text="DB'den okunuyor...")

        def _yukle():
            try:
                tenant_id = self.db_cfg.get("tenant_id", 1)
                prices = _analytics.get_latest_prices(self.db_cfg, tenant_id)
            except Exception as e:
                self.root.after(0, lambda err=str(e): self.oneri_status.config(
                    text=f"✗ DB bağlantı hatası: {err}"))
                return
            if not prices:
                self.root.after(0, lambda: self.oneri_status.config(
                    text="⚠ DB'de fiyat verisi yok — önce Fiyat Botu ile çekin."))
                return
            self.last_prices = prices
            self.root.after(0, lambda: self.oneri_status.config(
                text=f"✓ DB'den {len(prices)} otel yüklendi — hesaplanıyor..."))
            self.root.after(100, self._hesapla_oneri)

        threading.Thread(target=_yukle, daemon=True).start()

    def _hesapla_oneri(self):
        if not self.last_prices:
            if self.db_cfg.get("enabled"):
                # DB etkinse önce oradan yükle, sonra hesapla
                self._db_den_yukle()
                return
            self.oneri_status.config(
                text="⚠ Henüz fiyat verisi yok — Fiyat Botu ile çekin.")
            return
        self.hesapla_btn.config(state=tk.DISABLED)
        self._oclear()
        self.oneri_status.config(text="Hesaplanıyor...")
        threading.Thread(target=self._oneri_worker, daemon=True).start()

    def _oneri_worker(self):
        try:
            doluluk = self.doluluk_var.get()
            try:
                taban = int(self.taban_var.get())
            except ValueError:
                taban = TABAN_FIYAT

            # Anemon referans (bugün için DB'den son bilinen)
            _anemon_ref = None
            if self.db_cfg.get("enabled"):
                try:
                    today = datetime.date.today()
                    _amap = _db.get_anemon_price_range(
                        self.db_cfg, self.db_cfg.get("tenant_id", 1), today, today)
                    _anemon_ref = _amap.get(today.isoformat())
                except Exception:
                    pass

            # Görsel rapor için eski motor (rakip isimleri, renkli faktörler)
            sonuc = fiyat_oneri_hesapla(self.last_prices, doluluk, taban,
                                        anemon_ref=_anemon_ref)

            if sonuc is None:
                self.oneri_lbl.config(text="—")
                self.oneri_alt_lbl.config(text="Rakip fiyat verisi yetersiz")
                self.oneri_status.config(text="Hesaplanamadı.")
                return

            # DB: yeni recommender formatında kaydet (market_avg, confidence, strategy...)
            if self.db_cfg.get("enabled") and self._last_scrape_log_id:
                our = next((h for h in HOTEL_DEFS if h.get("our_hotel")), None)
                if our:
                    hotel_id = _db.get_hotel_id_by_name(
                        self.db_cfg, our["name"],
                        self.db_cfg.get("tenant_id", 1))
                    if hotel_id:
                        db_sonuc = _recommender.run_from_prices(
                            self.last_prices, doluluk, taban,
                            our_hotel_name="Ibis Styles Ankara")
                        if db_sonuc:
                            _db.save_recommendation(
                                self.db_cfg, self._last_scrape_log_id, hotel_id,
                                datetime.date.today(), db_sonuc,
                                tenant_id=self.db_cfg.get("tenant_id", 1))

            oneri      = sonuc["oneri"]
            bizim      = sonuc["bizim"]
            rakip_ort  = sonuc["rakip_ort"]
            rakip_min  = sonuc["rakip_min"]
            rakip_max  = sonuc["rakip_max"]
            konum_pct  = sonuc["konum_pct"]
            faktorler  = sonuc["faktorler"]
            uyarilar   = sonuc["uyarilar"]

            # Büyük fiyat gösterimi
            fmt_oneri = f"{oneri:,} TL".replace(",", ".")
            self.oneri_lbl.config(text=fmt_oneri)

            if bizim:
                diff = oneri - bizim
                if diff > 0:
                    alt = f"Mevcut: {bizim:,} TL  →  +{diff:,} TL artış önerisi".replace(",", ".")
                    self.oneri_lbl.config(fg=C["green"])
                elif diff < 0:
                    alt = f"Mevcut: {bizim:,} TL  →  {diff:,} TL düşüş önerisi".replace(",", ".")
                    self.oneri_lbl.config(fg=C["orange"])
                else:
                    alt = f"Mevcut fiyatınız ({bizim:,} TL) öneriye eşit".replace(",", ".")
                    self.oneri_lbl.config(fg=C["gold"])
            else:
                alt = "Mevcut fiyat verisi alınamadı"
                self.oneri_lbl.config(fg=C["gold"])
            self.oneri_alt_lbl.config(text=alt)

            # --- Detay log ---
            now = datetime.datetime.now().strftime("%d %B %Y  %H:%M")
            self._olog(f"{'─'*46}\n", "bilgi")
            self._olog(f"  FİYAT ÖNERİ RAPORU — {now}\n", "baslik")
            self._olog(f"{'─'*46}\n\n", "bilgi")

            # Pazar analizi
            self._olog("PAZAR ANALİZİ\n", "baslik")
            self._olog(f"  Rakip ortalaması  : {rakip_ort:,} TL\n".replace(",", "."), "normal")
            self._olog(f"  Rakip minimu      : {rakip_min:,} TL  ({sonuc['rakip_min_otel']})\n".replace(",", "."), "normal")
            self._olog(f"  Rakip maksimumu   : {rakip_max:,} TL  ({sonuc['rakip_max_otel']})\n".replace(",", "."), "normal")
            if bizim:
                konum_txt = f"%{konum_pct} (rakip ortalamasının)"
                konum_tag = "iyi" if 85 <= konum_pct <= 100 else ("uyari" if konum_pct < 85 else "kotu")
                self._olog(f"  Konumunuz         : {konum_txt}\n", konum_tag)
            self._olog("\n", "bilgi")

            # Faktörler
            self._olog("UYGULANAN FAKTÖRLER\n", "baslik")
            for etiket, delta, renk in faktorler:
                if renk == "blue":
                    # Referans satırı — delta gösterme, sadece etiketi yaz
                    self._olog(f"  ⭐ {etiket}\n", "deger")
                else:
                    isaret = "+" if delta >= 0 else ""
                    tag = "iyi" if renk == "green" else ("kotu" if renk == "red" else "normal")
                    self._olog(f"  • {etiket:<26} {isaret}{delta:.1f}%\n", tag)
            self._olog("\n", "bilgi")

            # Uyarılar
            self._olog("DEĞERLENDİRME\n", "baslik")
            for u in uyarilar:
                self._olog(f"  → {u}\n", "uyari")
            self._olog("\n", "bilgi")

            self._olog(f"{'═'*46}\n", "bilgi")
            self._olog(f"  ÖNERİLEN FİYAT: {fmt_oneri}\n", "deger")
            self._olog(f"{'═'*46}\n", "bilgi")

            self.oneri_status.config(
                text=f"✓ Güncellendi — {datetime.datetime.now().strftime('%H:%M')}")

        except Exception as e:
            self.oneri_status.config(text=f"Hata: {e}")
        finally:
            self.hesapla_btn.config(state=tk.NORMAL)

    # ----------------------------------------------------------
    #  E-POSTA SEKMESİ
    # ----------------------------------------------------------
    #  SEKME 3: PUAN TAKİBİ
    # ----------------------------------------------------------

    def _build_puan_tab(self):
        t = self.tab_puan

        ctrl = tk.Frame(t, bg=C["surface"], pady=7, padx=10)
        ctrl.pack(fill=tk.X, padx=8, pady=(8, 3))

        self.puan_btn = tk.Button(
            ctrl, text="⭐  Google Maps Puanlarını Çek",
            font=("Helvetica", 10, "bold"),
            bg=C["gold"], fg="#0a0a0a",
            relief=tk.FLAT, padx=14, pady=6, cursor="hand2",
            command=self._start_puan_scrape)
        self.puan_btn.pack(side=tk.LEFT)

        self.puan_status = tk.Label(
            t, text="Puanları çekmek için butona basın.",
            font=("Courier New", 8), bg=C["bg"], fg=C["muted"], anchor=tk.W)
        self.puan_status.pack(fill=tk.X, padx=12, pady=(4, 0))

        # Tablo başlığı
        hdr_frm = tk.Frame(t, bg=C["card"])
        hdr_frm.pack(fill=tk.X, padx=8, pady=(6, 0))
        for col, w in [("Otel", 30), ("Puan", 8), ("Yorum Sayısı", 14), ("Durum", 20)]:
            tk.Label(hdr_frm, text=col, font=("Helvetica", 9, "bold"),
                     bg=C["card"], fg=C["gold"],
                     width=w, anchor=tk.W, padx=6).pack(side=tk.LEFT)

        self.puan_rows_frm = tk.Frame(t, bg=C["bg"])
        self.puan_rows_frm.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))

        self._puan_tablo_olustur()

        self.puan_log = ScrolledText(
            t, state=tk.DISABLED, wrap=tk.WORD,
            font=("Courier New", 8), bg="#0d0d1a",
            fg="#c8d0e0", relief=tk.FLAT, height=5)
        self.puan_log.pack(fill=tk.X, padx=8, pady=(0, 8))
        self._plog("Google Maps'te her otel adıyla arama yapılır.\n"
                   "Puan 1-5 yıldız formatında gösterilir.\n", "info")

    def _puan_tablo_olustur(self):
        for w in self.puan_rows_frm.winfo_children():
            w.destroy()
        self.puan_row_labels = {}
        for h in HOTEL_DEFS:
            row = tk.Frame(self.puan_rows_frm,
                           bg=C["surface"] if h["our_hotel"] else C["bg"])
            row.pack(fill=tk.X, pady=1)
            prefix = "★ " if h["our_hotel"] else "• "
            fg = C["green"] if h["our_hotel"] else C["text"]
            tk.Label(row, text=prefix + h["name"],
                     font=("Helvetica", 9), bg=row["bg"],
                     fg=fg, width=30, anchor=tk.W, padx=6).pack(side=tk.LEFT)
            lbl_puan   = tk.Label(row, text="—", font=("Helvetica", 9, "bold"),
                                  bg=row["bg"], fg=C["gold"], width=8, anchor=tk.W)
            lbl_puan.pack(side=tk.LEFT)
            lbl_yorum  = tk.Label(row, text="—", font=("Courier New", 8),
                                  bg=row["bg"], fg=C["muted"], width=14, anchor=tk.W)
            lbl_yorum.pack(side=tk.LEFT)
            lbl_durum  = tk.Label(row, text="", font=("Courier New", 8),
                                  bg=row["bg"], fg=C["muted"], width=20, anchor=tk.W)
            lbl_durum.pack(side=tk.LEFT)
            self.puan_row_labels[h["name"]] = (lbl_puan, lbl_yorum, lbl_durum)

    def _plog(self, text, tag=None):
        l = self.puan_log
        l.config(state=tk.NORMAL)
        l.tag_config("info", foreground=C["muted"])
        l.tag_config("ok",   foreground=C["green"])
        l.tag_config("err",  foreground=C["red"])
        l.insert(tk.END, text, tag or "info")
        l.see(tk.END)
        l.config(state=tk.DISABLED)

    def _start_puan_scrape(self):
        self.puan_btn.config(state=tk.DISABLED)
        threading.Thread(target=self._run_puan_scrape, daemon=True).start()

    def _run_puan_scrape(self):
        try:
            self.puan_status.config(text="Tarayıcı başlatılıyor...")

            # undetected-chromedriver ile başlatmayı dene, olmazsa standart selenium
            driver = None
            if UC_OK:
                try:
                    uc_opts = _uc.ChromeOptions()
                    uc_opts.add_argument("--window-size=1400,900")
                    uc_opts.add_argument("--no-sandbox")
                    driver = _uc.Chrome(options=uc_opts)
                    self._plog("✓ undetected-chromedriver aktif.\n", "ok")
                except Exception as uc_err:
                    self._plog(f"⚠ UC başlatılamadı ({uc_err}), standart Chrome deneniyor...\n", "info")
                    driver = None
            if driver is None:
                svc  = ChromeService(ChromeDriverManager().install(),
                                     service_args=["--log-level=OFF"])
                opts = webdriver.ChromeOptions()
                opts.add_argument("--disable-gpu")
                opts.add_argument("--window-size=1400,900")
                opts.add_argument("--disable-blink-features=AutomationControlled")
                opts.add_experimental_option("excludeSwitches", ["enable-automation"])
                driver = webdriver.Chrome(service=svc, options=opts)
                self._plog("⚠ Standart Chrome (bot tespiti riski var).\n", "info")

            driver.minimize_window()

            for h in HOTEL_DEFS:
                name = h["name"]
                self.puan_status.config(text=f"{name} aranıyor...")
                self._plog(f"• {name}... ", "info")
                score, count = scrape_hotels_rating(driver, name)
                self.last_ratings[name] = {"score": score, "count": count}
                try:
                    s_val = float(score)
                    # Google Maps 5 üzerinden puanlar (4.5+ iyi, 4.0+ orta, altı düşük)
                    clr = C["green"] if s_val >= 4.5 else (C["orange"] if s_val >= 4.0 else C["red"])
                except Exception:
                    clr = C["muted"]
                if name in self.puan_row_labels:
                    lbl_p, lbl_y, lbl_d = self.puan_row_labels[name]
                    score_display = f"{score}/5" if score != "—" else "—"
                    lbl_p.config(text=score_display, fg=clr)
                    lbl_y.config(text=f"{count} yorum" if count != "—" else "—")
                    durum = "✓ İyi" if clr == C["green"] else ("→ Orta" if clr == C["orange"] else "⚠ Düşük")
                    lbl_d.config(text=durum, fg=clr)
                self._plog(f"puan={score}  yorum={count}\n", "ok")
                # Oteller arası bekleme — bot tespitini zorlaştırır
                time.sleep(4)

            driver.quit()
            self.puan_status.config(
                text=f"✓ Tamamlandı — {datetime.datetime.now().strftime('%H:%M')}")
        except Exception as e:
            self._plog(f"\n✗ HATA: {e}\n", "err")
            self.puan_status.config(text=f"✗ Hata: {e}")
        finally:
            self.puan_btn.config(state=tk.NORMAL)

    # ----------------------------------------------------------
    #  SEKME 4: GRAFİK
    # ----------------------------------------------------------

    def _build_grafik_tab(self):
        t = self.tab_grafik

        ctrl = tk.Frame(t, bg=C["surface"], pady=7, padx=10)
        ctrl.pack(fill=tk.X, padx=8, pady=(8, 3))

        tk.Button(ctrl, text="📥  DB'den Yükle",
                  font=("Helvetica", 10, "bold"),
                  bg=C["blue"], fg="white",
                  relief=tk.FLAT, padx=14, pady=6, cursor="hand2",
                  command=self._grafik_yukle).pack(side=tk.LEFT, padx=(0, 10))

        self.grafik_status = tk.Label(
            t, text="Sheets'ten yükle butonuna basın.",
            font=("Courier New", 8), bg=C["bg"], fg=C["muted"], anchor=tk.W)
        self.grafik_status.pack(fill=tk.X, padx=12, pady=(4, 2))

        self.grafik_frame = tk.Frame(t, bg=C["bg"])
        self.grafik_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))

        if not MPLOT_OK:
            tk.Label(self.grafik_frame,
                     text="matplotlib yüklü değil.\npip install matplotlib",
                     font=("Helvetica", 11), bg=C["bg"], fg=C["red"]).pack(expand=True)

    def _grafik_yukle(self):
        if not MPLOT_OK:
            self.grafik_status.config(text="✗ matplotlib eksik — pip install matplotlib")
            return
        if not self.db_cfg.get("enabled"):
            self.grafik_status.config(text="⚠ Veritabanı aktif değil — E-posta sekmesinden ayarlayın.")
            return
        self.grafik_status.config(text="Veritabanından okunuyor...")

        def _yukle():
            tenant_id = self.db_cfg.get("tenant_id", 1)
            own_id    = _db.get_own_hotel_id(self.db_cfg, tenant_id)
            if not own_id:
                self.grafik_status.config(text="⚠ Otel kaydı bulunamadı.")
                return
            history = _analytics.compset_history(self.db_cfg, own_id, tenant_id=tenant_id)
            if not history:
                self.grafik_status.config(text="⚠ Henüz yeterli fiyat geçmişi yok — daha fazla çekim yapın.")
                return
            self.root.after(0, lambda: self._grafik_ciz(history))

        threading.Thread(target=_yukle, daemon=True).start()

    def _grafik_ciz(self, history: dict):
        for w in self.grafik_frame.winfo_children():
            w.destroy()

        COLORS = ["#4ade80", "#e2b96f", "#60a5fa", "#fb923c",
                  "#f87171", "#a78bfa", "#34d399"]
        hotel_order = [h["name"] for h in HOTEL_DEFS]
        our_hotels  = {h["name"] for h in HOTEL_DEFS if h["our_hotel"]}

        # ── Sol: grafik ──────────────────────────────────────────
        chart_frm = tk.Frame(self.grafik_frame, bg=C["bg"])
        chart_frm.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        fig = Figure(figsize=(7.5, 4.8), dpi=96, facecolor=C["bg"])
        fig.subplots_adjust(left=0.10, right=0.97, top=0.90, bottom=0.22)
        ax  = fig.add_subplot(111, facecolor="#0d0d1a")

        ax.tick_params(axis="both", colors=C["muted"], labelsize=8)
        for spine in ax.spines.values():
            spine.set_edgecolor("#1e2a45")
        ax.set_title("Hinsig Fiyat Geçmişi", fontsize=12,
                     color=C["gold"], pad=10, fontweight="bold")
        ax.set_ylabel("Fiyat (TL)", fontsize=9, color=C["muted"])
        ax.grid(True, color="#1e2a45", alpha=0.7, linestyle="--", linewidth=0.8)
        ax.yaxis.set_major_formatter(
            matplotlib.ticker.FuncFormatter(
                lambda v, _: f"{int(v):,}".replace(",", ".")))

        plotted = []
        for idx, otel in enumerate(hotel_order):
            if otel not in history:
                continue
            pts  = history[otel]
            clr  = COLORS[idx % len(COLORS)]
            lw   = 2.8 if otel in our_hotels else 1.6
            ls   = "-"  if otel in our_hotels else "--"
            y    = [p for _, p in pts]
            x    = list(range(len(y)))
            ax.plot(x, y, color=clr, linewidth=lw, linestyle=ls,
                    marker="o", markersize=3.5, zorder=3 if otel in our_hotels else 2)
            plotted.append((otel, clr, y[-1] if y else None))

        # X etiketleri
        if history:
            first = next(h for h in hotel_order if h in history)
            pts   = history[first]
            lbls  = [d for d, _ in pts]
            x_pos = list(range(len(lbls)))
            step  = max(1, len(lbls) // 8)
            ax.set_xticks(x_pos[::step])
            ax.set_xticklabels(lbls[::step], rotation=40, ha="right",
                               fontsize=7.5, color=C["muted"])

        canvas = FigureCanvasTkAgg(fig, master=chart_frm)
        canvas.draw()
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)

        # ── Sağ: legend paneli ───────────────────────────────────
        leg_frm = tk.Frame(self.grafik_frame, bg=C["surface"],
                           width=200, padx=12, pady=14)
        leg_frm.pack(side=tk.LEFT, fill=tk.Y, padx=(6, 0))
        leg_frm.pack_propagate(False)

        tk.Label(leg_frm, text="Oteller", font=("Helvetica", 9, "bold"),
                 bg=C["surface"], fg=C["gold"]).pack(anchor=tk.W, pady=(0, 10))

        for otel, clr, last_price in plotted:
            row = tk.Frame(leg_frm, bg=C["surface"])
            row.pack(fill=tk.X, pady=3)
            # Renkli çizgi göstergesi
            tk.Canvas(row, width=20, height=3, bg=C["surface"],
                      highlightthickness=0).pack(side=tk.LEFT, padx=(0, 6))
            indicator = row.children[list(row.children)[-1]]
            indicator.create_rectangle(0, 0, 20, 3, fill=clr, outline="")
            # İsim
            prefix = "★ " if otel in our_hotels else ""
            short  = otel.replace(" Ankara", "").replace(" Hotel", "")
            fg     = C["green"] if otel in our_hotels else C["text"]
            tk.Label(row, text=prefix + short, font=("Helvetica", 8),
                     bg=C["surface"], fg=fg, anchor=tk.W,
                     wraplength=130, justify=tk.LEFT).pack(side=tk.LEFT, fill=tk.X)
            # Son fiyat
            if last_price:
                price_str = f"{last_price:,}₺".replace(",", ".")
                tk.Label(leg_frm, text=price_str,
                         font=("Courier New", 8), bg=C["surface"],
                         fg=clr, anchor=tk.W).pack(fill=tk.X, padx=(26, 0))

        n = sum(len(v) for v in history.values())
        self.grafik_status.config(
            text=f"✓ {len(plotted)} otel · {n} veri noktası")

    # ----------------------------------------------------------
    #  SEKME: GEÇMİŞ FİYATLAR
    # ----------------------------------------------------------

    def _build_gecmis_tab(self):
        t = self.frames["gecmis"]

        # ── Kontrol paneli ───────────────────────────────────────
        ctrl = tk.Frame(t, bg=C["surface"], pady=8, padx=14)
        ctrl.pack(fill=tk.X, padx=8, pady=(8, 3))

        tk.Label(ctrl, text="Konaklama Tarihi:",
                 font=("Helvetica", 9), bg=C["surface"], fg=C["text"]).pack(side=tk.LEFT)

        self.gecmis_tarih_var = tk.StringVar(
            value=datetime.date.today().strftime("%d.%m.%Y"))
        tarih_entry = tk.Entry(ctrl, textvariable=self.gecmis_tarih_var,
                               width=12, font=("Courier New", 10),
                               bg="#0d0d1a", fg=C["gold"],
                               insertbackground=C["gold"],
                               relief=tk.FLAT, bd=4)
        tarih_entry.pack(side=tk.LEFT, padx=(6, 14))

        tk.Label(ctrl, text="Geri Bak (gün):",
                 font=("Helvetica", 9), bg=C["surface"], fg=C["text"]).pack(side=tk.LEFT)
        self.gecmis_lookback_var = tk.StringVar(value="3")
        tk.Entry(ctrl, textvariable=self.gecmis_lookback_var,
                 width=5, font=("Courier New", 10),
                 bg="#0d0d1a", fg=C["gold"],
                 insertbackground=C["gold"],
                 relief=tk.FLAT, bd=4).pack(side=tk.LEFT, padx=(6, 14))

        # ── Zaman aralığı seçimi ─────────────────────────────────
        tk.Label(ctrl, text="Aralık:",
                 font=("Helvetica", 9), bg=C["surface"], fg=C["text"]).pack(side=tk.LEFT)
        self.gecmis_aralik_var = tk.StringVar(value="6")
        for lbl, val in (("3 saat", "3"), ("6 saat", "6"), ("Günlük", "24")):
            tk.Radiobutton(ctrl, text=lbl, variable=self.gecmis_aralik_var, value=val,
                           font=("Helvetica", 8), bg=C["surface"], fg=C["text"],
                           selectcolor="#0d0d1a", activebackground=C["surface"],
                           relief=tk.FLAT).pack(side=tk.LEFT, padx=(4, 0))

        tk.Button(ctrl, text="📈  Grafik Çiz",
                  font=("Helvetica", 10, "bold"),
                  bg=C["blue"], fg="white",
                  relief=tk.FLAT, padx=14, pady=5, cursor="hand2",
                  command=self._gecmis_yukle).pack(side=tk.LEFT, padx=(12, 0))

        self.gecmis_status = tk.Label(
            t, text="Tarih girin ve 'Grafik Çiz' butonuna basın.",
            font=("Courier New", 8), bg=C["bg"], fg=C["muted"], anchor=tk.W)
        self.gecmis_status.pack(fill=tk.X, padx=12, pady=(4, 2))

        self.gecmis_frame = tk.Frame(t, bg=C["bg"])
        self.gecmis_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))

        if not MPLOT_OK:
            tk.Label(self.gecmis_frame,
                     text="matplotlib yüklü değil.\npip install matplotlib",
                     font=("Helvetica", 11), bg=C["bg"], fg=C["red"]).pack(expand=True)

        # DB aktifse en çok verisi olan tarihi default olarak seç
        if self.db_cfg.get("enabled"):
            threading.Thread(target=self._gecmis_otomatik_tarih, daemon=True).start()

    def _gecmis_otomatik_tarih(self):
        """DB'den en fazla scrape slotu olan date_of_stay'i bulur, default yapar."""
        try:
            import psycopg2
            conn = _db.get_conn(self.db_cfg)
            cur  = conn.cursor()
            cur.execute("""
                SELECT date_of_stay, COUNT(DISTINCT
                    DATE(scraped_at) || '_' || (EXTRACT(HOUR FROM scraped_at)::int / 3)
                ) AS slot_count
                FROM price_snapshots
                WHERE is_valid = TRUE
                GROUP BY date_of_stay
                ORDER BY slot_count DESC, date_of_stay DESC
                LIMIT 1
            """)
            row = cur.fetchone()
            cur.close(); conn.close()
            if row:
                best = row[0]  # datetime.date
                self.root.after(0, lambda: self.gecmis_tarih_var.set(
                    best.strftime("%d.%m.%Y")))
                self.root.after(0, lambda: self.gecmis_status.config(
                    text=f"En fazla veri: {best.strftime('%d.%m.%Y')} ({row[1]} slot) — hazır."))
        except Exception:
            pass

    def _gecmis_yukle(self):
        if not MPLOT_OK:
            self.gecmis_status.config(text="✗ matplotlib eksik — pip install matplotlib")
            return
        if not self.db_cfg.get("enabled"):
            self.gecmis_status.config(text="⚠ Veritabanı aktif değil — E-posta sekmesinden ayarlayın.")
            return

        tarih_str = self.gecmis_tarih_var.get().strip()
        try:
            parts = tarih_str.split(".")
            if len(parts) == 3:
                if len(parts[2]) == 4:        # GG.AA.YYYY
                    check_date = datetime.date(int(parts[2]), int(parts[1]), int(parts[0]))
                else:                          # YYYY-MM-DD
                    check_date = datetime.date.fromisoformat(tarih_str)
            else:
                check_date = datetime.date.fromisoformat(tarih_str)
        except Exception:
            self.gecmis_status.config(text="✗ Geçersiz tarih — GG.AA.YYYY formatında girin.")
            return

        if check_date > datetime.date.today():
            self.gecmis_status.config(
                text=f"✗ {check_date.strftime('%d.%m.%Y')} gelecek tarih — geçmiş fiyat verisi yok.")
            return

        try:
            lookback = int(self.gecmis_lookback_var.get())
        except Exception:
            lookback = 3

        self.gecmis_status.config(text=f"Veritabanından okunuyor ({check_date})…")

        def _yukle():
            tenant_id = self.db_cfg.get("tenant_id", 1)
            own_id    = _db.get_own_hotel_id(self.db_cfg, tenant_id)
            if not own_id:
                self.root.after(0, lambda: self.gecmis_status.config(
                    text="⚠ Otel kaydı bulunamadı."))
                return
            history = _analytics.price_history_by_date(
                self.db_cfg, own_id, check_date,
                lookback_days=lookback, tenant_id=tenant_id)
            if not history:
                self.root.after(0, lambda: self.gecmis_status.config(
                    text=f"⚠ {check_date} için henüz fiyat geçmişi yok."))
                return
            aralik = int(self.gecmis_aralik_var.get())
            self.root.after(0, lambda h=history, d=check_date, a=aralik:
                            self._gecmis_ciz(h, d, a))

        threading.Thread(target=_yukle, daemon=True).start()

    @staticmethod
    def _regroup_history(history: dict, hours: int) -> dict:
        """
        3 saatlik slot verisini hours (3/6/24) aralığına indirger.
        Her grupta en son fiyatı alır.
        Etiket formatı:
          hours=3 : "16.03 06:00"
          hours=6 : "16.03 06:00"   (06, 12, 18, 00)
          hours=24: "16.03"
        """
        if hours == 3:
            return history  # zaten 3 saatlik

        out = {}
        for hotel, pts in history.items():
            grouped = {}  # {yeni_etiket: price}
            for lbl, price in pts:
                # lbl = "DD.MM HH:00"
                parts = lbl.split(" ")
                date_part = parts[0]
                hour = int(parts[1][:2]) if len(parts) > 1 else 0
                if hours == 24:
                    key = date_part
                else:
                    slot = (hour // hours) * hours
                    key = f"{date_part} {slot:02d}:00"
                grouped[key] = price  # sonraki fiyat öncekinin üzerine yazar (zaman sıralı)
            out[hotel] = sorted(grouped.items())
        return out

    def _gecmis_ciz(self, history: dict, check_date, aralik: int = 6):
        for w in self.gecmis_frame.winfo_children():
            w.destroy()

        history = self._regroup_history(history, aralik)

        COLORS = ["#4ade80", "#e2b96f", "#60a5fa", "#fb923c",
                  "#f87171", "#a78bfa", "#34d399"]
        hotel_order = [h["name"] for h in HOTEL_DEFS]
        our_hotels  = {h["name"] for h in HOTEL_DEFS if h["our_hotel"]}

        # ── Ortak zaman ekseni oluştur ───────────────────────────
        all_labels = sorted({lbl for pts in history.values() for lbl, _ in pts})
        lbl_index  = {lbl: i for i, lbl in enumerate(all_labels)}
        x_axis     = list(range(len(all_labels)))

        # ── Sol: grafik ──────────────────────────────────────────
        chart_frm = tk.Frame(self.gecmis_frame, bg=C["bg"])
        chart_frm.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        fig = Figure(figsize=(7.5, 4.8), dpi=96, facecolor=C["bg"])
        fig.subplots_adjust(left=0.11, right=0.97, top=0.90, bottom=0.22)
        ax  = fig.add_subplot(111, facecolor="#0d0d1a")

        ax.tick_params(axis="both", colors=C["muted"], labelsize=8)
        for spine in ax.spines.values():
            spine.set_edgecolor("#1e2a45")
        aralik_lbl = {3: "3 saatlik", 6: "6 saatlik", 24: "günlük"}.get(aralik, f"{aralik}s")
        ax.set_title(
            f"Fiyat Geçmişi — {check_date.strftime('%d.%m.%Y')} Konaklaması  ({aralik_lbl})",
            fontsize=11, color=C["gold"], pad=10, fontweight="bold")
        ax.set_ylabel("Fiyat (TL)", fontsize=9, color=C["muted"])
        ax.grid(True, color="#1e2a45", alpha=0.7, linestyle="--", linewidth=0.8)
        ax.yaxis.set_major_formatter(
            matplotlib.ticker.FuncFormatter(
                lambda v, _: f"{int(v):,}".replace(",", ".")))

        plotted = []

        for idx, otel in enumerate(hotel_order):
            if otel not in history or not history[otel]:
                continue
            pts  = dict(history[otel])          # {label: price}
            clr  = COLORS[idx % len(COLORS)]
            lw   = 2.8 if otel in our_hotels else 1.6
            ls   = "-"  if otel in our_hotels else "--"

            # Her zaman noktası için fiyatı al; yoksa None (boşluk bırakır)
            y_full = [pts.get(lbl) for lbl in all_labels]

            # None'ları atlayarak parçalı çizim (bağlantısız noktalar birleşmesin)
            xs_seg, ys_seg = [], []
            for xi, yi in zip(x_axis, y_full):
                if yi is not None:
                    xs_seg.append(xi)
                    ys_seg.append(yi)

            if not ys_seg:
                continue

            ax.plot(xs_seg, ys_seg, color=clr, linewidth=lw, linestyle=ls,
                    marker="o", markersize=4, zorder=3 if otel in our_hotels else 2)
            last_price = ys_seg[-1]
            plotted.append((otel, clr, last_price, len(ys_seg)))

        # X etiketleri — ortak eksen
        if all_labels:
            n_pts = len(all_labels)
            step  = max(1, n_pts // 8)
            ax.set_xticks(x_axis[::step])
            ax.set_xticklabels(all_labels[::step], rotation=40, ha="right",
                               fontsize=7.5, color=C["muted"])

        canvas = FigureCanvasTkAgg(fig, master=chart_frm)
        canvas.draw()
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)

        # ── Sağ: legend paneli ───────────────────────────────────
        leg_frm = tk.Frame(self.gecmis_frame, bg=C["surface"],
                           width=200, padx=12, pady=14)
        leg_frm.pack(side=tk.LEFT, fill=tk.Y, padx=(6, 0))
        leg_frm.pack_propagate(False)

        tk.Label(leg_frm,
                 text=f"📅 {check_date.strftime('%d.%m.%Y')}",
                 font=("Helvetica", 9, "bold"),
                 bg=C["surface"], fg=C["gold"]).pack(anchor=tk.W, pady=(0, 8))

        for otel, clr, last_price, n_pts in plotted:
            row = tk.Frame(leg_frm, bg=C["surface"])
            row.pack(fill=tk.X, pady=3)
            c = tk.Canvas(row, width=20, height=3, bg=C["surface"],
                          highlightthickness=0)
            c.pack(side=tk.LEFT, padx=(0, 6))
            c.create_rectangle(0, 0, 20, 3, fill=clr, outline="")
            prefix = "★ " if otel in our_hotels else ""
            short  = otel.replace(" Ankara", "").replace(" Hotel", "")
            fg_col = C["green"] if otel in our_hotels else C["text"]
            tk.Label(row, text=prefix + short, font=("Helvetica", 8),
                     bg=C["surface"], fg=fg_col, anchor=tk.W,
                     wraplength=130, justify=tk.LEFT).pack(side=tk.LEFT, fill=tk.X)
            if last_price:
                tk.Label(leg_frm,
                         text=f"{last_price:,}₺  ({n_pts} ölçüm)".replace(",", "."),
                         font=("Courier New", 8), bg=C["surface"],
                         fg=clr, anchor=tk.W).pack(fill=tk.X, padx=(26, 0))

        total_pts = sum(n for _, _, _, n in plotted)
        self.gecmis_status.config(
            text=f"✓ {len(plotted)} otel · {total_pts} ölçüm · {check_date}")

    #  SEKME: GELİR YÖNETİMİ PANELİ
    # ----------------------------------------------------------

    def _build_gelir_tab(self):
        t = self.frames["gelir"]

        # ── Başlık + butonlar ────────────────────────────────────
        hdr = tk.Frame(t, bg=C["surface"], pady=10, padx=14)
        hdr.pack(fill=tk.X)
        tk.Label(hdr, text="💡  Gelir Yönetimi Paneli",
                 font=("Helvetica", 13, "bold"),
                 bg=C["surface"], fg=C["gold"]).pack(side=tk.LEFT)

        tk.Button(hdr, text="📊  Grafik",
                  font=("Helvetica", 9), bg="#1a1a2e", fg=C["purple"],
                  relief=tk.FLAT, padx=10, pady=4, cursor="hand2",
                  command=self._gelir_grafik_goster).pack(side=tk.RIGHT, padx=(4, 0))
        tk.Button(hdr, text="📧  Mail Gönder",
                  font=("Helvetica", 9), bg="#1a2a1a", fg=C["green"],
                  relief=tk.FLAT, padx=10, pady=4, cursor="hand2",
                  command=self._gelir_mail_gonder).pack(side=tk.RIGHT, padx=(4, 0))
        tk.Button(hdr, text="🔄  Yenile",
                  font=("Helvetica", 9), bg=C["blue"], fg="white",
                  relief=tk.FLAT, padx=10, pady=4, cursor="hand2",
                  command=self._gelir_yukle).pack(side=tk.RIGHT, padx=(4, 0))

        # ── Hızlı tarih seçimi ───────────────────────────────────
        hizli = tk.Frame(t, bg=C["surface"], pady=5, padx=14)
        hizli.pack(fill=tk.X, padx=8)
        tk.Label(hizli, text="Hızlı seçim:", font=("Helvetica", 8),
                 bg=C["surface"], fg=C["muted"]).pack(side=tk.LEFT, padx=(0, 8))
        self._gelir_gun_var = tk.IntVar(value=14)
        for gun, lbl in [(7, "+7 Gün"), (14, "+14 Gün"), (30, "+30 Gün")]:
            tk.Button(hizli, text=lbl,
                      font=("Helvetica", 8), bg=C["blue"], fg="white",
                      relief=tk.FLAT, padx=10, pady=3, cursor="hand2",
                      command=lambda g=gun: self._gelir_hizli_sec(g)
                      ).pack(side=tk.LEFT, padx=3)

        # Özel gün sayısı
        tk.Label(hizli, text="  Gün sayısı:", font=("Helvetica", 8),
                 bg=C["surface"], fg=C["muted"]).pack(side=tk.LEFT, padx=(12, 4))
        tk.Spinbox(hizli, from_=1, to=365, width=4, textvariable=self._gelir_gun_var,
                   font=("Courier New", 9), bg=C["card"], fg=C["gold"],
                   relief=tk.FLAT, justify=tk.CENTER,
                   command=self._gelir_yukle).pack(side=tk.LEFT, padx=(0, 4))
        tk.Button(hizli, text="Uygula",
                  font=("Helvetica", 8), bg=C["card"], fg=C["blue"],
                  relief=tk.FLAT, padx=8, pady=3, cursor="hand2",
                  command=self._gelir_yukle).pack(side=tk.LEFT, padx=(0, 4))

        # EUR kuru satırı
        eur_frm = tk.Frame(t, bg=C["surface"], pady=4, padx=14)
        eur_frm.pack(fill=tk.X, padx=8)
        tk.Label(eur_frm, text="€ EUR/TRY:", font=("Helvetica", 8),
                 bg=C["surface"], fg=C["muted"]).pack(side=tk.LEFT, padx=(0, 4))
        self._gelir_eur_var = tk.StringVar(value="38.00")
        tk.Entry(eur_frm, textvariable=self._gelir_eur_var, width=7,
                 font=("Courier New", 9), bg=C["card"], fg=C["gold"],
                 relief=tk.FLAT, justify=tk.CENTER).pack(side=tk.LEFT, padx=(0, 6))
        tk.Button(eur_frm, text="🔄",
                  font=("Helvetica", 8), bg=C["card"], fg=C["blue"],
                  relief=tk.FLAT, padx=6, pady=1, cursor="hand2",
                  command=self._gelir_eur_guncelle).pack(side=tk.LEFT)
        self._gelir_eur_lbl = tk.Label(eur_frm, text="", font=("Helvetica", 7),
                                       bg=C["surface"], fg=C["muted"])
        self._gelir_eur_lbl.pack(side=tk.LEFT, padx=(6, 0))

        # ── Durum etiketi ─────────────────────────────────────────
        self.gelir_status = tk.Label(
            t, text="Yenile butonuna basın.",
            font=("Courier New", 8), bg=C["bg"], fg=C["muted"], anchor=tk.W)
        self.gelir_status.pack(fill=tk.X, padx=12, pady=(4, 2))

        # ── Treeview ──────────────────────────────────────────────
        tv_outer = tk.Frame(t, bg=C["bg"])
        tv_outer.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 6))

        gcols = ("tarih", "gun", "doluluk", "otb", "bizim", "anemon",
                 "r_ort", "oneri", "fark", "eur", "aksiyon")

        _st = ttk.Style()
        _st.configure("GL.Treeview",
            background=C["surface"], foreground=C["text"],
            fieldbackground=C["surface"], rowheight=26,
            font=("Courier New", 9))
        _st.configure("GL.Treeview.Heading",
            background=C["card"], foreground=C["muted"],
            font=("Helvetica", 8, "bold"), relief="flat")
        _st.map("GL.Treeview",
            background=[("selected", C["blue"])],
            foreground=[("selected", "white")])

        self._gelir_tree = ttk.Treeview(
            tv_outer, columns=gcols, show="headings",
            style="GL.Treeview", selectmode="browse")

        hdrs = [("tarih",   "Tarih",        85, tk.CENTER),
                ("gun",     "Gün",           48, tk.CENTER),
                ("doluluk", "Doluluk%",      70, tk.CENTER),
                ("otb",     "OTB",           50, tk.CENTER),
                ("bizim",   "★ Bizim",       88, tk.CENTER),
                ("anemon",  "🏁 Anemon",     88, tk.CENTER),
                ("r_ort",   "R.Ort.",         80, tk.CENTER),
                ("oneri",   "💡 Önerilen",   92, tk.CENTER),
                ("fark",    "Fark",           72, tk.CENTER),
                ("eur",     "Öneri €",        72, tk.CENTER),
                ("aksiyon", "Aksiyon",        90, tk.CENTER)]
        for col, text, w, anchor in hdrs:
            self._gelir_tree.heading(col, text=text, anchor=anchor)
            self._gelir_tree.column(col, width=w, minwidth=w-10,
                                    anchor=anchor, stretch=False)

        # Renk etiketleri
        self._gelir_tree.tag_configure("raise",  background="#0f2a0f", foreground="#4ade80")
        self._gelir_tree.tag_configure("lower",  background="#2a0f0f", foreground="#f87171")
        self._gelir_tree.tag_configure("hold",   background=C["surface"], foreground=C["text"])
        self._gelir_tree.tag_configure("hold_alt", background="#0f1a2e", foreground=C["text"])
        self._gelir_tree.tag_configure("nodata", background=C["surface"], foreground=C["muted"])

        gxsb = ttk.Scrollbar(tv_outer, orient=tk.HORIZONTAL, command=self._gelir_tree.xview)
        gysb = ttk.Scrollbar(tv_outer, orient=tk.VERTICAL,   command=self._gelir_tree.yview)
        self._gelir_tree.configure(xscrollcommand=gxsb.set, yscrollcommand=gysb.set)
        gxsb.pack(side=tk.BOTTOM, fill=tk.X)
        gysb.pack(side=tk.RIGHT,  fill=tk.Y)
        self._gelir_tree.pack(fill=tk.BOTH, expand=True)

        # İlk yükleme için veri tut
        self._gelir_data = []  # [{tarih, gun, doluluk, otb, bizim, r_ort, oneri, fark, eur, aksiyon}, ...]

        # Tab açılışında kuru otomatik çek
        self.root.after(800, self._gelir_eur_guncelle)

    def _gelir_eur_guncelle(self):
        def _fetch():
            try:
                kur = self._fetch_eur_kur()
                self.root.after(0, lambda k=kur: (
                    self._gelir_eur_var.set(f"{k:.2f}"),
                    self._gelir_eur_lbl.config(
                        text=f"1€ = {k:.2f} TL", fg=C["green"])))
            except Exception as e:
                self.root.after(0, lambda err=str(e): self._gelir_eur_lbl.config(
                    text=f"Hata: {err[:30]}", fg=C["red"]))
        threading.Thread(target=_fetch, daemon=True).start()

    def _gelir_hizli_sec(self, gun: int):
        self._gelir_gun_var.set(gun)
        self._gelir_yukle()

    def _gelir_yukle(self):
        if not self.db_cfg.get("enabled"):
            self.gelir_status.config(
                text="⚠ Veritabanı aktif değil — Ayarlar sekmesinden bağlayın.")
            return
        self.gelir_status.config(text="Veriler yükleniyor...")

        def _worker():
            try:
                cfg       = self.db_cfg
                tenant_id = cfg.get("tenant_id", 1)
                try:
                    taban = int(self.taban_var.get()) if hasattr(self, "taban_var") else TABAN_FIYAT
                except Exception:
                    taban = TABAN_FIYAT
                try:
                    eur_kur = float(self._gelir_eur_var.get().replace(",", "."))
                except Exception:
                    eur_kur = 0.0

                today     = datetime.date.today()
                gun_sayisi = self._gelir_gun_var.get()
                bas       = today
                bit       = today + datetime.timedelta(days=gun_sayisi - 1)

                # Gelecek fiyatlar (DB'den)
                future_prices = _db.get_future_prices(cfg, tenant_id, bas, bit)

                # Doluluk/OTB (daily_snapshot'tan)
                occ_map = _db.get_occ_for_range(cfg, tenant_id, bas, bit)

                # Anemon son bilinen fiyat haritası (DOLU/yok günler için fallback)
                anemon_map = _db.get_anemon_price_range(cfg, tenant_id, bas, bit)

                rows = []
                tarih = bas
                while tarih <= bit:
                    ds        = tarih.isoformat()
                    prices_int = future_prices.get(ds, {})

                    # int → str dönüşümü (fiyat_oneri_hesapla için)
                    prices_str = {}
                    for name, val in prices_int.items():
                        if isinstance(val, int):
                            prices_str[name] = f"{val:,} TL".replace(",", ".")
                        else:
                            prices_str[name] = "HATA"

                    occ_data  = occ_map.get(ds, {})
                    occ_pct   = int(occ_data.get("occ_pct", 0))
                    otb_rooms = occ_data.get("otb_rooms", 0)

                    our_name = next(
                        (h["name"] for h in HOTEL_DEFS if h.get("our_hotel")), None)
                    our_price_int = prices_int.get(our_name) if our_name else None
                    comp_vals = [v for n, v in prices_int.items()
                                 if n != our_name and isinstance(v, int)]
                    r_ort_int = int(sum(comp_vals) / len(comp_vals)) if comp_vals else None

                    # Anemon referans fiyatı (anlık veya DB'den son bilinen)
                    anemon_ref_price = anemon_map.get(ds)
                    anemon_live      = prices_int.get(ANEMON_ADI)
                    anemon_int       = (anemon_live if isinstance(anemon_live, int)
                                        else anemon_ref_price)

                    # Öneri hesapla
                    if prices_str and any(isinstance(v, int) for v in prices_int.values()):
                        sonuc = fiyat_oneri_hesapla(
                            prices_str, occ_pct, taban, hedef_tarih=tarih,
                            anemon_ref=anemon_ref_price)
                    elif anemon_ref_price:
                        # Güncel fiyat yok ama Anemon tarihsel fiyat var — yine de öneri üret
                        sonuc = fiyat_oneri_hesapla(
                            {}, occ_pct, taban, hedef_tarih=tarih,
                            anemon_ref=anemon_ref_price)
                    else:
                        sonuc = None

                    oneri_int = sonuc["oneri"] if sonuc else None

                    # Fark
                    if isinstance(our_price_int, int) and oneri_int:
                        fark_int = oneri_int - our_price_int
                        fark_txt = (f"+{fark_int:,}".replace(",", ".")
                                    if fark_int >= 0
                                    else f"{fark_int:,}".replace(",", "."))
                    else:
                        fark_int = None
                        fark_txt = "—"

                    # Aksiyon
                    if fark_int is not None:
                        if fark_int >= 200:
                            aksiyon = "↑ YUKARI"
                            tag     = "raise"
                        elif fark_int <= -200:
                            aksiyon = "↓ AŞAĞI"
                            tag     = "lower"
                        else:
                            aksiyon = "→ KORU"
                            tag     = "hold" if len(rows) % 2 == 0 else "hold_alt"
                    else:
                        aksiyon = "— VERİ YOK"
                        tag     = "nodata"

                    # EUR
                    eur_txt = (f"€{round(oneri_int / eur_kur)}"
                               if oneri_int and eur_kur > 0 else "—")

                    # Anemon gösterim metni
                    if isinstance(anemon_live, int):
                        anemon_txt = f"{anemon_live:,}".replace(",", ".")
                    elif anemon_live == "DOLU":
                        anemon_txt = f"DOLU ({anemon_ref_price:,})".replace(",", ".") if anemon_ref_price else "DOLU"
                    elif anemon_int:
                        anemon_txt = f"({anemon_int:,})*".replace(",", ".")  # son bilinen, * ile işaretli
                    else:
                        anemon_txt = "—"

                    rows.append({
                        "tarih":   tarih.strftime("%d.%m.%Y"),
                        "gun":     GUN_ADLARI[tarih.weekday()],
                        "doluluk": f"%{occ_pct}" if occ_pct else "—",
                        "otb":     str(otb_rooms) if otb_rooms else "—",
                        "bizim":   (f"{our_price_int:,}".replace(",", ".")
                                    if isinstance(our_price_int, int) else "—"),
                        "anemon":  anemon_txt,
                        "r_ort":   (f"{r_ort_int:,}".replace(",", ".")
                                    if r_ort_int else "—"),
                        "oneri":   (f"{oneri_int:,}".replace(",", ".")
                                    if oneri_int else "—"),
                        "fark":    fark_txt,
                        "eur":     eur_txt,
                        "aksiyon": aksiyon,
                        "tag":     tag,
                        # Ham değerler (grafik için)
                        "_date":      tarih,
                        "_bizim":     our_price_int,
                        "_r_ort":     r_ort_int,
                        "_oneri":     oneri_int,
                        "_occ_pct":   occ_pct,
                    })
                    tarih += datetime.timedelta(days=1)

                self._gelir_data = rows
                self.root.after(0, lambda: self._gelir_tablo_doldur(rows))

            except Exception as e:
                self.root.after(0, lambda err=str(e): self.gelir_status.config(
                    text=f"✗ Hata: {err}"))

        threading.Thread(target=_worker, daemon=True).start()

    def _gelir_tablo_doldur(self, rows):
        tree = self._gelir_tree
        for r in tree.get_children():
            tree.delete(r)

        ok = sum(1 for r in rows if r["_oneri"])
        no = len(rows) - ok
        self.gelir_status.config(
            text=(f"✓ {ok} tarih için öneri hesaplandı"
                  + (f"  |  ⚠ {no} tarihte fiyat verisi yok" if no else "")
                  + f"  —  {datetime.datetime.now().strftime('%H:%M')} güncellendi"))

        for r in rows:
            tree.insert("", tk.END, tags=(r["tag"],),
                        values=(r["tarih"], r["gun"], r["doluluk"], r["otb"],
                                r["bizim"], r.get("anemon", "—"), r["r_ort"],
                                r["oneri"], r["fark"], r["eur"], r["aksiyon"]))

    def _gelir_grafik_goster(self):
        if not MPLOT_OK:
            messagebox.showerror("Hata", "matplotlib yüklü değil.\npip install matplotlib")
            return
        rows = [r for r in self._gelir_data if r.get("_oneri")]
        if not rows:
            messagebox.showwarning("Uyarı", "Önce Yenile butonuna basın.")
            return

        try:
            eur_kur = float(self._gelir_eur_var.get().replace(",", "."))
        except Exception:
            eur_kur = 0.0

        tarihs  = [r["tarih"] for r in rows]
        bizim   = [r["_bizim"] for r in rows]
        r_ort   = [r["_r_ort"] for r in rows]
        oneri   = [r["_oneri"] for r in rows]
        occ     = [r["_occ_pct"] for r in rows]
        x_pos   = list(range(len(tarihs)))

        win = tk.Toplevel(self.root)
        win.title("Gelir Yönetimi Grafiği")
        win.configure(bg=C["bg"])
        win.geometry("1050x620")

        fig = Figure(figsize=(9.0, 5.2), dpi=96, facecolor=C["bg"])
        fig.subplots_adjust(left=0.08, right=0.93, top=0.88, bottom=0.22)

        ax = fig.add_subplot(111, facecolor="#0d0d1a")
        ax.tick_params(axis="both", colors=C["muted"], labelsize=8)
        for sp in ax.spines.values():
            sp.set_edgecolor("#1e2a45")
        ax.set_title("Gelir Yönetimi — Fiyat & Öneri Karşılaştırması",
                     fontsize=12, color=C["gold"], pad=10, fontweight="bold")
        ax.set_ylabel("Fiyat (TL)", fontsize=9, color=C["muted"])
        ax.grid(True, color="#1e2a45", alpha=0.6, linestyle="--", linewidth=0.8)
        ax.yaxis.set_major_formatter(
            matplotlib.ticker.FuncFormatter(
                lambda v, _: f"{int(v):,}".replace(",", ".")))

        # Fiyat çizgileri
        xs_b = [x_pos[i] for i, v in enumerate(bizim) if v]
        ys_b = [v for v in bizim if v]
        xs_r = [x_pos[i] for i, v in enumerate(r_ort) if v]
        ys_r = [v for v in r_ort if v]
        xs_o = [x_pos[i] for i, v in enumerate(oneri) if v]
        ys_o = [v for v in oneri if v]

        if xs_b:
            ax.plot(xs_b, ys_b, color="#e2b96f", linewidth=2.8,
                    marker="o", markersize=4, label="★ Bizim", zorder=4)
        if xs_r:
            ax.plot(xs_r, ys_r, color="#60a5fa", linewidth=1.6,
                    linestyle="--", marker="s", markersize=3, label="Rakip Ort.", zorder=3)
        if xs_o:
            ax.plot(xs_o, ys_o, color="#4ade80", linewidth=2.2,
                    linestyle="-.", marker="^", markersize=4, label="💡 Önerilen", zorder=5)

        # Doluluk alanı (sağ eksen)
        ax2 = ax.twinx()
        ax2.fill_between(x_pos, [o if o else 0 for o in occ],
                         alpha=0.12, color="#a78bfa", step="mid")
        ax2.plot(x_pos, [o if o else 0 for o in occ],
                 color="#a78bfa", linewidth=1.0, linestyle=":", alpha=0.7)
        ax2.set_ylabel("Doluluk %", fontsize=9, color="#a78bfa")
        ax2.tick_params(colors="#a78bfa", labelsize=8)
        ax2.set_ylim(0, 120)
        ax2.yaxis.set_major_formatter(
            matplotlib.ticker.FuncFormatter(lambda v, _: f"%{int(v)}"))
        for sp in ax2.spines.values():
            sp.set_edgecolor("#1e2a45")

        # EUR eksen (üçüncü)
        if eur_kur > 0:
            ax3 = ax.twinx()
            ax3.spines["right"].set_position(("axes", 1.08))
            ylim = ax.get_ylim()
            ax3.set_ylim(ylim[0] / eur_kur, ylim[1] / eur_kur)
            ax3.set_ylabel("€", fontsize=8, color=C["muted"])
            ax3.tick_params(colors=C["muted"], labelsize=7)
            ax3.yaxis.set_major_formatter(
                matplotlib.ticker.FuncFormatter(lambda v, _: f"€{int(v)}"))
            for sp in ax3.spines.values():
                sp.set_edgecolor("#1e2a45")

        # X ekseni
        step = max(1, len(tarihs) // 10)
        ax.set_xticks(x_pos[::step])
        ax.set_xticklabels(tarihs[::step], rotation=40, ha="right",
                           fontsize=7.5, color=C["muted"])

        ax.legend(loc="upper left", facecolor="#0d1526", edgecolor="#1e2a45",
                  labelcolor=C["text"], fontsize=8)

        chart_frm = tk.Frame(win, bg=C["bg"])
        chart_frm.pack(fill=tk.BOTH, expand=True)
        canvas = FigureCanvasTkAgg(fig, master=chart_frm)
        canvas.draw()
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)

        # Alt özet bar
        summary_frm = tk.Frame(win, bg=C["surface"], pady=6, padx=14)
        summary_frm.pack(fill=tk.X)
        raise_cnt = sum(1 for r in self._gelir_data if r["tag"] == "raise")
        lower_cnt = sum(1 for r in self._gelir_data if r["tag"] == "lower")
        hold_cnt  = sum(1 for r in self._gelir_data if "hold" in r["tag"])
        tk.Label(summary_frm,
                 text=(f"↑ Fiyat Artır: {raise_cnt} gün   "
                       f"→ Koru: {hold_cnt} gün   "
                       f"↓ Fiyat Düşür: {lower_cnt} gün"),
                 font=("Helvetica", 9, "bold"),
                 bg=C["surface"], fg=C["text"]).pack(side=tk.LEFT)

        # Grafik kaydet butonu
        def _kaydet():
            from tkinter import filedialog
            path = filedialog.asksaveasfilename(
                defaultextension=".png",
                filetypes=[("PNG", "*.png"), ("Tümü", "*.*")],
                initialfile="gelir_grafigi.png")
            if path:
                fig.savefig(path, dpi=150, bbox_inches="tight",
                            facecolor=C["bg"])
                messagebox.showinfo("Kaydedildi", f"Grafik kaydedildi:\n{path}")

        tk.Button(summary_frm, text="💾 PNG Kaydet",
                  font=("Helvetica", 8), bg=C["card"], fg=C["text"],
                  relief=tk.FLAT, padx=8, pady=2, cursor="hand2",
                  command=_kaydet).pack(side=tk.RIGHT)

        tk.Button(summary_frm, text="📧 Grafik Mail",
                  font=("Helvetica", 8), bg="#1a2a1a", fg=C["green"],
                  relief=tk.FLAT, padx=8, pady=2, cursor="hand2",
                  command=lambda f=fig: self._gelir_grafik_mail(f)).pack(side=tk.RIGHT, padx=(0, 6))

    def _gelir_grafik_mail(self, fig):
        """Grafiği CID inline image olarak PHP endpoint üzerinden mail gönderir."""
        cfg = self.email_cfg
        if not cfg.get("php_url") or not cfg.get("recipient"):
            messagebox.showwarning("Uyarı", "Ayarlar sekmesinden e-posta ayarlarını yapın.")
            return
        import io, base64
        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=110, bbox_inches="tight", facecolor=C["bg"])
        buf.seek(0)
        img_b64 = base64.b64encode(buf.read()).decode()
        now_str = datetime.datetime.now().strftime("%d.%m.%Y %H:%M")
        # HTML içinde data: URI değil, CID referansı kullan — email client'lar bunu destekler
        html = f"""<!DOCTYPE html>
<html><head><meta charset="UTF-8"></head>
<body style="background:#0a0f1e;color:#e2e8f0;font-family:Arial,sans-serif;padding:20px;">
<div style="max-width:960px;margin:auto;">
  <h2 style="color:#e2b96f;">💡 Gelir Yönetimi Grafiği</h2>
  <p style="color:#94a3b8;font-size:12px;">{now_str} &nbsp;•&nbsp; Ibis Styles Ankara</p>
  <img src="cid:grafik01" style="width:100%;border-radius:8px;margin-top:12px;">
  <p style="color:#475569;font-size:10px;margin-top:16px;">
    Bu rapor Hinsig Revenue Intelligence tarafından oluşturulmuştur.</p>
</div></body></html>"""
        def _send():
            if not REQUESTS_OK:
                self.root.after(0, lambda: messagebox.showerror(
                    "Hata", "requests kütüphanesi yüklü değil."))
                return
            try:
                r = _requests.post(
                    cfg.get("php_url", ""),
                    data={
                        "key":   cfg.get("php_key", ""),
                        "konu":  f"Gelir Grafiği — {now_str}",
                        "html":  html,
                        "alici": cfg.get("recipient", ""),
                        "imaj":  img_b64,
                    },
                    timeout=30,
                )
                result = r.json()
                if result.get("status") == "success":
                    self.root.after(0, lambda: messagebox.showinfo(
                        "E-posta", f"✅ Grafik gönderildi.\n{cfg['recipient']}"))
                else:
                    err = result.get("message", "Bilinmeyen hata")
                    self.root.after(0, lambda e=err: messagebox.showerror("Hata", e))
            except Exception as ex:
                self.root.after(0, lambda e=str(ex): messagebox.showerror("Hata", e))
        threading.Thread(target=_send, daemon=True).start()

    def _gelir_mail_gonder(self):
        """Mevcut gelir tablosunu HTML olarak e-posta ile gönderir."""
        cfg = self.email_cfg
        if not cfg.get("php_url") or not cfg.get("recipient"):
            messagebox.showwarning("Uyarı", "Ayarlar sekmesinden e-posta ayarlarını yapın.")
            return
        rows = self._gelir_data
        if not rows:
            messagebox.showwarning("Uyarı", "Önce Yenile butonuna basın.")
            return

        now_str  = datetime.datetime.now().strftime("%d.%m.%Y %H:%M")
        headers  = ["Tarih", "Gün", "Doluluk%", "OTB",
                    "★ Bizim", "🏁 Anemon", "Rakip Ort.", "Önerilen", "Fark", "Öneri €", "Aksiyon"]

        ACTION_COLORS = {
            "raise":    "#4ade80",
            "lower":    "#f87171",
            "hold":     "#e2e8f0",
            "hold_alt": "#e2e8f0",
            "nodata":   "#94a3b8",
        }

        hdr_cells = "".join(
            f'<th style="background:#1e3a5f;color:#e2b96f;padding:6px 10px;'
            f'font-size:11px;border:1px solid #1e2a45;white-space:nowrap;">{h}</th>'
            for h in headers)

        body_rows = ""
        for i, r in enumerate(rows):
            bg    = "#0d1526" if i % 2 == 0 else "#111c30"
            aclr  = ACTION_COLORS.get(r["tag"], "#e2e8f0")
            vals  = [r["tarih"], r["gun"], r["doluluk"], r["otb"],
                     r["bizim"], r.get("anemon", "—"), r["r_ort"],
                     r["oneri"], r["fark"], r["eur"], r["aksiyon"]]
            cells = "".join(
                f'<td style="padding:5px 9px;border:1px solid #1e2a45;'
                f'font-size:11px;text-align:center;'
                f'{"color:" + aclr + ";font-weight:bold;" if j == 10 else ""}">'
                f'{v}</td>'
                for j, v in enumerate(vals))
            body_rows += f'<tr style="background:{bg};">{cells}</tr>\n'

        raise_c = sum(1 for r in rows if r["tag"] == "raise")
        lower_c = sum(1 for r in rows if r["tag"] == "lower")
        hold_c  = sum(1 for r in rows if "hold" in r["tag"])

        html = f"""<!DOCTYPE html>
<html><head><meta charset="UTF-8"></head>
<body style="background:#0a0f1e;color:#e2e8f0;font-family:Arial,sans-serif;padding:20px;">
<div style="max-width:900px;margin:auto;">
  <h2 style="color:#e2b96f;border-bottom:1px solid #1e3a5f;padding-bottom:8px;">
    💡 Gelir Yönetimi Raporu</h2>
  <p style="color:#94a3b8;font-size:12px;">{now_str} &nbsp;•&nbsp; Ibis Styles Ankara</p>
  <div style="display:flex;gap:16px;margin:12px 0;">
    <span style="background:#0f2a0f;color:#4ade80;padding:4px 12px;border-radius:4px;font-size:12px;">
      ↑ Fiyat Artır: {raise_c} gün</span>
    <span style="background:#1a1a2e;color:#e2e8f0;padding:4px 12px;border-radius:4px;font-size:12px;">
      → Koru: {hold_c} gün</span>
    <span style="background:#2a0f0f;color:#f87171;padding:4px 12px;border-radius:4px;font-size:12px;">
      ↓ Fiyat Düşür: {lower_c} gün</span>
  </div>
  <table style="width:100%;border-collapse:collapse;margin-top:12px;">
    <thead><tr>{hdr_cells}</tr></thead>
    <tbody>{body_rows}</tbody>
  </table>
  <p style="color:#475569;font-size:10px;margin-top:16px;">
    Bu rapor Hinsig Revenue Intelligence tarafından otomatik oluşturulmuştur.</p>
</div></body></html>"""

        def _send():
            err = email_gonder(cfg, html, f"Gelir Yönetimi Raporu — {now_str}")
            if err:
                self.root.after(0, lambda e=err: messagebox.showerror("Hata", e))
            else:
                self.root.after(0, lambda: messagebox.showinfo(
                    "E-posta", f"✅ Gelir raporu gönderildi.\n{cfg['recipient']}"))
        threading.Thread(target=_send, daemon=True).start()

    #  SEKME: PİYASA ANALİZİ
    # ----------------------------------------------------------

    def _build_analiz_tab(self):
        t = self.frames["analiz"]

        # Başlık + Yenile butonu
        hdr = tk.Frame(t, bg=C["bg"])
        hdr.pack(fill=tk.X, padx=12, pady=(12, 4))
        tk.Label(hdr, text="Piyasa Analizi",
                 font=("Helvetica", 13, "bold"),
                 bg=C["bg"], fg=C["gold"]).pack(side=tk.LEFT)
        self._analiz_mail_btn = tk.Button(
            hdr, text="📧  E-posta Raporu",
            font=("Helvetica", 9, "bold"),
            bg=C["gold"], fg="#0a0a0a",
            relief=tk.FLAT, padx=12, pady=4, cursor="hand2",
            command=self._analiz_mail_gonder)
        self._analiz_mail_btn.pack(side=tk.RIGHT, padx=(0, 8))

        tk.Button(hdr, text="🔄  Yenile",
                  font=("Helvetica", 9), bg=C["blue"], fg="white",
                  relief=tk.FLAT, padx=10, pady=4, cursor="hand2",
                  command=self._analiz_yukle).pack(side=tk.RIGHT)

        self.analiz_status = tk.Label(t, text="Veri yüklemek için Yenile'ye basın.",
                                      font=("Courier New", 8),
                                      bg=C["bg"], fg=C["muted"], anchor=tk.W)
        self.analiz_status.pack(fill=tk.X, padx=14, pady=(0, 6))

        # Özet kartlar (4 kart: kendi fiyat, piyasa ort, öneri, pozisyon)
        self._analiz_kart_frm = tk.Frame(t, bg=C["bg"])
        self._analiz_kart_frm.pack(fill=tk.X, padx=12, pady=(0, 8))
        self._analiz_kartlar = {}
        for key, lbl in [("own", "Fiyatınız"), ("avg", "Piyasa Ort."),
                         ("rec", "Öneri"), ("pos", "Piyasa Konumu")]:
            card = tk.Frame(self._analiz_kart_frm, bg=C["card"],
                            padx=14, pady=10, relief=tk.FLAT)
            card.pack(side=tk.LEFT, padx=(0, 8), fill=tk.Y)
            tk.Label(card, text=lbl, font=("Helvetica", 8),
                     bg=C["card"], fg=C["muted"]).pack()
            val = tk.Label(card, text="—",
                           font=("Helvetica", 16, "bold"),
                           bg=C["card"], fg=C["text"])
            val.pack()
            self._analiz_kartlar[key] = val

        # ── Competitor Price Table (ttk.Treeview) ────────────────
        tk.Label(t, text="Rakip Fiyat Tablosu  — Bugün + 7 Gün",
                 font=("Helvetica", 9, "bold"),
                 bg=C["bg"], fg=C["muted"]).pack(anchor=tk.W, padx=14, pady=(4, 2))

        tv_outer = tk.Frame(t, bg=C["bg"])
        tv_outer.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 4))

        _DATE_COLS = ["otel"] + [f"d{i}" for i in range(8)] + ["ort"]
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("CP.Treeview",
            background   = C["surface"],
            foreground   = C["text"],
            fieldbackground = C["surface"],
            rowheight    = 26,
            font         = ("Courier New", 9))
        style.configure("CP.Treeview.Heading",
            background   = C["card"],
            foreground   = C["muted"],
            font         = ("Helvetica", 8, "bold"),
            relief       = "flat")
        style.map("CP.Treeview",
            background   = [("selected", C["blue"])],
            foreground   = [("selected", "white")])

        self._analiz_tree = ttk.Treeview(
            tv_outer, columns=_DATE_COLS, show="headings",
            style="CP.Treeview", selectmode="none")

        self._analiz_tree.heading("otel", text="Otel", anchor=tk.W)
        self._analiz_tree.column("otel", width=185, minwidth=120, anchor=tk.W, stretch=False)
        for i in range(8):
            self._analiz_tree.heading(f"d{i}", text=f"G+{i}", anchor=tk.CENTER)
            self._analiz_tree.column(f"d{i}", width=72, minwidth=60,
                                     anchor=tk.CENTER, stretch=False)
        self._analiz_tree.heading("ort", text="Hf.Ort.", anchor=tk.CENTER)
        self._analiz_tree.column("ort", width=72, minwidth=60, anchor=tk.CENTER, stretch=False)

        self._analiz_tree.tag_configure("ours",
            background=C["card"], foreground=C["gold"],
            font=("Courier New", 9, "bold"))
        self._analiz_tree.tag_configure("normal",
            background=C["surface"], foreground=C["text"])
        self._analiz_tree.tag_configure("alt",
            background="#0f1a2e", foreground=C["text"])

        xsb = ttk.Scrollbar(tv_outer, orient=tk.HORIZONTAL,
                             command=self._analiz_tree.xview)
        ysb = ttk.Scrollbar(tv_outer, orient=tk.VERTICAL,
                             command=self._analiz_tree.yview)
        self._analiz_tree.configure(
            xscrollcommand=xsb.set, yscrollcommand=ysb.set)
        xsb.pack(side=tk.BOTTOM, fill=tk.X)
        ysb.pack(side=tk.RIGHT,  fill=tk.Y)
        self._analiz_tree.pack(fill=tk.BOTH, expand=True)

        # Volatilite başlık
        tk.Label(t, text="Fiyat Değişkenliği (Volatilite)",
                 font=("Helvetica", 9, "bold"),
                 bg=C["bg"], fg=C["muted"]).pack(anchor=tk.W, padx=14, pady=(4, 2))
        self._vol_frm = tk.Frame(t, bg=C["bg"])
        self._vol_frm.pack(fill=tk.X, padx=12, pady=(0, 8))

    def _analiz_yukle(self):
        if not self.db_cfg.get("enabled"):
            self.analiz_status.config(text="⚠ Veritabanı aktif değil — E-posta sekmesinden ayarlayın.")
            return
        self.analiz_status.config(text="Yükleniyor...")
        threading.Thread(target=self._analiz_worker, daemon=True).start()

    def _analiz_worker(self):
        db_cfg    = self.db_cfg
        tenant_id = db_cfg.get("tenant_id", 1)
        own_id    = _db.get_own_hotel_id(db_cfg, tenant_id)
        if not own_id:
            self.analiz_status.config(text="⚠ Kendi otel kaydı bulunamadı — DB Tabloları Oluştur'u çalıştırın.")
            return

        today = datetime.date.today()
        dates = [today + datetime.timedelta(days=i) for i in range(8)]

        table   = _analytics.compset_table(db_cfg, own_id, dates, tenant_id)
        stats   = _analytics.market_stats(db_cfg, own_id, today, tenant_id)
        vol     = _analytics.volatility_report(db_cfg, own_id, tenant_id=tenant_id)

        if not table:
            self.analiz_status.config(text="⚠ Henüz fiyat verisi yok — önce Fiyat Botu ile çekin.")
            return

        # Öneri hesapla
        rec = None
        if stats:
            try:
                doluluk = self.doluluk_var.get() if hasattr(self, "doluluk_var") else 65
                taban   = int(self.taban_var.get()) if hasattr(self, "taban_var") else 1500
                import recommender as _rec
                rec = _rec.run_for_date(db_cfg, own_id, today, doluluk, taban, tenant_id)
            except Exception:
                pass

        # Kartları güncelle
        if stats:
            own_p = stats.get("own_price")
            avg_p = stats.get("market_avg")
            pos   = stats.get("position_pct")
            self._analiz_kartlar["own"].config(
                text=f"{own_p:,.0f} TL".replace(",", ".") if own_p else "—",
                fg=C["gold"])
            self._analiz_kartlar["avg"].config(
                text=f"{avg_p:,.0f} TL".replace(",", ".") if avg_p else "—",
                fg=C["blue"])
            if rec:
                rp = rec.get("recommended_price")
                self._analiz_kartlar["rec"].config(
                    text=f"{rp:,.0f} TL".replace(",", ".") if rp else "—",
                    fg=C["green"])
            pos_txt = f"%{pos}" if pos is not None else "—"
            pos_clr = C["green"] if pos and 30 <= pos <= 70 else C["orange"]
            self._analiz_kartlar["pos"].config(text=pos_txt, fg=pos_clr)

        # ── Treeview sütun başlıklarını tarihlerle güncelle ──────
        GUN = ["Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz"]
        for i, d in enumerate(dates):
            lbl = ("Bugün" if i == 0 else
                   ("Yarın" if i == 1 else f"{d.strftime('%d %b')}"))
            self._analiz_tree.heading(f"d{i}",
                text=f"{lbl}\n{GUN[d.weekday()]}")

        # ── Her tarih için min/max fiyat hesapla (renk işaretçisi için) ──
        col_prices = {}   # {date_str: [price, ...]}
        for row in table:
            if row["is_own"]:
                continue
            for i, d in enumerate(dates):
                entry = row["prices"].get(str(d), {})
                p     = entry.get("price")
                if p:
                    col_prices.setdefault(str(d), []).append(p)
        col_min = {d: min(v) for d, v in col_prices.items() if v}
        col_max = {d: max(v) for d, v in col_prices.items() if v}

        # ── Treeview'i temizle ve doldur ─────────────────────────
        for item in self._analiz_tree.get_children():
            self._analiz_tree.delete(item)

        for idx, row in enumerate(table):
            is_own = row["is_own"]
            prefix = "★ " if is_own else "  "
            name   = (prefix + row["hotel_name"])[:28]

            cells = [name]
            for d in dates:
                ds    = str(d)
                entry = row["prices"].get(ds, {})
                p     = entry.get("price")
                av    = entry.get("avail", "")
                if p:
                    txt = f"{p:,.0f}".replace(",", ".")
                    # En ucuz / en pahalı işaretçisi (rakipler arasında)
                    if not is_own:
                        if col_min.get(ds) and p == col_min[ds]:
                            txt = "▼ " + txt
                        elif col_max.get(ds) and p == col_max[ds]:
                            txt = "▲ " + txt
                elif av == "sold_out":
                    txt = "DOLU"
                elif av == "low":
                    txt = "SonOda"
                else:
                    txt = "—"
                cells.append(txt)

            avg_p = row.get("avg_price")
            cells.append(f"{avg_p:,.0f}".replace(",", ".") if avg_p else "—")

            tag = "ours" if is_own else ("alt" if idx % 2 else "normal")
            self._analiz_tree.insert("", tk.END, values=cells, tags=(tag,))

        # Volatilite — Ibis başa al, tüm otelleri göster
        for w in self._vol_frm.winfo_children():
            w.destroy()
        vol_sorted = sorted(vol, key=lambda x: (0 if x["is_own"] else 1,
                                                 x.get("hotel_name", "")))
        for v in vol_sorted:
            vf = tk.Frame(self._vol_frm, bg=C["surface"], pady=3)
            vf.pack(fill=tk.X, pady=1)
            name   = ("★ " if v["is_own"] else "   ") + v["hotel_name"][:24]
            vol_p  = v.get("volatility_pct")
            vol_clr = (C["red"]    if vol_p and vol_p > 15
                  else (C["orange"] if vol_p and vol_p > 8
                  else  C["green"]))
            name_fg = C["gold"] if v["is_own"] else C["text"]
            tk.Label(vf, text=name, width=28,
                     font=("Helvetica", 8), bg=C["surface"], fg=name_fg,
                     anchor=tk.W).pack(side=tk.LEFT, padx=4)
            tk.Label(vf, text=f"Ort: {v['avg_price']:,.0f}".replace(",", ".") if v['avg_price'] else "—",
                     width=16, font=("Courier New", 8), bg=C["surface"], fg=C["muted"]).pack(side=tk.LEFT)
            tk.Label(vf, text=f"Volatilite: %{vol_p:.1f}" if vol_p else "—",
                     font=("Courier New", 8), bg=C["surface"], fg=vol_clr).pack(side=tk.LEFT)

        self.analiz_status.config(
            text=f"✓ Güncellendi — {datetime.datetime.now().strftime('%H:%M')}")

        # Snapshot sakla (email raporu için)
        self._last_analiz = {
            "table":  table,
            "stats":  stats,
            "vol":    vol,
            "rec":    rec,
            "dates":  dates,
        }

    # ----------------------------------------------------------
    #  ANALİZ E-POSTA RAPORU
    # ----------------------------------------------------------

    def _analiz_mail_gonder(self):
        """Piyasa analizi e-posta raporunu gönder."""
        cfg = self.email_cfg
        if not cfg.get("php_url") or not cfg.get("recipient"):
            messagebox.showwarning(
                "E-posta Ayarı Eksik",
                "Lütfen önce E-posta / Ayarlar sekmesinden\n"
                "PHP URL ve alıcı adresini kaydedin.")
            return
        if not self._last_analiz:
            messagebox.showinfo(
                "Veri Yok",
                "Önce 'Yenile' butonuna basarak analizi yükleyin.")
            return
        self._analiz_mail_btn.config(state=tk.DISABLED, text="Gönderiliyor...")
        threading.Thread(target=self._analiz_mail_worker, daemon=True).start()

    def _analiz_mail_worker(self):
        try:
            cfg     = self.email_cfg
            snap    = self._last_analiz
            table   = snap.get("table",  [])
            stats   = snap.get("stats",  {})
            vol     = snap.get("vol",    [])
            rec     = snap.get("rec",    {})
            dates   = snap.get("dates",  [])
            now_str = datetime.datetime.now().strftime("%d %B %Y  %H:%M")
            bugun   = datetime.date.today().strftime("%d.%m.%Y")
            doluluk = self.doluluk_var.get() if hasattr(self, "doluluk_var") else 65

            # ── Özet metrikler ─────────────────────────────────
            own_p = stats.get("own_price") if stats else None
            avg_p = stats.get("market_avg") if stats else None
            rec_p = rec.get("recommended_price") if rec else None
            pos   = stats.get("position_pct") if stats else None

            def _fmt(v):
                return f"{v:,.0f} TL".replace(",", ".") if v else "—"

            pos_clr = ("#4ade80" if pos and 30 <= pos <= 70
                       else "#fb923c")

            # ── Rakip fiyat tablosu HTML ────────────────────────
            GUN = ["Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz"]
            date_headers = ""
            for d in dates:
                lbl = ("Bugün" if d == datetime.date.today()
                       else d.strftime("%d %b"))
                date_headers += (
                    f'<th style="padding:7px 10px;background:#0f3460;'
                    f'color:#94a3b8;font-size:11px;text-align:center;">'
                    f'{lbl}<br><span style="color:#4a5568;font-size:10px;">'
                    f'{GUN[d.weekday()]}</span></th>\n')

            price_rows = ""
            for row in table:
                is_own  = row["is_own"]
                bg_row  = "#1a3a5c" if is_own else "transparent"
                name    = ("★ " if is_own else "• ") + row["hotel_name"]
                name_cl = "#e2b96f" if is_own else "#e2e8f0"
                fw      = "bold" if is_own else "normal"
                cells   = ""
                for d in dates:
                    entry = row["prices"].get(str(d), {})
                    p     = entry.get("price")
                    av    = entry.get("avail", "")
                    if p:
                        val = f"{p:,.0f}".replace(",", ".")
                        cell_cl = "#e2b96f" if is_own else "#e2e8f0"
                    elif av == "sold_out":
                        val, cell_cl = "DOLU", "#f87171"
                    elif av == "low":
                        val, cell_cl = "Son Oda", "#fb923c"
                    else:
                        val, cell_cl = "—", "#4a5568"
                    cells += (
                        f'<td style="padding:6px 10px;text-align:center;'
                        f'color:{cell_cl};font-size:12px;">{val}</td>\n')
                avg_v   = row.get("avg_price")
                avg_txt = f"{avg_v:,.0f}".replace(",", ".") if avg_v else "—"
                cells  += (f'<td style="padding:6px 10px;text-align:center;'
                           f'color:#94a3b8;font-size:12px;">{avg_txt}</td>\n')
                price_rows += (
                    f'<tr style="background:{bg_row};border-bottom:1px solid #1e3a5f;">'
                    f'<td style="padding:7px 12px;color:{name_cl};'
                    f'font-weight:{fw};font-size:12px;white-space:nowrap;">{name}</td>'
                    f'{cells}</tr>\n')

            # ── Volatilite tablosu HTML ─────────────────────────
            vol_sorted = sorted(vol, key=lambda x: (0 if x["is_own"] else 1,
                                                     x.get("hotel_name", "")))
            vol_rows = ""
            for v in vol_sorted:
                is_own = v["is_own"]
                vp     = v.get("volatility_pct")
                avg_v  = v.get("avg_price")
                mn_v   = v.get("min_price")
                mx_v   = v.get("max_price")
                vol_cl = ("#f87171" if vp and vp > 15
                          else ("#fb923c" if vp and vp > 8 else "#4ade80"))
                name_cl = "#e2b96f" if is_own else "#e2e8f0"
                fw      = "bold" if is_own else "normal"
                prefix  = "★ " if is_own else "• "
                bg_row  = "#1a3a5c" if is_own else "transparent"
                vol_rows += (
                    f'<tr style="background:{bg_row};border-bottom:1px solid #1e3a5f;">'
                    f'<td style="padding:6px 12px;color:{name_cl};'
                    f'font-weight:{fw};font-size:12px;">{prefix}{v["hotel_name"]}</td>'
                    f'<td style="padding:6px 10px;text-align:right;color:#e2e8f0;'
                    f'font-size:12px;">{_fmt(avg_v)}</td>'
                    f'<td style="padding:6px 10px;text-align:right;color:#4ade80;'
                    f'font-size:12px;">{_fmt(mn_v)}</td>'
                    f'<td style="padding:6px 10px;text-align:right;color:#f87171;'
                    f'font-size:12px;">{_fmt(mx_v)}</td>'
                    f'<td style="padding:6px 10px;text-align:center;color:{vol_cl};'
                    f'font-weight:bold;font-size:12px;">'
                    f'%{vp:.1f}' if vp else '—'
                    f'</td></tr>\n')

            # ── Öneri delta ─────────────────────────────────────
            delta_html = ""
            if rec_p and own_p:
                diff = int(rec_p) - int(own_p)
                if diff > 0:
                    delta_html = (f'<span style="background:#14532d;color:#4ade80;'
                                  f'padding:2px 8px;border-radius:4px;font-size:13px;">'
                                  f'↑ +{diff:,} TL artış önerisi</span>'.replace(",", "."))
                elif diff < 0:
                    delta_html = (f'<span style="background:#431407;color:#fb923c;'
                                  f'padding:2px 8px;border-radius:4px;font-size:13px;">'
                                  f'↓ {diff:,} TL düşüş önerisi</span>'.replace(",", "."))
                else:
                    delta_html = ('<span style="background:#1e3a5f;color:#94a3b8;'
                                  'padding:2px 8px;border-radius:4px;font-size:13px;">'
                                  'Değişiklik gerekmez</span>')

            html = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
  * {{ box-sizing:border-box; margin:0; padding:0; }}
  body {{ font-family:'Segoe UI',Arial,sans-serif; background:#060d1a;
          color:#e2e8f0; padding:20px; }}
  .wrap {{ max-width:700px; margin:auto; }}
  .banner {{ background:linear-gradient(135deg,#0f2540 0%,#1a3a5c 100%);
             border-radius:12px 12px 0 0; padding:24px 28px;
             border-bottom:2px solid #e2b96f; }}
  .banner h1 {{ color:#e2b96f; font-size:22px; letter-spacing:1px; }}
  .banner p  {{ color:#94a3b8; font-size:12px; margin-top:4px; }}
  .body  {{ background:#0d1b2a; border-radius:0 0 12px 12px;
             padding:24px 28px; }}
  .cards {{ display:flex; gap:12px; margin-bottom:24px; flex-wrap:wrap; }}
  .card  {{ background:#16213e; border-radius:8px; padding:14px 18px;
             flex:1; min-width:130px; border-top:3px solid; }}
  .card.gold  {{ border-color:#e2b96f; }}
  .card.blue  {{ border-color:#3b82f6; }}
  .card.green {{ border-color:#4ade80; }}
  .card.amber {{ border-color:#fb923c; }}
  .card-lbl {{ color:#94a3b8; font-size:11px; text-transform:uppercase;
                letter-spacing:.5px; margin-bottom:6px; }}
  .card-val {{ font-size:20px; font-weight:bold; }}
  .card.gold  .card-val {{ color:#e2b96f; }}
  .card.blue  .card-val {{ color:#60a5fa; }}
  .card.green .card-val {{ color:#4ade80; }}
  .card.amber .card-val {{ color:{pos_clr}; }}
  .section-title {{ color:#e2b96f; font-size:14px; font-weight:bold;
                    margin:22px 0 10px; padding-bottom:6px;
                    border-bottom:1px solid #1e3a5f; }}
  table  {{ width:100%; border-collapse:collapse; font-size:12px; }}
  th     {{ background:#0f3460; color:#94a3b8; padding:7px 10px;
             font-size:11px; }}
  .delta {{ margin:10px 0 20px; }}
  .footer {{ color:#4a5568; font-size:11px; text-align:center;
              margin-top:24px; padding-top:16px;
              border-top:1px solid #1e3a5f; }}
</style>
</head>
<body>
<div class="wrap">

  <!-- Banner -->
  <div class="banner">
    <h1>📊 Hinsig — Piyasa Analizi Raporu</h1>
    <p>{now_str} &nbsp;•&nbsp; Ibis Styles Ankara &nbsp;•&nbsp; Doluluk: %{doluluk}</p>
  </div>

  <div class="body">

    <!-- Özet Kartlar -->
    <div class="cards">
      <div class="card gold">
        <div class="card-lbl">Fiyatınız</div>
        <div class="card-val">{_fmt(own_p)}</div>
      </div>
      <div class="card blue">
        <div class="card-lbl">Piyasa Ort.</div>
        <div class="card-val">{_fmt(avg_p)}</div>
      </div>
      <div class="card green">
        <div class="card-lbl">Öneri</div>
        <div class="card-val">{_fmt(rec_p)}</div>
      </div>
      <div class="card amber">
        <div class="card-lbl">Piyasa Konumu</div>
        <div class="card-val">{'%' + str(pos) if pos is not None else '—'}</div>
      </div>
    </div>

    <!-- Delta -->
    <div class="delta">{delta_html}</div>

    <!-- Rakip Fiyat Tablosu -->
    <div class="section-title">📅 Rakip Fiyat Tablosu — Bugün + 7 Gün</div>
    <table>
      <thead>
        <tr>
          <th style="text-align:left;padding:7px 12px;">Otel</th>
          {date_headers}
          <th style="text-align:center;padding:7px 10px;background:#0f3460;
              color:#94a3b8;font-size:11px;">H.Ort.</th>
        </tr>
      </thead>
      <tbody>
        {price_rows}
      </tbody>
    </table>

    <!-- Volatilite -->
    <div class="section-title">📈 Fiyat Değişkenliği (Volatilite) — Son 90 Gün</div>
    <table>
      <thead>
        <tr>
          <th style="text-align:left;padding:7px 12px;">Otel</th>
          <th style="text-align:right;padding:7px 10px;">Ortalama</th>
          <th style="text-align:right;padding:7px 10px;">Min</th>
          <th style="text-align:right;padding:7px 10px;">Maks</th>
          <th style="text-align:center;padding:7px 10px;">Volatilite</th>
        </tr>
      </thead>
      <tbody>
        {vol_rows}
      </tbody>
    </table>

    <div class="footer">
      Hinsig v9.0 — Ibis Styles Ankara &nbsp;|&nbsp;
      Bu rapor {now_str} tarihinde otomatik oluşturulmuştur.
    </div>

  </div>
</div>
</body>
</html>"""

            konu = f"📊 Hinsig Piyasa Analizi — {bugun}"
            err  = email_gonder(cfg, html, konu)
            if err:
                self.root.after(0, lambda: messagebox.showerror(
                    "Gönderim Hatası", err))
                self.root.after(0, lambda: self.analiz_status.config(
                    text=f"✗ E-posta gönderilemedi: {err}"))
            else:
                self.root.after(0, lambda: self.analiz_status.config(
                    text=f"✓ Piyasa analizi raporu gönderildi — {datetime.datetime.now().strftime('%H:%M')}"))
                self.root.after(0, lambda: messagebox.showinfo(
                    "Gönderildi",
                    f"Piyasa analizi raporu başarıyla gönderildi.\n→ {cfg['recipient']}"))

        except Exception as e:
            self.root.after(0, lambda: messagebox.showerror("Hata", str(e)))
        finally:
            self.root.after(0, lambda: self._analiz_mail_btn.config(
                state=tk.NORMAL, text="📧  E-posta Raporu"))

    # ----------------------------------------------------------
    #  SEKME: UYARILAR
    # ----------------------------------------------------------

    def _build_uyarilar_tab(self):
        t = self.frames["uyarilar"]

        hdr = tk.Frame(t, bg=C["bg"])
        hdr.pack(fill=tk.X, padx=12, pady=(12, 4))
        tk.Label(hdr, text="Uyarılar",
                 font=("Helvetica", 13, "bold"),
                 bg=C["bg"], fg=C["gold"]).pack(side=tk.LEFT)

        btn_frm = tk.Frame(hdr, bg=C["bg"])
        btn_frm.pack(side=tk.RIGHT)
        tk.Button(btn_frm, text="🔄  Yenile",
                  font=("Helvetica", 9), bg=C["blue"], fg="white",
                  relief=tk.FLAT, padx=10, pady=4, cursor="hand2",
                  command=self._uyarilar_yukle).pack(side=tk.LEFT, padx=(0, 6))
        tk.Button(btn_frm, text="✓  Tümünü Okundu İşaretle",
                  font=("Helvetica", 9), bg=C["card"], fg=C["muted"],
                  relief=tk.FLAT, padx=10, pady=4, cursor="hand2",
                  command=self._uyarilar_okundu).pack(side=tk.LEFT, padx=(0, 6))
        tk.Button(btn_frm, text="🗑  Tümünü Sil",
                  font=("Helvetica", 9), bg="#3b1a1a", fg=C["red"],
                  relief=tk.FLAT, padx=10, pady=4, cursor="hand2",
                  command=self._uyarilar_hepsini_sil).pack(side=tk.LEFT)

        self.uyari_status = tk.Label(t, text="",
                                     font=("Courier New", 8),
                                     bg=C["bg"], fg=C["muted"], anchor=tk.W)
        self.uyari_status.pack(fill=tk.X, padx=14, pady=(0, 4))

        # Uyarı listesi (scrollable)
        container = tk.Frame(t, bg=C["bg"])
        container.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 8))

        canvas   = tk.Canvas(container, bg=C["bg"], highlightthickness=0)
        scrollbar = tk.Scrollbar(container, orient=tk.VERTICAL, command=canvas.yview)
        self._uyari_list_frm = tk.Frame(canvas, bg=C["bg"])

        self._uyari_list_frm.bind("<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=self._uyari_list_frm, anchor=tk.NW)
        canvas.configure(yscrollcommand=scrollbar.set)

        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

    def _uyarilar_yukle(self):
        if not self.db_cfg.get("enabled"):
            self.uyari_status.config(text="⚠ Veritabanı aktif değil.")
            return
        threading.Thread(target=self._uyarilar_worker, daemon=True).start()

    def _uyarilar_worker(self):
        tenant_id = self.db_cfg.get("tenant_id", 1)
        alert_list = _db.get_unread_alerts(self.db_cfg, tenant_id, limit=100)

        for w in self._uyari_list_frm.winfo_children():
            w.destroy()

        if not alert_list:
            tk.Label(self._uyari_list_frm, text="Yeni uyarı yok.",
                     font=("Helvetica", 10), bg=C["bg"], fg=C["muted"]).pack(pady=20)
            self.uyari_status.config(text="Uyarı bulunamadı.")
            return

        SEV_COLOR = {"critical": C["red"], "warning": C["orange"], "info": C["blue"]}
        SEV_ICON  = {"critical": "🔴", "warning": "🟡", "info": "🟢"}

        for a in alert_list:
            sev     = a.get("severity", "info")
            clr     = SEV_COLOR.get(sev, C["muted"])
            icon    = SEV_ICON.get(sev, "⚪")
            bg      = C["card"] if not a.get("is_read") else C["surface"]
            alert_id = a.get("id")

            af = tk.Frame(self._uyari_list_frm, bg=bg, pady=8, padx=12)
            af.pack(fill=tk.X, pady=2)

            top = tk.Frame(af, bg=bg)
            top.pack(fill=tk.X)
            tk.Label(top, text=f"{icon} {a['message']}",
                     font=("Helvetica", 9, "bold" if not a.get("is_read") else "normal"),
                     bg=bg, fg=clr, anchor=tk.W, wraplength=620).pack(side=tk.LEFT, fill=tk.X, expand=True)

            ts = a.get("created_at")
            if ts:
                ts_str = ts.strftime("%d.%m %H:%M") if hasattr(ts, "strftime") else str(ts)[:16]
                tk.Label(top, text=ts_str, font=("Courier New", 7),
                         bg=bg, fg=C["muted"]).pack(side=tk.RIGHT, padx=(6, 0))

            # Sil butonu
            tk.Button(top, text="✕",
                      font=("Helvetica", 8), bg="#3b1a1a", fg=C["red"],
                      relief=tk.FLAT, padx=4, pady=1, cursor="hand2",
                      command=lambda aid=alert_id, frm=af: self._uyari_sil(aid, frm)
                      ).pack(side=tk.RIGHT, padx=(6, 0))

            if a.get("old_price") and a.get("new_price"):
                detail = (f"  {a['old_price']:,.0f} → {a['new_price']:,.0f} TL  "
                          f"({a.get('change_pct', 0):+.1f}%)")
                tk.Label(af, text=detail.replace(",", "."),
                         font=("Courier New", 8),
                         bg=bg, fg=C["muted"], anchor=tk.W).pack(fill=tk.X)

        unread = sum(1 for a in alert_list if not a.get("is_read"))
        self.uyari_status.config(
            text=f"{len(alert_list)} uyarı · {unread} okunmamış · "
                 f"{datetime.datetime.now().strftime('%H:%M')}")

    def _uyarilar_okundu(self):
        if not self.db_cfg.get("enabled"):
            return
        _db.mark_alerts_read(self.db_cfg, self.db_cfg.get("tenant_id", 1))
        self._uyarilar_yukle()
        self._guncelle_uyari_badge(0)

    def _uyari_sil(self, alert_id: int, frm):
        """Tek uyarıyı DB'den siler ve satırı kaldırır."""
        if not self.db_cfg.get("enabled") or not alert_id:
            return
        _db.delete_alert(self.db_cfg, alert_id)
        frm.destroy()
        # Badge'i güncelle
        tenant_id = self.db_cfg.get("tenant_id", 1)
        n = _db.unread_alert_count(self.db_cfg, tenant_id)
        self._guncelle_uyari_badge(n)

    def _uyarilar_hepsini_sil(self):
        """Tüm uyarıları kalıcı olarak siler."""
        if not self.db_cfg.get("enabled"):
            return
        if not messagebox.askyesno("Uyarıları Sil",
                                   "Tüm uyarılar kalıcı olarak silinecek.\nEmin misiniz?"):
            return
        _db.delete_all_alerts(self.db_cfg, self.db_cfg.get("tenant_id", 1))
        self._uyarilar_yukle()
        self._guncelle_uyari_badge(0)
        self.uyari_status.config(text="✓ Tüm uyarılar silindi.")

    def _guncelle_uyari_badge(self, count: int):
        """Sidebar'daki Uyarılar butonuna okunmamış sayısı badge'i ekle."""
        btn = self._nav_btns.get("uyarilar")
        if btn:
            label = f"  🔔  Uyarılar ({count})" if count > 0 else "  🔔  Uyarılar"
            btn.config(text=label,
                       fg=C["red"] if count > 0 else C["text"])

    # ----------------------------------------------------------

    def _build_email_tab(self):
        outer = self.tab_email
        cfg   = self.email_cfg
        db    = self.db_cfg

        # ── Log paneli — alta sabitlenir (canvas'tan önce pack edilmeli) ──
        self.email_status = tk.Label(outer, text="",
                                     font=("Courier New", 8),
                                     bg=C["bg"], fg=C["muted"], anchor=tk.W)
        self.email_status.pack(side=tk.BOTTOM, fill=tk.X, padx=14, pady=(0, 2))

        self.email_log = ScrolledText(
            outer, state=tk.DISABLED, wrap=tk.WORD,
            font=("Courier New", 9), bg="#0d0d1a",
            fg="#c8d0e0", relief=tk.FLAT, height=8)
        self.email_log.pack(side=tk.BOTTOM, fill=tk.X, padx=8, pady=(0, 6))

        # ── Kaydırılabilir çerçeve (form alanı) ───────────────
        canvas = tk.Canvas(outer, bg=C["bg"], highlightthickness=0)
        vsb    = tk.Scrollbar(outer, orient=tk.VERTICAL, command=canvas.yview)
        canvas.configure(yscrollcommand=vsb.set)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        t = tk.Frame(canvas, bg=C["bg"])
        _win = canvas.create_window((0, 0), window=t, anchor="nw")

        def _on_resize(event):
            canvas.itemconfig(_win, width=event.width)
        canvas.bind("<Configure>", _on_resize)

        def _on_frame_resize(event):
            canvas.configure(scrollregion=canvas.bbox("all"))
        t.bind("<Configure>", _on_frame_resize)

        def _on_mousewheel(event):
            canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
        canvas.bind_all("<MouseWheel>", _on_mousewheel)

        # ---- Veritabanı Ayarları ----
        db_frm = tk.LabelFrame(t, text=" PostgreSQL Veritabanı ",
                               font=("Helvetica", 9, "bold"),
                               bg=C["surface"], fg=C["orange"],
                               padx=14, pady=12, relief=tk.FLAT)
        db_frm.pack(fill=tk.X, padx=12, pady=(12, 6))

        def db_row(parent, label, row_i, default="", width=24, show=None):
            tk.Label(parent, text=label, font=("Helvetica", 9),
                     bg=C["surface"], fg=C["muted"],
                     width=14, anchor=tk.E).grid(row=row_i, column=0,
                                                  sticky=tk.E, padx=(0, 8), pady=3)
            var = tk.StringVar(value=default)
            kw  = {"textvariable": var, "width": width,
                   "font": ("Courier New", 9), "bg": C["card"],
                   "fg": C["orange"], "relief": tk.FLAT,
                   "insertbackground": C["orange"]}
            if show:
                kw["show"] = show
            tk.Entry(parent, **kw).grid(row=row_i, column=1, sticky=tk.W, pady=3)
            return var

        self._dv_host     = db_row(db_frm, "Host:",     0, db.get("host", "localhost"))
        self._dv_port     = db_row(db_frm, "Port:",     1, str(db.get("port", 5432)), width=8)
        self._dv_dbname   = db_row(db_frm, "Veritabanı:", 2, db.get("dbname", "trivago_bot"))
        self._dv_user     = db_row(db_frm, "Kullanıcı:", 3, db.get("user", "postgres"))
        self._dv_password = db_row(db_frm, "Şifre:",    4, db.get("password", ""), show="*")

        self._dv_enabled = tk.BooleanVar(value=db.get("enabled", False))
        tk.Checkbutton(db_frm, text="Veritabanını aktif et",
                       variable=self._dv_enabled,
                       font=("Helvetica", 9),
                       bg=C["surface"], fg=C["text"],
                       selectcolor=C["card"],
                       activebackground=C["surface"]).grid(
                           row=5, column=1, sticky=tk.W, pady=(6, 0))

        db_btn_frm = tk.Frame(db_frm, bg=C["surface"])
        db_btn_frm.grid(row=6, column=0, columnspan=2, sticky=tk.W, pady=(8, 0))

        tk.Button(db_btn_frm, text="💾  DB Kaydet",
                  font=("Helvetica", 9, "bold"),
                  bg=C["orange"], fg="#0a0a0a",
                  relief=tk.FLAT, padx=10, pady=4, cursor="hand2",
                  command=self._db_kaydet).pack(side=tk.LEFT, padx=(0, 8))

        tk.Button(db_btn_frm, text="🔌  Bağlantı Test",
                  font=("Helvetica", 9),
                  bg=C["card"], fg=C["orange"],
                  relief=tk.FLAT, padx=10, pady=4, cursor="hand2",
                  command=self._db_test).pack(side=tk.LEFT, padx=(0, 8))

        tk.Button(db_btn_frm, text="⚙  Tabloları Oluştur",
                  font=("Helvetica", 9),
                  bg=C["card"], fg=C["muted"],
                  relief=tk.FLAT, padx=10, pady=4, cursor="hand2",
                  command=self._db_init).pack(side=tk.LEFT, padx=(0, 8))
        tk.Button(db_btn_frm, text="🕒  Slot'a Dönüştür",
                  font=("Helvetica", 9),
                  bg="#1a2a1a", fg=C["green"],
                  relief=tk.FLAT, padx=10, pady=4, cursor="hand2",
                  command=self._db_migrate_slots).pack(side=tk.LEFT, padx=(0, 8))

        self._dv_status = tk.Label(db_frm, text="",
                                   font=("Courier New", 8),
                                   bg=C["surface"], fg=C["muted"], anchor=tk.W)
        self._dv_status.grid(row=7, column=0, columnspan=2, sticky=tk.W, pady=(4, 0))

        # ---- Ayarlar formu ----
        frm = tk.LabelFrame(t, text=" SMTP Ayarları ", font=("Helvetica", 9, "bold"),
                            bg=C["surface"], fg=C["gold"],
                            padx=14, pady=12, relief=tk.FLAT)
        frm.pack(fill=tk.X, padx=12, pady=(12, 6))

        def row(parent, label, row_i, default="", width=30, show=None):
            tk.Label(parent, text=label, font=("Helvetica", 9),
                     bg=C["surface"], fg=C["muted"],
                     width=18, anchor=tk.E).grid(row=row_i, column=0,
                                                  sticky=tk.E, padx=(0, 8), pady=3)
            var = tk.StringVar(value=default)
            kw  = {"textvariable": var, "width": width,
                   "font": ("Courier New", 9), "bg": C["card"],
                   "fg": C["gold"], "relief": tk.FLAT,
                   "insertbackground": C["gold"]}
            if show:
                kw["show"] = show
            tk.Entry(parent, **kw).grid(row=row_i, column=1, sticky=tk.W, pady=3)
            return var

        self._ev_phpurl  = row(frm, "PHP URL:",        0, cfg.get("php_url", "https://ispolar.app/send_mail.php"), width=44)
        self._ev_phpkey  = row(frm, "Güvenlik Kodu:", 1, cfg.get("php_key", "trivago_ibis_2026"), width=34)
        self._ev_to      = row(frm, "Alıcı (To):",   2, cfg.get("recipient", ""), width=34)

        # Gönderim saati
        tk.Label(frm, text="Gönderim saati:", font=("Helvetica", 9),
                 bg=C["surface"], fg=C["muted"],
                 width=18, anchor=tk.E).grid(row=5, column=0, sticky=tk.E, padx=(0, 8), pady=3)
        saat_frm = tk.Frame(frm, bg=C["surface"])
        saat_frm.grid(row=5, column=1, sticky=tk.W, pady=3)
        self._ev_hour = tk.Spinbox(saat_frm, from_=0, to=23, width=4,
                                   font=("Courier New", 9),
                                   bg=C["card"], fg=C["gold"], relief=tk.FLAT,
                                   justify=tk.CENTER)
        self._ev_hour.delete(0, tk.END)
        self._ev_hour.insert(0, str(cfg.get("send_hour", 8)))
        self._ev_hour.pack(side=tk.LEFT)
        tk.Label(saat_frm, text=":00", font=("Courier New", 9),
                 bg=C["surface"], fg=C["muted"]).pack(side=tk.LEFT, padx=3)

        # Etkin mi?
        self._ev_enabled = tk.BooleanVar(value=cfg.get("enabled", False))
        tk.Checkbutton(frm, text="Otomatik sabah raporu aktif",
                       variable=self._ev_enabled,
                       font=("Helvetica", 9),
                       bg=C["surface"], fg=C["text"],
                       selectcolor=C["card"],
                       activebackground=C["surface"]).grid(
                           row=6, column=1, sticky=tk.W, pady=(6, 0))

        # Rapor içeriği seçimi
        tk.Label(frm, text="Rapor içeriği:", font=("Helvetica", 9),
                 bg=C["surface"], fg=C["muted"],
                 width=18, anchor=tk.E).grid(row=7, column=0,
                                              sticky=tk.NE, padx=(0, 8), pady=(8, 0))
        rp_frm = tk.Frame(frm, bg=C["surface"])
        rp_frm.grid(row=7, column=1, sticky=tk.W, pady=(8, 0))

        self._ev_rep_fiyat    = tk.BooleanVar(value=cfg.get("report_fiyat",    True))
        self._ev_rep_oneri    = tk.BooleanVar(value=cfg.get("report_oneri",    True))
        self._ev_rep_uyarilar = tk.BooleanVar(value=cfg.get("report_uyarilar", True))
        self._ev_rep_analiz   = tk.BooleanVar(value=cfg.get("report_analiz",   False))

        for var, label in [
            (self._ev_rep_fiyat,    "📊 Rakip fiyat tablosu"),
            (self._ev_rep_oneri,    "💡 Fiyat önerisi"),
            (self._ev_rep_uyarilar, "🔔 Aktif uyarılar"),
            (self._ev_rep_analiz,   "🔍 Piyasa analizi özeti"),
        ]:
            tk.Checkbutton(rp_frm, text=label, variable=var,
                           font=("Helvetica", 9),
                           bg=C["surface"], fg=C["text"],
                           selectcolor=C["card"],
                           activebackground=C["surface"]).pack(anchor=tk.W, pady=1)

        # ---- Gece Gelecek Fiyat Taraması ----
        gt_frm = tk.LabelFrame(t, text=" Gece Gelecek Fiyat Taraması ",
                               font=("Helvetica", 9, "bold"),
                               bg=C["surface"], fg=C["gold"],
                               padx=14, pady=12, relief=tk.FLAT)
        gt_frm.pack(fill=tk.X, padx=12, pady=(4, 2))

        self._ev_future_scan = tk.BooleanVar(
            value=cfg.get("auto_future_scan", False))
        tk.Checkbutton(gt_frm,
                       text="Gece otomatik gelecek fiyat taraması aktif",
                       variable=self._ev_future_scan,
                       font=("Helvetica", 9),
                       bg=C["surface"], fg=C["text"],
                       selectcolor=C["card"],
                       activebackground=C["surface"]).grid(
                           row=0, column=0, columnspan=2,
                           sticky=tk.W, pady=(0, 6))

        tk.Label(gt_frm, text="Tarama saati:",
                 font=("Helvetica", 9), bg=C["surface"],
                 fg=C["muted"], anchor=tk.E).grid(
                     row=1, column=0, sticky=tk.E, padx=(0, 8))
        h_frm = tk.Frame(gt_frm, bg=C["surface"])
        h_frm.grid(row=1, column=1, sticky=tk.W)
        self._ev_future_hour = tk.Spinbox(
            h_frm, from_=0, to=23, width=4,
            font=("Courier New", 9),
            bg=C["card"], fg=C["gold"], relief=tk.FLAT,
            justify=tk.CENTER)
        self._ev_future_hour.delete(0, tk.END)
        self._ev_future_hour.insert(0, str(cfg.get("future_scan_hour", 2)))
        self._ev_future_hour.pack(side=tk.LEFT)
        tk.Label(h_frm, text=":00", font=("Courier New", 9),
                 bg=C["surface"], fg=C["muted"]).pack(side=tk.LEFT, padx=3)

        tk.Label(gt_frm, text="İleri gün sayısı:",
                 font=("Helvetica", 9), bg=C["surface"],
                 fg=C["muted"], anchor=tk.E).grid(
                     row=2, column=0, sticky=tk.E, padx=(0, 8), pady=(4, 0))
        d_frm = tk.Frame(gt_frm, bg=C["surface"])
        d_frm.grid(row=2, column=1, sticky=tk.W, pady=(4, 0))
        self._ev_future_days = tk.Spinbox(
            d_frm, from_=7, to=90, width=4,
            font=("Courier New", 9),
            bg=C["card"], fg=C["gold"], relief=tk.FLAT,
            justify=tk.CENTER)
        self._ev_future_days.delete(0, tk.END)
        self._ev_future_days.insert(0, str(cfg.get("future_scan_days", 30)))
        self._ev_future_days.pack(side=tk.LEFT)
        tk.Label(d_frm, text="gün", font=("Helvetica", 9),
                 bg=C["surface"], fg=C["muted"]).pack(side=tk.LEFT, padx=4)

        # ---- Telegram Ayarları ----
        tg_frm = tk.LabelFrame(t, text=" Telegram Uyarıları ",
                               font=("Helvetica", 9, "bold"),
                               bg=C["surface"], fg=C["blue"],
                               padx=14, pady=12, relief=tk.FLAT)
        tg_frm.pack(fill=tk.X, padx=12, pady=(4, 6))

        self._ev_tg_token   = row(tg_frm, "Bot Token:",  0,
                                  cfg.get("tg_token", ""), width=40)
        self._ev_tg_chat_id = row(tg_frm, "Chat ID:",    1,
                                  cfg.get("tg_chat_id", ""), width=24)

        self._ev_tg_enabled = tk.BooleanVar(value=cfg.get("tg_enabled", False))
        tk.Checkbutton(tg_frm, text="Fiyat değişiminde Telegram uyarısı gönder + bot komutlarını dinle",
                       variable=self._ev_tg_enabled,
                       font=("Helvetica", 9),
                       bg=C["surface"], fg=C["text"],
                       selectcolor=C["card"],
                       activebackground=C["surface"]).grid(
                           row=2, column=1, sticky=tk.W, pady=(6, 0))

        tk.Label(tg_frm,
                 text="1) Telegram'da @BotFather'a yazın → /newbot → Token alın\n"
                      "2) Botunuza bir mesaj gönderin\n"
                      "3) Chat ID için: bota /start yazın, aşağıdaki Test butonuna basın",
                 font=("Helvetica", 8), bg=C["surface"], fg=C["muted"],
                 justify=tk.LEFT).grid(row=3, column=0, columnspan=2,
                                       sticky=tk.W, pady=(8, 0))

        # ---- Butonlar ----
        btn_frm = tk.Frame(t, bg=C["bg"])
        btn_frm.pack(fill=tk.X, padx=12, pady=4)

        tk.Button(btn_frm, text="💾  Kaydet",
                  font=("Helvetica", 9, "bold"),
                  bg=C["gold"], fg="#0a0a0a",
                  relief=tk.FLAT, padx=12, pady=6, cursor="hand2",
                  command=self._email_kaydet).pack(side=tk.LEFT, padx=(0, 8))

        tk.Button(btn_frm, text="📤  Şimdi Rapor Gönder",
                  font=("Helvetica", 9),
                  bg=C["blue"], fg="white",
                  relief=tk.FLAT, padx=12, pady=6, cursor="hand2",
                  command=self._email_gonder_thread).pack(side=tk.LEFT, padx=(0, 8))

        tk.Button(btn_frm, text="✈  Telegram Test",
                  font=("Helvetica", 9),
                  bg=C["blue"], fg="white",
                  relief=tk.FLAT, padx=12, pady=6, cursor="hand2",
                  command=self._tg_test_gonder).pack(side=tk.LEFT)


        self._elog("E-posta ayarlarını doldurun ve Kaydet'e tıklayın.\n"
                   "PHP URL : send_mail.php dosyasının tam adresi (https://ispolar.app/send_mail.php)\n"
                   "Alıcı   : Raporun gideceği e-posta adresi\n\n",
                   "info")

    def _elog(self, text, tag=None):
        l = self.email_log
        l.config(state=tk.NORMAL)
        l.tag_config("info",  font=("Courier New", 9), foreground=C["muted"])
        l.tag_config("ok",    font=("Courier New", 9), foreground=C["green"])
        l.tag_config("err",   font=("Courier New", 9), foreground=C["red"])
        (l.insert(tk.END, text, tag) if tag else l.insert(tk.END, text))
        l.see(tk.END)
        l.config(state=tk.DISABLED)

    # ----------------------------------------------------------
    #  VERİTABANI AKSIYONLARI
    # ----------------------------------------------------------

    def _db_kaydet(self):
        self.db_cfg.update({
            "host":     self._dv_host.get().strip(),
            "port":     int(self._dv_port.get().strip() or 5432),
            "dbname":   self._dv_dbname.get().strip(),
            "user":     self._dv_user.get().strip(),
            "password": self._dv_password.get().strip(),
            "enabled":  self._dv_enabled.get(),
        })
        _db.save_db_config(self.app_path, self.db_cfg)
        self._dv_status.config(text="✓ Veritabanı ayarları kaydedildi.", fg=C["green"])

    def _db_test(self):
        self._db_kaydet()
        self._dv_status.config(text="Bağlantı test ediliyor...", fg=C["muted"])
        def _worker():
            err = _db.test_connection(self.db_cfg)
            if err:
                self._dv_status.config(text=f"✗ {err}", fg=C["red"])
            else:
                self._dv_status.config(text="✓ Bağlantı başarılı!", fg=C["green"])
        threading.Thread(target=_worker, daemon=True).start()

    def _db_init(self):
        self._db_kaydet()
        self._dv_status.config(text="Tablolar oluşturuluyor...", fg=C["muted"])
        def _worker():
            err = _db.init_db(self.db_cfg, self.app_path)
            if err:
                self._dv_status.config(text=f"✗ {err}", fg=C["red"])
                return
            err = _db.seed_hotels(self.db_cfg, HOTEL_DEFS)
            if err:
                self._dv_status.config(text=f"✗ Seed hatası: {err}", fg=C["red"])
            else:
                self._dv_status.config(
                    text="✓ Tablolar oluşturuldu, oteller eklendi.", fg=C["green"])
        threading.Thread(target=_worker, daemon=True).start()

    def _db_migrate_slots(self):
        """Eski fiyat kayıtlarını 3 saatlik slot modeline göre temizler."""
        if not self.db_cfg.get("enabled"):
            self._dv_status.config(text="⚠ Veritabanı aktif değil.", fg=C["orange"])
            return
        if not messagebox.askyesno(
                "Slot Migrasyonu",
                "Her gün 8 zaman dilimine (00:00, 03:00, 06:00...) göre\n"
                "fazla fiyat kayıtları silinecek; her dilimde yalnızca\n"
                "en son kayıt bırakılacak.\n\n"
                "Eski oturum isimleri de slot formatına dönüştürülecek.\n\n"
                "Devam edilsin mi?"):
            return
        self._dv_status.config(text="Migrasyon çalışıyor...", fg=C["muted"])

        def _worker():
            try:
                deleted, updated = _db.migrate_to_slots(self.db_cfg)
                self.root.after(0, lambda: self._dv_status.config(
                    text=f"✓ Migrasyon tamamlandı — {deleted} kayıt silindi, "
                         f"{updated} oturum güncellendi.",
                    fg=C["green"]))
            except Exception as e:
                self.root.after(0, lambda err=str(e): self._dv_status.config(
                    text=f"✗ Migrasyon hatası: {err}", fg=C["red"]))

        threading.Thread(target=_worker, daemon=True).start()

    def _pickup_pdf_yukle(self):
        """Opera PMS 'History and Forecast' PDF raporundan OTB/ADR verisi yükle."""
        from tkinter import filedialog
        path = filedialog.askopenfilename(
            title="Opera PDF Seç",
            filetypes=[("PDF Dosyaları", "*.pdf *.PDF"), ("Tümü", "*.*")])
        if not path:
            return
        if not self.db_cfg.get("enabled"):
            messagebox.showwarning("Uyarı", "Veritabanı aktif değil.")
            return

        def _worker():
            try:
                data_list, skipped = _pickup.parse_opera_pdf(path)
            except RuntimeError as e:
                self.root.after(0, lambda err=str(e): messagebox.showerror("Hata", err))
                return
            except Exception as e:
                self.root.after(0, lambda err=str(e): messagebox.showerror("PDF Okuma Hatası", err))
                return

            if not data_list:
                skip_txt = ""
                if skipped:
                    skip_txt = "\n\nAtlanan satır örnekleri:\n" + "\n".join(skipped[:5])
                self.root.after(0, lambda st=skip_txt: messagebox.showwarning(
                    "Uyarı",
                    "PDF'de geçerli veri satırı bulunamadı.\n"
                    "Lütfen Opera 'History and Forecast' raporunu kullanın." + st))
                return

            tenant_id = self.db_cfg.get("tenant_id", 1)
            snap_date = datetime.date.today()
            saved, errors = _db.save_bulk_snapshot(
                self.db_cfg, tenant_id, snap_date, data_list)

            def _done(sk=skipped):
                skip_info = f"\n\n⚠ {len(sk)} satır atlandı" if sk else ""
                messagebox.showinfo(
                    "Opera PDF İçe Aktarma",
                    f"Dosya: {path.split('/')[-1]}\n\n"
                    f"✓ {saved} tarih kaydedildi  ({errors} DB hatası)\n"
                    f"Tarih: {data_list[0]['check_date'].strftime('%d.%m.%Y')} "
                    f"— {data_list[-1]['check_date'].strftime('%d.%m.%Y')}"
                    + skip_info)

            self.root.after(0, _done)

        threading.Thread(target=_worker, daemon=True).start()

    def _email_kaydet(self):
        self.email_cfg.update({
            "php_url":       self._ev_phpurl.get().strip(),
            "php_key":       self._ev_phpkey.get().strip(),
            "recipient":     self._ev_to.get().strip(),
            "send_hour":     int(self._ev_hour.get()),
            "enabled":       self._ev_enabled.get(),
            "tg_token":      self._ev_tg_token.get().strip(),
            "tg_chat_id":    self._ev_tg_chat_id.get().strip(),
            "tg_enabled":    self._ev_tg_enabled.get(),
            "report_fiyat":       self._ev_rep_fiyat.get(),
            "report_oneri":       self._ev_rep_oneri.get(),
            "report_uyarilar":    self._ev_rep_uyarilar.get(),
            "report_analiz":      self._ev_rep_analiz.get(),
            "auto_future_scan":   self._ev_future_scan.get(),
            "future_scan_hour":   int(self._ev_future_hour.get()),
            "future_scan_days":   int(self._ev_future_days.get()),
        })
        save_email_config(self.app_path, self.email_cfg)
        self.email_status.config(text="✓ Ayarlar kaydedildi.")
        self._elog("✓ Ayarlar kaydedildi.\n", "ok")
        # Telegram polling'i güncelle
        self._tg_durdur()
        if self.email_cfg.get("tg_enabled") and self.email_cfg.get("tg_token"):
            self._tg_baslat()

    # ----------------------------------------------------------
    #  TELEGRAM BOT — KOMİT DİNLEME
    # ----------------------------------------------------------

    def _tg_baslat(self):
        if self._tg_polling:
            return
        self._tg_polling = True
        threading.Thread(target=self._tg_poll_loop, daemon=True).start()
        self._elog("✅ Telegram bot dinlemeye başladı.\n", "ok")

    def _tg_durdur(self):
        self._tg_polling = False
        self._elog("⏹ Telegram bot durduruldu.\n", "info")

    def _tg_poll_loop(self):
        """getUpdates ile gelen komutları dinler."""
        token  = self.email_cfg.get("tg_token", "")
        offset = 0
        while self._tg_polling and token:
            try:
                r = _requests.get(
                    f"https://api.telegram.org/bot{token}/getUpdates",
                    params={"offset": offset, "timeout": 10},
                    timeout=15,
                )
                updates = r.json().get("result", [])
                for upd in updates:
                    offset = upd["update_id"] + 1
                    msg = upd.get("message") or upd.get("edited_message")
                    if not msg:
                        continue
                    chat_id = str(msg["chat"]["id"])
                    text    = msg.get("text", "").strip().lower()

                    # Sadece kayıtlı chat'ten gelen komutları kabul et
                    izinli = self.email_cfg.get("tg_chat_id", "")
                    if izinli and chat_id != izinli:
                        continue

                    if text in ("/fiyat", "/fiyat@" + token.split(":")[0]):
                        self._tg_komut_fiyat(token, chat_id)
                    elif text in ("/durum",):
                        self._tg_komut_durum(token, chat_id)
                    elif text.startswith("/gelecek_cek"):
                        # /gelecek_cek veya /gelecek_cek 14
                        parts = text.split()
                        gun = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 7
                        self._tg_komut_gelecek_cek(token, chat_id, gun)
                    elif text.startswith("/gelecek"):
                        # /gelecek veya /gelecek 14
                        parts = text.split()
                        gun = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 7
                        self._tg_komut_gelecek(token, chat_id, gun)
                    elif text in ("/temizle", "/uyari_temizle"):
                        self._tg_komut_temizle(token, chat_id)
                    elif text in ("/yardim", "/start", "/help"):
                        telegram_gonder(token, chat_id,
                            "🏨 Hinsig Komutları:\n\n"
                            "/fiyat — Şu an fiyatları çek\n"
                            "/durum — Son çekilen fiyatları göster\n"
                            "/gelecek [gün] — Gelecek N günlük fiyatları DB'den göster (varsayılan 7)\n"
                            "/gelecek_cek [gün] — Gelecek N günü scrape et ve kaydet\n"
                            "/temizle — Tüm uyarıları sil (onay olarak kullanılır)\n"
                            "/yardim — Bu menü")
            except Exception:
                pass
            time.sleep(2)

    def _tg_komut_fiyat(self, token: str, chat_id: str):
        """Telegram'dan /fiyat geldiğinde scraper'ı başlatır."""
        if self._tg_scraping:
            telegram_gonder(token, chat_id, "⏳ Zaten bir fiyat çekimi devam ediyor, bekleyin.")
            return
        self._tg_scraping = True
        telegram_gonder(token, chat_id, "🔍 Fiyatlar çekiliyor, lütfen bekleyin...")

        def _worker():
            try:
                # Mevcut scraper'ı GUI thread'inden tetikle
                self.root.after(0, self._start_scrape)
                # Scraper bitene kadar bekle (scrape_btn tekrar NORMAL olur)
                for _ in range(120):   # max 2 dk
                    time.sleep(2)
                    try:
                        if self.scrape_btn["state"] == "normal":
                            break
                    except Exception:
                        break
                # Sonuçları gönder
                if self.last_prices:
                    satirlar = []
                    for hdef in HOTEL_DEFS:
                        n = hdef["name"]
                        p = self.last_prices.get(n, "—")
                        a = self.last_avail.get(n, "")
                        badge = " 🔥DOLU" if a == "SOLD_OUT" else (" ⚠SonOda" if a == "LOW_AVAIL" else "")
                        star  = " ★" if hdef.get("our_hotel") else "  "
                        satirlar.append(f"{star}{n}: {p}{badge}")
                    mesaj = (f"📊 Fiyat Raporu [{datetime.datetime.now().strftime('%H:%M')}]\n\n"
                             + "\n".join(satirlar))
                else:
                    mesaj = "⚠ Fiyat verisi alınamadı."
                telegram_gonder(token, chat_id, mesaj)
            finally:
                self._tg_scraping = False

        threading.Thread(target=_worker, daemon=True).start()

    def _tg_komut_temizle(self, token: str, chat_id: str):
        """Tüm uyarıları siler ve Telegram'a onay gönderir."""
        db_cfg = self.db_cfg
        if not db_cfg.get("enabled"):
            telegram_gonder(token, chat_id, "⚠ Veritabanı bağlı değil.")
            return
        tenant_id = db_cfg.get("tenant_id", 1)
        # Kaç uyarı var öğren
        alerts_before = _db.get_unread_alerts(db_cfg, tenant_id, limit=200)
        total = len(alerts_before)
        _db.delete_all_alerts(db_cfg, tenant_id)
        # UI'daki badge'i sıfırla
        self.root.after(0, lambda: self._guncelle_uyari_badge(0))
        telegram_gonder(token, chat_id,
            f"✅ {total} uyarı silindi.\n"
            f"Uyarılar sekmesi temizlendi.")

    def _tg_komut_durum(self, token: str, chat_id: str):
        """DB'den en son fiyatları çekip döner."""
        db_cfg = self.db_cfg

        def _worker():
            try:
                if db_cfg.get("enabled"):
                    prices = _analytics.get_latest_prices(
                        db_cfg, db_cfg.get("tenant_id", 1))
                else:
                    prices = self.last_prices or {}

                if not prices:
                    telegram_gonder(token, chat_id,
                        "ℹ Henüz fiyat kaydı yok. /fiyat komutuyla çekin.")
                    return

                satirlar = []
                for hdef in HOTEL_DEFS:
                    n = hdef["name"]
                    p = prices.get(n, "—")
                    star = " ★" if hdef.get("our_hotel") else "  "
                    if p == "SOLD_OUT":
                        satirlar.append(f"{star}{n}: DOLU 🔥")
                    else:
                        satirlar.append(f"{star}{n}: {p}")

                kaynak = "DB" if db_cfg.get("enabled") else "RAM"
                zaman  = datetime.datetime.now().strftime("%H:%M")
                telegram_gonder(token, chat_id,
                    f"📊 Son Fiyatlar [{zaman}] ({kaynak})\n\n" + "\n".join(satirlar))
            except Exception as e:
                telegram_gonder(token, chat_id, f"✗ Hata: {e}")

        threading.Thread(target=_worker, daemon=True).start()

    def _tg_komut_gelecek(self, token: str, chat_id: str, gun: int = 7):
        """Gelecek N günlük fiyatları DB'den çekip Telegram + HTML e-posta gönderir."""
        db_cfg = self.db_cfg
        if not db_cfg.get("enabled"):
            telegram_gonder(token, chat_id, "⚠ Veritabanı bağlı değil.")
            return

        def _worker():
            try:
                bas      = datetime.date.today() + datetime.timedelta(days=1)
                bit      = datetime.date.today() + datetime.timedelta(days=gun)
                tenant   = db_cfg.get("tenant_id", 1)
                results  = _db.get_future_prices(db_cfg, tenant, bas, bit)

                if not results:
                    telegram_gonder(token, chat_id,
                        f"ℹ Önümüzdeki {gun} gün için DB'de veri yok.\n"
                        "/gelecek_cek komutuyla çekilebilir.")
                    return

                GUN_K    = ["Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz"]
                GUN_FULL = ["Pazartesi", "Salı", "Çarşamba", "Perşembe",
                            "Cuma", "Cumartesi", "Pazar"]
                our_name = next(
                    (h["name"] for h in HOTEL_DEFS if h.get("our_hotel")), "")
                now_str  = datetime.datetime.now().strftime("%d.%m.%Y %H:%M")

                # ── Telegram text mesajı ──────────────────────────
                lines = [f"📅 Gelecek {gun} Gün Fiyatları\n"]
                for date_str in sorted(results.keys()):
                    prices = results[date_str]
                    try:
                        d     = datetime.date.fromisoformat(date_str)
                        tarih = d.strftime("%d.%m") + f" {GUN_K[d.weekday()]}"
                    except Exception:
                        tarih = date_str
                    our_p = prices.get(our_name)
                    comp  = [v for k, v in prices.items()
                             if k != our_name and isinstance(v, int)]
                    avg   = int(sum(comp) / len(comp)) if comp else None
                    our_txt = (f"{our_p:,}".replace(",", ".") + " TL"
                               if isinstance(our_p, int) else
                               ("DOLU" if our_p == "DOLU" else "—"))
                    avg_txt = (f"ort:{avg:,}".replace(",", ".") + " TL"
                               if avg else "")
                    lines.append(f"📆 {tarih}  ★{our_txt}  {avg_txt}")

                telegram_gonder(token, chat_id, "\n".join(lines))

                # ── HTML e-posta ──────────────────────────────────
                email_cfg = self.email_cfg
                if not (email_cfg.get("enabled") and email_cfg.get("recipient")):
                    return  # e-posta ayarlı değilse geç

                # Her tarih için satır verisi hazırla
                rows_data = []
                for date_str in sorted(results.keys()):
                    try:
                        d = datetime.date.fromisoformat(date_str)
                    except Exception:
                        continue
                    prices   = results[date_str]
                    our_p    = prices.get(our_name)
                    comp_map = {k: v for k, v in prices.items()
                                if k != our_name}
                    comp_int = [v for v in comp_map.values()
                                if isinstance(v, int)]
                    avg  = int(sum(comp_int) / len(comp_int)) if comp_int else None
                    mn   = min(comp_int) if comp_int else None
                    mx   = max(comp_int) if comp_int else None
                    rows_data.append({
                        "date":     d,
                        "our_p":    our_p,
                        "avg":      avg,
                        "min":      mn,
                        "max":      mx,
                        "comp_map": comp_map,
                    })

                def _fmt(v):
                    return f"{v:,.0f} TL".replace(",", ".") if v else "—"

                # ── Tarih satırları (ana tablo) ───────────────────
                date_rows_html = ""
                for r in rows_data:
                    d       = r["date"]
                    our_p   = r["our_p"]
                    avg     = r["avg"]
                    mn      = r["min"]
                    mx      = r["max"]
                    is_wknd = d.weekday() >= 5

                    # Fiyat rengi: piyasanın altında=yeşil, üstünde=kırmızı
                    if isinstance(our_p, int) and avg:
                        ratio   = (our_p - avg) / avg
                        our_clr = ("#4ade80" if ratio <= -0.05
                                   else "#f87171" if ratio >= 0.10
                                   else "#e2b96f")
                    else:
                        our_clr = "#94a3b8"

                    if isinstance(our_p, int) and avg:
                        bar_our  = min(100, int(our_p / mx * 100)) if mx else 50
                        bar_avg  = min(100, int(avg  / mx * 100)) if mx else 50
                        bar_html = f"""
                        <div style="margin:4px 0;">
                          <div style="display:flex;align-items:center;gap:6px;margin-bottom:2px;">
                            <span style="width:30px;font-size:10px;color:#94a3b8;">★</span>
                            <div style="flex:1;background:#0d1b2a;border-radius:3px;height:10px;">
                              <div style="width:{bar_our}%;background:{our_clr};height:10px;border-radius:3px;"></div>
                            </div>
                            <span style="width:70px;font-size:11px;color:{our_clr};text-align:right;">{_fmt(our_p)}</span>
                          </div>
                          <div style="display:flex;align-items:center;gap:6px;">
                            <span style="width:30px;font-size:10px;color:#94a3b8;">ort</span>
                            <div style="flex:1;background:#0d1b2a;border-radius:3px;height:10px;">
                              <div style="width:{bar_avg}%;background:#3b82f6;height:10px;border-radius:3px;"></div>
                            </div>
                            <span style="width:70px;font-size:11px;color:#60a5fa;text-align:right;">{_fmt(avg)}</span>
                          </div>
                        </div>"""
                    elif our_p == "DOLU":
                        bar_html = '<span style="color:#f87171;font-weight:bold;">DOLU</span>'
                    else:
                        bar_html = '<span style="color:#94a3b8;">Veri yok</span>'

                    # Rakip fiyatlar küçük tablo
                    comp_cells = ""
                    for cname, cv in r["comp_map"].items():
                        short = cname.split()[0][:12]
                        if cv == "DOLU":
                            cv_str = '<span style="color:#f87171;">DOLU</span>'
                        elif isinstance(cv, int):
                            cv_str = f'<span style="color:#94a3b8;">{_fmt(cv)}</span>'
                        else:
                            cv_str = '<span style="color:#4a5568;">—</span>'
                        comp_cells += (
                            f'<span style="margin-right:10px;font-size:10px;">'
                            f'{short}: {cv_str}</span>')

                    bg_row  = "#1a2a3a" if is_wknd else "#0f1e2e"
                    day_clr = "#fb923c" if is_wknd else "#94a3b8"
                    date_rows_html += f"""
                    <tr style="background:{bg_row};border-bottom:1px solid #1e3a5f;">
                      <td style="padding:10px 14px;white-space:nowrap;vertical-align:top;">
                        <div style="font-size:15px;font-weight:bold;color:#e2e8f0;">
                          {d.strftime("%d.%m.%Y")}
                        </div>
                        <div style="font-size:11px;color:{day_clr};">
                          {GUN_FULL[d.weekday()]}
                          {"🏖" if is_wknd else ""}
                        </div>
                      </td>
                      <td style="padding:10px 14px;vertical-align:top;min-width:220px;">
                        {bar_html}
                        <div style="margin-top:6px;font-size:10px;color:#4a5568;">
                          min:{_fmt(mn)} &nbsp; maks:{_fmt(mx)}
                        </div>
                      </td>
                      <td style="padding:10px 14px;vertical-align:top;font-size:10px;">
                        {comp_cells}
                      </td>
                    </tr>"""

                html = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
  * {{ box-sizing:border-box; margin:0; padding:0; }}
  body {{ font-family:'Segoe UI',Arial,sans-serif; background:#060d1a;
          color:#e2e8f0; padding:20px; }}
  .wrap {{ max-width:720px; margin:auto; }}
  .banner {{ background:linear-gradient(135deg,#0f2540 0%,#1a3a5c 100%);
             border-radius:12px 12px 0 0; padding:24px 28px;
             border-bottom:2px solid #e2b96f; }}
  .banner h1 {{ color:#e2b96f; font-size:22px; letter-spacing:1px; }}
  .banner p  {{ color:#94a3b8; font-size:12px; margin-top:4px; }}
  .body  {{ background:#0d1b2a; border-radius:0 0 12px 12px;
             padding:24px 28px; }}
  .section-title {{ color:#e2b96f; font-size:14px; font-weight:bold;
                    margin:0 0 14px; padding-bottom:6px;
                    border-bottom:1px solid #1e3a5f; }}
  table  {{ width:100%; border-collapse:collapse; }}
  .legend {{ display:flex; gap:16px; margin-bottom:16px; flex-wrap:wrap; }}
  .leg-item {{ display:flex; align-items:center; gap:6px;
               font-size:11px; color:#94a3b8; }}
  .leg-dot  {{ width:10px; height:10px; border-radius:50%; }}
  .footer {{ color:#4a5568; font-size:11px; text-align:center;
              margin-top:24px; padding-top:16px;
              border-top:1px solid #1e3a5f; }}
</style>
</head>
<body>
<div class="wrap">

  <div class="banner">
    <h1>📅 Hinsig — Gelecek {gun} Gün Fiyat Raporu</h1>
    <p>{now_str} &nbsp;•&nbsp; {our_name} &nbsp;•&nbsp; {gun} gün</p>
  </div>

  <div class="body">

    <div class="section-title">Tarih Bazlı Fiyat Karşılaştırması</div>

    <div class="legend">
      <div class="leg-item">
        <div class="leg-dot" style="background:#4ade80;"></div>
        Piyasa altında (&gt;%5 ucuz)
      </div>
      <div class="leg-item">
        <div class="leg-dot" style="background:#e2b96f;"></div>
        Piyasa yakını
      </div>
      <div class="leg-item">
        <div class="leg-dot" style="background:#f87171;"></div>
        Piyasa üstünde (&gt;%10 pahalı)
      </div>
      <div class="leg-item">
        <div class="leg-dot" style="background:#3b82f6;"></div>
        Piyasa ortalaması
      </div>
    </div>

    <table>
      <tbody>
        {date_rows_html}
      </tbody>
    </table>

    <div class="footer">
      Hinsig v9.0 — {our_name} &nbsp;|&nbsp;
      Bu rapor /gelecek komutuyla {now_str} tarihinde oluşturulmuştur.
    </div>

  </div>
</div>
</body>
</html>"""

                konu = f"📅 Hinsig Gelecek {gun} Gün — {datetime.date.today().strftime('%d.%m.%Y')}"
                err  = email_gonder(email_cfg, html, konu)
                if err:
                    telegram_gonder(token, chat_id, f"⚠ E-posta gönderilemedi: {err}")
                else:
                    telegram_gonder(token, chat_id,
                        f"✉ Detaylı HTML rapor {email_cfg['recipient']} adresine gönderildi.")

            except Exception as e:
                telegram_gonder(token, chat_id, f"✗ Hata: {e}")

        threading.Thread(target=_worker, daemon=True).start()

    def _tg_komut_gelecek_cek(self, token: str, chat_id: str, gun: int = 7):
        """Gelecek N günü scrape edip DB'ye kaydeder, sonuç gönderir."""
        if not SELENIUM_OK:
            telegram_gonder(token, chat_id, "⚠ Selenium yüklü değil.")
            return
        if not self.db_cfg.get("enabled"):
            telegram_gonder(token, chat_id, "⚠ Veritabanı bağlı değil.")
            return
        if getattr(self, "_tg_scraping", False):
            telegram_gonder(token, chat_id,
                "⏳ Başka bir çekim devam ediyor, bekleyin.")
            return

        gun = max(1, min(gun, 30))   # 1-30 arasında sınırla
        telegram_gonder(token, chat_id,
            f"🔍 Gelecek {gun} gün scrape ediliyor, lütfen bekleyin...\n"
            f"(Bu işlem birkaç dakika sürebilir)")
        self._tg_scraping = True

        def _worker():
            db_cfg    = self.db_cfg
            tenant_id = db_cfg.get("tenant_id", 1)
            today     = datetime.date.today()
            bas       = today + datetime.timedelta(days=1)
            bit       = today + datetime.timedelta(days=gun)
            tarihler  = [bas + datetime.timedelta(days=i)
                         for i in range((bit - bas).days + 1)]
            driver = None
            ok_cnt = 0
            try:
                svc  = ChromeService(ChromeDriverManager().install(),
                                      service_args=["--log-level=OFF"])
                opts = webdriver.ChromeOptions()
                opts.add_argument("--disable-gpu")
                opts.add_argument("--window-size=1920,1080")
                opts.add_argument("--log-level=3")
                opts.add_argument("--disable-extensions")
                opts.add_argument("--disable-blink-features=AutomationControlled")
                opts.add_experimental_option("excludeSwitches", ["enable-automation"])
                opts.add_experimental_option("useAutomationExtension", False)
                driver = webdriver.Chrome(service=svc, options=opts)
                driver.minimize_window()
                wait = WebDriverWait(driver, WAIT_TIMEOUT)

                iso_results: dict = {}
                for tarih in tarihler:
                    dp = (f"dr-{tarih.strftime('%Y%m%d')}"
                          f"-{(tarih + datetime.timedelta(days=1)).strftime('%Y%m%d')}-s")
                    gun_prices = {}
                    avail_dict = {}
                    for h in HOTEL_DEFS:
                        url = (f"https://www.trivago.com.tr/tr/lm/{h['slug']}"
                               f"?search={h['id']};{dp};drs-40;rc-1-1")
                        price_str, status, _ = scrape_price_with_retry(
                            driver, wait, url,
                            expected_hotel_name=h["name"], expected_hotel_id=h["id"])
                        gun_prices[h["name"]] = price_str
                        avail_dict[h["name"]] = status
                        time.sleep(1.2)

                    _db.save_future_prices(
                        db_cfg, tenant_id, tarih, gun_prices, avail_dict)
                    iso_results[tarih.isoformat()] = {
                        name: (parse_price_int(p)
                               if avail_dict.get(name) != "SOLD_OUT"
                               else "DOLU")
                        for name, p in gun_prices.items()
                    }
                    ok_cnt += 1

                try:
                    _alerts.run_future(db_cfg, iso_results, tenant_id)
                except Exception:
                    pass

                # Özet mesaj gönder
                GUN_K = ["Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz"]
                our_name = next(
                    (h["name"] for h in HOTEL_DEFS if h.get("our_hotel")), "")
                lines = [f"✅ {ok_cnt} gün kaydedildi\n"]
                for tarih in tarihler[:7]:   # en fazla 7 satır göster
                    ds     = tarih.isoformat()
                    prices = iso_results.get(ds, {})
                    our_p  = prices.get(our_name)
                    comp   = [v for k, v in prices.items()
                              if k != our_name and isinstance(v, int)]
                    avg    = int(sum(comp) / len(comp)) if comp else None
                    our_t  = (f"{our_p:,}".replace(",", ".") + " TL"
                              if isinstance(our_p, int) else
                              ("DOLU" if our_p == "DOLU" else "—"))
                    avg_t  = (f"ort:{avg:,}".replace(",", ".") + " TL"
                              if avg else "")
                    tarih_t = tarih.strftime("%d.%m") + f" {GUN_K[tarih.weekday()]}"
                    lines.append(f"📆 {tarih_t}  ★{our_t}  {avg_t}")
                if len(tarihler) > 7:
                    lines.append(f"...ve {len(tarihler)-7} gün daha")
                telegram_gonder(token, chat_id, "\n".join(lines))

            except Exception as e:
                telegram_gonder(token, chat_id, f"✗ Scrape hatası: {e}")
            finally:
                if driver:
                    try:
                        driver.quit()
                    except Exception:
                        pass
                self._tg_scraping = False

        threading.Thread(target=_worker, daemon=True).start()

    def _tg_test_gonder(self):
        token   = self._ev_tg_token.get().strip()
        chat_id = self._ev_tg_chat_id.get().strip()
        if not token:
            self.email_status.config(text="⚠ Bot token zorunlu.")
            self._elog("⚠ Bot token giriniz.\n", "err")
            return
        self.email_status.config(text="Telegram test mesajı gönderiliyor...")
        def _worker():
            # Chat ID girilmemişse getUpdates ile otomatik bul
            nonlocal chat_id
            if not chat_id and REQUESTS_OK:
                try:
                    r = _requests.get(
                        f"https://api.telegram.org/bot{token}/getUpdates",
                        timeout=10)
                    updates = r.json().get("result", [])
                    if updates:
                        chat_id = str(updates[-1]["message"]["chat"]["id"])
                        self._ev_tg_chat_id.set(chat_id)
                        self._elog(f"ℹ Chat ID otomatik bulundu: {chat_id}\n", "info")
                    else:
                        self.email_status.config(text="⚠ Chat ID bulunamadı — bota /start yazın.")
                        self._elog("⚠ Bota önce /start mesajı gönderin, sonra tekrar deneyin.\n", "err")
                        return
                except Exception as e:
                    self.email_status.config(text=f"✗ Hata: {e}")
                    self._elog(f"✗ {e}\n", "err")
                    return
            err = telegram_gonder(token, chat_id, "✅ Hinsig — Telegram bağlantısı başarılı!")
            if err:
                self.email_status.config(text=f"✗ Telegram Hata: {err}")
                self._elog(f"✗ Telegram hatası: {err}\n", "err")
            else:
                self.email_status.config(text="✓ Telegram test mesajı gönderildi.")
                self._elog("✓ Telegram test mesajı gönderildi.\n", "ok")
        threading.Thread(target=_worker, daemon=True).start()

    def _email_gonder_thread(self):
        self.email_status.config(text="E-posta gönderiliyor...")
        threading.Thread(target=self._email_worker, daemon=True).start()

    def _email_worker(self):
        cfg = self.email_cfg
        if not cfg.get("php_url") or not cfg.get("recipient"):
            self.email_status.config(text="⚠ PHP URL ve alıcı zorunlu.")
            self._elog("⚠ Lütfen PHP URL ve alıcı e-posta adresini girin.\n", "err")
            return

        doluluk     = self.doluluk_var.get() if hasattr(self, "doluluk_var") else 65
        oneri_sonuc = None
        if self.last_prices:
            try:
                taban = int(self.taban_var.get()) if hasattr(self, "taban_var") else TABAN_FIYAT
            except ValueError:
                taban = TABAN_FIYAT
            _tg_anemon_ref = None
            if self.db_cfg.get("enabled"):
                try:
                    _td = datetime.date.today()
                    _ta = _db.get_anemon_price_range(
                        self.db_cfg, self.db_cfg.get("tenant_id", 1), _td, _td)
                    _tg_anemon_ref = _ta.get(_td.isoformat())
                except Exception:
                    pass
            oneri_sonuc = fiyat_oneri_hesapla(self.last_prices, doluluk, taban,
                                              anemon_ref=_tg_anemon_ref)

        # Uyarılar (DB'den)
        alerts_list = None
        if cfg.get("report_uyarilar", True) and self.db_cfg:
            try:
                alerts_list = _db.get_unread_alerts(
                    self.db_cfg, self.db_cfg.get("tenant_id", 1))
            except Exception:
                alerts_list = []

        # Piyasa analizi özeti (DB'den)
        analiz_data = None
        if cfg.get("report_analiz", False) and self.db_cfg:
            try:
                own_id = _db.get_own_hotel_id(
                    self.db_cfg, self.db_cfg.get("tenant_id", 1))
                if own_id:
                    analiz_data = _analytics.market_stats(
                        self.db_cfg, own_id,
                        datetime.date.today(),
                        self.db_cfg.get("tenant_id", 1))
            except Exception:
                analiz_data = None

        html  = email_raporu_olustur(
            self.last_prices, oneri_sonuc, doluluk,
            report_cfg=cfg,
            alerts_list=alerts_list,
            analiz_data=analiz_data,
        )
        konu  = (f"Hinsig Sabah Raporu — "
                 f"{datetime.date.today().strftime('%d.%m.%Y')} "
                 f"{GUN_ADLARI[datetime.date.today().weekday()]}")
        err   = email_gonder(cfg, html, konu)

        if err:
            self.email_status.config(text=f"✗ Hata: {err}")
            self._elog(f"✗ Gönderilemedi: {err}\n", "err")
        else:
            self.email_status.config(
                text=f"✓ Rapor gönderildi — {datetime.datetime.now().strftime('%H:%M')}")
            self._elog(
                f"✓ Rapor gönderildi → {cfg['recipient']}  "
                f"({datetime.datetime.now().strftime('%H:%M')})\n", "ok")
            self._email_gonderildi_bugun = datetime.date.today()
            self.email_cfg["email_gonderildi_bugun"] = str(datetime.date.today())
            save_email_config(self.app_path, self.email_cfg)

    # ----------------------------------------------------------
    #  ZAMANLAYICI
    # ----------------------------------------------------------

    def _toggle_scheduler(self):
        if not self.scheduler_running:
            self.scheduler_running = True
            self.sched_btn.config(text="⏹  Döngüyü Durdur", bg=C["red"])
            threading.Thread(target=self._sched_loop, daemon=True).start()
        else:
            self.scheduler_running = False
            self.sched_btn.config(text="⏱  Döngüyü Başlat", bg=C["blue"])
            self.scraper_status.config(text="Döngü durduruldu.")

    def _sched_loop(self):
        SLOTS = [0, 3, 6, 9, 12, 15, 18, 21]  # 3 saatlik slotlar

        def next_slot_dt():
            """Bir sonraki slot zamanını datetime olarak döner."""
            now = datetime.datetime.now()
            for h in SLOTS:
                candidate = now.replace(hour=h, minute=0, second=0, microsecond=0)
                if candidate > now:
                    return candidate
            # Bugün slot kalmadı → yarın 03:00
            tomorrow = (now + datetime.timedelta(days=1)).replace(
                hour=3, minute=0, second=0, microsecond=0)
            return tomorrow

        last_scraped_slot = -1  # hangi slot'u son çektik

        while self.scheduler_running:
            time.sleep(20)
            if not self.scheduler_running:
                return

            now         = datetime.datetime.now()
            cur_slot    = (now.hour // 3) * 3  # şu anki slot saati
            nxt         = next_slot_dt()
            mins_to_nxt = int((nxt - now).total_seconds() / 60)

            # Slot başına geldik mi? (dakika 0-2 içinde, henüz çekilmedi)
            if now.minute < 3 and cur_slot != last_scraped_slot:
                last_scraped_slot = cur_slot
                self.root.after(0, self._start_scrape)
                self.root.after(0, lambda h=cur_slot: self.scraper_status.config(
                    text=f"Slot {h:02d}:00 taraması başladı"))
            else:
                self.root.after(0, lambda n=nxt, m=mins_to_nxt: self.scraper_status.config(
                    text=f"Sonraki tarama: {n.strftime('%H:%M')} ({m} dk)"))

            # Sabah raporu e-postası
            cfg = self.email_cfg
            if (cfg.get("enabled") and cfg.get("php_url") and cfg.get("recipient")
                    and now.hour == int(cfg.get("send_hour", 8))
                    and now.minute < 1
                    and self._email_gonderildi_bugun != datetime.date.today()):
                threading.Thread(target=self._email_worker, daemon=True).start()

            # Gece gelecek fiyat taraması
            if (cfg.get("auto_future_scan") and SELENIUM_OK
                    and now.hour == int(cfg.get("future_scan_hour", 2))
                    and now.minute < 1
                    and self._future_tarama_bugun != datetime.date.today()):
                threading.Thread(
                    target=self._run_future_auto_scan, daemon=True).start()


# ============================================================
#  GİRİŞ
# ============================================================

def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
