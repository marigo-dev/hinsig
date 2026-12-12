from __future__ import annotations

import datetime as dt
import json
import re
from typing import Any

import requests

from app.core.config import settings


SYSTEM_PROMPT = """Sen otel PMS raporlarini okuyan bir veri donusturme aracisin.
Gorevin PDF'ten cikarilmis metindeki konaklama tarihi bazli doluluk ve ADR satirlarini bulmak.
Farkli PMS programlari farkli kolon adlari kullanabilir.

Es anlamlar:
- check_date: Date, Stay Date, Business Date, Tarih
- otb_rooms: OTB, Rooms Sold, Occupied Rooms, Total Occ. Rooms, Sold Rooms, Room Nights
- occ_pct: Occ.%, Occupancy %, Occupancy, Doluluk
- otb_revenue: Total Revenue, Room Revenue, Accommodation Revenue, Revenue
- adr: ADR, Average Rate, Avg Rate

Sadece JSON dondur:
{
  "source_format": "opera_cloud" | "unknown" | string,
  "confidence": number,
  "warnings": string[],
  "rows": [
    {
      "check_date": "YYYY-MM-DD",
      "otb_rooms": number | null,
      "occ_pct": number | null,
      "otb_revenue": number | null,
      "adr": number | null
    }
  ]
}

Kurallar:
- Subtotal, total, header, forecast/history basliklarini satir olarak alma.
- Yuzde isaretini kaldir; occ_pct 0-100 arasi sayi olsun.
- Para birimlerini kaldir; sayilari JSON number olarak ver.
- Emin olmadigin satiri ekleme.
- Tarihi iki haneli yil olarak gorursen 2000'li yil kabul et.
"""


def parse_pdf_with_ai(pdf_path: str, *, total_rooms: int = 119) -> dict[str, Any]:
    text = _extract_pdf_text(pdf_path)
    if not text.strip():
        return {"ok": False, "source": "ai_pdf", "error": "PDF metni cikarilamadi.", "rows": []}

    payload = {
        "model": settings.ollama_model,
        "stream": False,
        "format": "json",
        "options": {"temperature": 0, "num_ctx": 16384},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    "Bu PMS raporundan tarih bazli doluluk ve ADR satirlarini JSON'a cevir.\n"
                    f"Otel toplam oda sayisi: {total_rooms}. OTB eksik ama doluluk yuzdesi varsa "
                    "otb_rooms alanini bos birak; backend hesaplayacak.\n\n"
                    f"{text[:45000]}"
                ),
            },
        ],
    }

    try:
        response = requests.post(
            f"{settings.ollama_base_url.rstrip('/')}/api/chat",
            json=payload,
            timeout=120,
        )
        response.raise_for_status()
        raw = response.json().get("message", {}).get("content", "")
        parsed = _parse_json(raw)
        rows, skipped = normalize_ai_rows(parsed.get("rows"), total_rooms=total_rooms)
        return {
            "ok": bool(rows),
            "source": "ai_pdf",
            "source_format": parsed.get("source_format") or "unknown",
            "confidence": _safe_float(parsed.get("confidence"), 0),
            "warnings": _list_of_strings(parsed.get("warnings")),
            "rows": rows,
            "skipped": skipped,
        }
    except Exception as exc:
        return {"ok": False, "source": "ai_pdf", "error": str(exc), "rows": []}


def normalize_ai_rows(value: Any, *, total_rooms: int = 119) -> tuple[list[dict[str, Any]], list[str]]:
    if not isinstance(value, list):
        return [], ["AI rows listesi donmedi."]

    rows: list[dict[str, Any]] = []
    skipped: list[str] = []
    seen: set[dt.date] = set()

    for item in value:
        if not isinstance(item, dict):
            skipped.append("The row is not an object.")
            continue
        try:
            check_date = _parse_date(item.get("check_date"))
            if not check_date:
                skipped.append(f"Invalid date: {item}")
                continue

            occ_pct = _safe_float(item.get("occ_pct"))
            otb_rooms = _safe_int(item.get("otb_rooms"))
            adr = _safe_float(item.get("adr"))
            otb_revenue = _safe_float(item.get("otb_revenue"))

            if occ_pct is not None:
                occ_pct = max(0, min(100, occ_pct))
            if otb_rooms is None and occ_pct is not None:
                otb_rooms = round(total_rooms * occ_pct / 100)
            if occ_pct is None and otb_rooms is not None and total_rooms:
                occ_pct = round(otb_rooms / total_rooms * 100, 2)
            if otb_revenue is None and adr is not None and otb_rooms is not None:
                otb_revenue = round(adr * otb_rooms, 2)
            if adr is None and otb_revenue is not None and otb_rooms:
                adr = round(otb_revenue / otb_rooms, 2)

            if otb_rooms is None or occ_pct is None:
                skipped.append(f"Missing occupancy or on-the-books rooms: {item}")
                continue
            if check_date in seen:
                continue
            seen.add(check_date)

            rows.append(
                {
                    "check_date": check_date,
                    "otb_rooms": int(max(0, otb_rooms)),
                    "occ_pct": round(float(occ_pct), 2),
                    "otb_revenue": float(otb_revenue or 0),
                    "adr": float(adr or 0),
                    "source": "ai_pdf",
                }
            )
        except Exception as exc:
            skipped.append(f"PARSE_ERR {item}: {exc}")

    rows.sort(key=lambda row: row["check_date"])
    return rows, skipped


def _extract_pdf_text(pdf_path: str) -> str:
    import pdfplumber

    chunks: list[str] = []
    with pdfplumber.open(pdf_path) as pdf:
        for index, page in enumerate(pdf.pages, start=1):
            text = page.extract_text(x_tolerance=1, y_tolerance=3) or ""
            if text.strip():
                chunks.append(f"--- PAGE {index} ---\n{text}")
    return "\n\n".join(chunks)


def _parse_json(raw: str) -> dict[str, Any]:
    cleaned = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL | re.IGNORECASE).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if not match:
            raise
        return json.loads(match.group(0))


def _parse_date(value: Any) -> dt.date | None:
    if value is None:
        return None
    text = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d.%m.%y", "%d/%m/%Y", "%d/%m/%y"):
        try:
            return dt.datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    return None


def _safe_float(value: Any, default: float | None = None) -> float | None:
    if value is None or value == "":
        return default
    try:
        if isinstance(value, str):
            cleaned = value.strip().replace("%", "").replace(" ", "")
            if "," in cleaned and "." in cleaned:
                cleaned = cleaned.replace(",", "")
            else:
                cleaned = cleaned.replace(",", ".")
            return float(cleaned)
        return float(value)
    except Exception:
        return default


def _safe_int(value: Any) -> int | None:
    number = _safe_float(value)
    if number is None:
        return None
    return int(round(number))


def _list_of_strings(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if str(item).strip()][:10]
