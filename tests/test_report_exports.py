from __future__ import annotations

import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
for path in (str(ROOT), str(BACKEND)):
    if path not in sys.path:
        sys.path.insert(0, path)

from app.services.report_exports import create_excel_report, create_pdf_report


def _sample_report() -> dict:
    return {
        "generated_at": "2026-06-29T15:00+03:00",
        "period_days": 30,
        "report_type": "executive",
        "report_title": "Executive Summary",
        "hotel_name": "Ibis Styles Ankara",
        "currency": "TRY",
        "summary": {
            "avg_occupancy_pct": 52.5,
            "avg_adr": 3570,
            "priced_days": 14,
            "avg_gap_pct": -8.2,
        },
        "ai_recommendation": {
            "recommended_price": 3400,
            "action": "hold",
            "confidence": 0.8,
            "summary": "Hold the current price.",
            "reasons": ["Occupancy is below target."],
            "risks": ["Demand may remain soft."],
            "next_steps": ["Monitor pickup."],
        },
        "daily_rows": [
            {
                "date": "2026-06-30",
                "occupancy_pct": 52.5,
                "otb": 62,
                "total_rooms": 119,
                "adr": 3570,
                "own_price": 3400,
                "market_avg": 3900,
                "market_min": 3200,
                "market_max": 4800,
            }
        ],
    }


def test_pdf_report_has_pdf_signature() -> None:
    content = create_pdf_report(_sample_report())
    assert content.startswith(b"%PDF")
    assert len(content) > 1_000


def test_excel_report_has_xlsx_signature() -> None:
    content = create_excel_report(_sample_report())
    assert content.startswith(b"PK")
    assert len(content) > 1_000
