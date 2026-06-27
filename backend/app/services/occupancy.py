from __future__ import annotations

import datetime as dt
import tempfile
from pathlib import Path
from typing import Any

from fastapi import UploadFile

from app.core.config import settings
from app.services.app_settings import get_app_settings
from app.services.occupancy_ai_parser import parse_pdf_with_ai
from app.services.legacy_bridge import db_config, legacy_module


async def upload_history_forecast_pdf(file: UploadFile, tenant_id: int | None = None) -> dict[str, Any]:
    tid = tenant_id or settings.default_tenant_id
    filename = file.filename or ""
    if not filename.lower().endswith(".pdf"):
        return {"ok": False, "error": "Lutfen History and Forecast PDF dosyasi yukleyin."}

    db = legacy_module("db")
    pickup = legacy_module("pickup")
    cfg = db_config()

    suffix = Path(filename).suffix or ".pdf"
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp_path = Path(tmp.name)
            while chunk := await file.read(1024 * 1024):
                tmp.write(chunk)

        parser = "opera_pdf"
        ai_result = None
        rows, skipped = pickup.parse_opera_pdf(str(tmp_path))
        if not rows:
            app_settings = get_app_settings(tid)
            total_rooms = int(app_settings.get("total_rooms") or 119)
            ai_result = parse_pdf_with_ai(str(tmp_path), total_rooms=total_rooms)
            rows = ai_result.get("rows", [])
            skipped = ai_result.get("skipped", skipped)
            parser = "ai_pdf"

        if not rows:
            return {
                "ok": False,
                "error": "PDF icinden doluluk ve ADR satiri okunamadi.",
                "parser": parser,
                "ai_error": ai_result.get("error") if ai_result else None,
                "skipped": skipped[:10],
            }

        snapshot_date = dt.date.today()
        saved, errors = db.save_bulk_snapshot(cfg, tid, snapshot_date, rows)
        summary = occupancy_summary(tid, days=14)
        return {
            "ok": errors == 0,
            "filename": filename,
            "snapshot_date": snapshot_date.isoformat(),
            "parser": parser,
            "source_format": ai_result.get("source_format") if ai_result else "opera_cloud",
            "ai_confidence": ai_result.get("confidence") if ai_result else None,
            "parsed": len(rows),
            "saved": saved,
            "errors": errors,
            "warnings": ai_result.get("warnings", []) if ai_result else [],
            "skipped": skipped[:10],
            "summary": summary,
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    finally:
        if tmp_path:
            try:
                tmp_path.unlink(missing_ok=True)
            except Exception:
                pass


def occupancy_summary(tenant_id: int | None = None, days: int = 14) -> dict[str, Any]:
    tid = tenant_id or settings.default_tenant_id
    db = legacy_module("db")
    cfg = db_config()
    today = dt.date.today()
    end_date = today + dt.timedelta(days=max(1, min(days, 60)) - 1)
    rows = db.get_pickup_summary(cfg, tid, today, end_date)
    avg_occ = None
    avg_adr = None
    if rows:
        avg_occ = round(sum(float(row.get("occupancy_pct") or 0) for row in rows) / len(rows), 1)
        adr_rows = [float(row.get("adr") or 0) for row in rows if row.get("adr")]
        avg_adr = round(sum(adr_rows) / len(adr_rows)) if adr_rows else None
    return {
        "tenant_id": tid,
        "date_from": today.isoformat(),
        "date_to": end_date.isoformat(),
        "avg_occupancy_pct": avg_occ,
        "avg_adr": avg_adr,
        "rows": rows,
    }
