from __future__ import annotations

import datetime as dt
import json
import tempfile
from pathlib import Path
from typing import Any

from fastapi import UploadFile

from app.services.app_settings import get_app_settings
from app.services.legacy_bridge import db_config, legacy_module
from app.services.occupancy_ai_parser import normalize_ai_rows, parse_pdf_with_ai
from app.services.saas import ensure_saas_schema, log_audit


async def create_pms_import(file: UploadFile, tenant_id: int, user_id: int | None = None) -> dict[str, Any]:
    ensure_saas_schema()
    filename = file.filename or "upload"
    suffix = Path(filename).suffix.lower()
    if suffix not in {".pdf", ".csv", ".xlsx"}:
        return {"ok": False, "error": "Only PDF, CSV and XLSX PMS reports are supported."}

    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp_path = Path(tmp.name)
            while chunk := await file.read(1024 * 1024):
                tmp.write(chunk)

        app_settings = get_app_settings(tenant_id)
        total_rooms = int(app_settings.get("total_rooms") or 119)
        parser = "unknown"
        source_format = "unknown"
        warnings: list[str] = []
        skipped: list[str] = []
        rows: list[dict[str, Any]] = []

        if suffix == ".pdf":
            pickup = legacy_module("pickup")
            rows, skipped = pickup.parse_opera_pdf(str(tmp_path))
            parser = "opera_pdf"
            source_format = "opera_cloud"
            if not rows:
                ai_result = parse_pdf_with_ai(str(tmp_path), total_rooms=total_rooms)
                rows = ai_result.get("rows", [])
                parser = "ai_pdf"
                source_format = ai_result.get("source_format") or "unknown"
                warnings = ai_result.get("warnings", [])
                skipped = ai_result.get("skipped", skipped)
                if ai_result.get("error"):
                    warnings.append(ai_result["error"])
        elif suffix == ".csv":
            rows, skipped = _parse_csv(tmp_path, total_rooms)
            parser = "csv"
            source_format = "generic_csv"
        else:
            rows, skipped = _parse_xlsx(tmp_path, total_rooms)
            parser = "xlsx"
            source_format = "generic_xlsx"

        import_id = _save_import(
            tenant_id=tenant_id,
            user_id=user_id,
            filename=filename,
            parser=parser,
            source_format=source_format,
            rows=rows,
            warnings=warnings + skipped[:10],
        )
        status = "ready" if rows else "failed"
        if not rows:
            _set_import_status(import_id, "failed", 0, len(skipped))
        log_audit(tenant_id, user_id, "import.create", "data_import", str(import_id), {"parser": parser, "rows": len(rows)})
        return {
            "ok": bool(rows),
            "import_id": import_id,
            "filename": filename,
            "parser": parser,
            "source_format": source_format,
            "status": status,
            "parsed": len(rows),
            "warnings": warnings,
            "skipped": skipped[:10],
            "rows": _import_rows(import_id, tenant_id),
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    finally:
        if tmp_path:
            try:
                tmp_path.unlink(missing_ok=True)
            except Exception:
                pass


def list_imports(tenant_id: int, limit: int = 50) -> dict[str, Any]:
    ensure_saas_schema()
    cfg = db_config()
    db = legacy_module("db")
    conn = db.get_conn(cfg)
    cur = conn.cursor()
    cur.execute(
        """
        SELECT id, filename, parser, source_format, status, parsed_count, saved_count,
               error_count, warnings, created_at, confirmed_at
          FROM data_imports
         WHERE tenant_id=%s
         ORDER BY created_at DESC
         LIMIT %s
        """,
        (tenant_id, max(1, min(limit, 100))),
    )
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return {"ok": True, "items": [_import_payload(row) for row in rows]}


def get_import(import_id: int, tenant_id: int) -> dict[str, Any]:
    ensure_saas_schema()
    cfg = db_config()
    db = legacy_module("db")
    conn = db.get_conn(cfg)
    cur = conn.cursor()
    cur.execute(
        """
        SELECT id, filename, parser, source_format, status, parsed_count, saved_count,
               error_count, warnings, created_at, confirmed_at
          FROM data_imports
         WHERE tenant_id=%s AND id=%s
        """,
        (tenant_id, import_id),
    )
    row = cur.fetchone()
    cur.close()
    conn.close()
    if not row:
        return {"ok": False, "error": "Import not found"}
    return {"ok": True, "import": _import_payload(row), "rows": _import_rows(import_id, tenant_id)}


def confirm_import(import_id: int, tenant_id: int, user_id: int | None = None) -> dict[str, Any]:
    ensure_saas_schema()
    rows = _ready_rows(import_id, tenant_id)
    if not rows:
        return {"ok": False, "error": "No ready rows to confirm"}
    db = legacy_module("db")
    cfg = db_config()
    saved, errors = db.save_bulk_snapshot(cfg, tenant_id, dt.date.today(), rows)
    _set_import_status(import_id, "confirmed" if errors == 0 else "partial", saved, errors, confirmed=True)
    log_audit(tenant_id, user_id, "import.confirm", "data_import", str(import_id), {"saved": saved, "errors": errors})
    return {"ok": errors == 0, "import_id": import_id, "saved": saved, "errors": errors}


def _parse_csv(path: Path, total_rooms: int) -> tuple[list[dict[str, Any]], list[str]]:
    import csv

    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        return normalize_ai_rows([_map_generic_row(row) for row in reader], total_rooms=total_rooms)


def _parse_xlsx(path: Path, total_rooms: int) -> tuple[list[dict[str, Any]], list[str]]:
    from openpyxl import load_workbook

    wb = load_workbook(path, read_only=True, data_only=True)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return [], ["Workbook is empty"]
    headers = [str(value or "").strip() for value in rows[0]]
    payload = []
    for row in rows[1:]:
        payload.append(_map_generic_row(dict(zip(headers, row))))
    return normalize_ai_rows(payload, total_rooms=total_rooms)


def _map_generic_row(row: dict[str, Any]) -> dict[str, Any]:
    normalized = {str(k).strip().lower().replace(" ", "_").replace(".", ""): v for k, v in row.items()}
    return {
        "check_date": _first(normalized, "check_date", "date", "stay_date", "business_date", "tarih"),
        "otb_rooms": _first(normalized, "otb_rooms", "otb", "rooms_sold", "occupied_rooms", "room_nights"),
        "occ_pct": _first(normalized, "occ_pct", "occ%", "occupancy", "occupancy_%", "doluluk"),
        "otb_revenue": _first(normalized, "otb_revenue", "total_revenue", "room_revenue", "revenue"),
        "adr": _first(normalized, "adr", "average_rate", "avg_rate"),
    }


def _first(row: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in row and row[key] not in (None, ""):
            return row[key]
    return None


def _save_import(
    *,
    tenant_id: int,
    user_id: int | None,
    filename: str,
    parser: str,
    source_format: str,
    rows: list[dict[str, Any]],
    warnings: list[str],
) -> int:
    cfg = db_config()
    db = legacy_module("db")
    conn = db.get_conn(cfg)
    cur = conn.cursor()
    status = "ready" if rows else "failed"
    cur.execute(
        """
        INSERT INTO data_imports (
            tenant_id, filename, parser, source_format, status,
            parsed_count, error_count, warnings, uploaded_by
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id
        """,
        (tenant_id, filename, parser, source_format, status, len(rows), 0 if rows else 1, json.dumps(warnings), user_id),
    )
    import_id = cur.fetchone()[0]
    for row in rows:
        confidence = float(row.get("confidence") or 1)
        row_status = "ready" if confidence >= 0.7 else "needs_review"
        cur.execute(
            """
            INSERT INTO import_rows (
                import_id, tenant_id, check_date, otb_rooms, total_rooms,
                occ_pct, adr, otb_revenue, source, confidence, status, raw
            )
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """,
            (
                import_id,
                tenant_id,
                row["check_date"],
                row.get("otb_rooms"),
                row.get("total_rooms"),
                row.get("occ_pct"),
                row.get("adr"),
                row.get("otb_revenue"),
                row.get("source", parser),
                confidence,
                row_status,
                json.dumps(row, default=str),
            ),
        )
    conn.commit()
    cur.close()
    conn.close()
    return int(import_id)


def _import_rows(import_id: int, tenant_id: int) -> list[dict[str, Any]]:
    cfg = db_config()
    db = legacy_module("db")
    conn = db.get_conn(cfg)
    cur = conn.cursor()
    cur.execute(
        """
        SELECT id, check_date, otb_rooms, total_rooms, occ_pct, adr, otb_revenue,
               source, confidence, status, error
          FROM import_rows
         WHERE tenant_id=%s AND import_id=%s
         ORDER BY check_date
        """,
        (tenant_id, import_id),
    )
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return [_row_payload(row) for row in rows]


def _ready_rows(import_id: int, tenant_id: int) -> list[dict[str, Any]]:
    rows = _import_rows(import_id, tenant_id)
    return [
        {
            "check_date": dt.date.fromisoformat(row["check_date"]),
            "otb_rooms": row["otb_rooms"],
            "total_rooms": row["total_rooms"] or 119,
            "occ_pct": row["occ_pct"],
            "adr": row["adr"],
            "otb_revenue": row["otb_revenue"],
            "source": row["source"],
        }
        for row in rows
        if row["status"] == "ready"
    ]


def _set_import_status(import_id: int, status: str, saved: int, errors: int, confirmed: bool = False) -> None:
    cfg = db_config()
    db = legacy_module("db")
    conn = db.get_conn(cfg)
    cur = conn.cursor()
    cur.execute(
        """
        UPDATE data_imports
           SET status=%s, saved_count=%s, error_count=%s,
               confirmed_at=CASE WHEN %s THEN NOW() ELSE confirmed_at END
         WHERE id=%s
        """,
        (status, saved, errors, confirmed, import_id),
    )
    conn.commit()
    cur.close()
    conn.close()


def _row_payload(row: tuple) -> dict[str, Any]:
    return {
        "id": row[0],
        "check_date": row[1].isoformat() if row[1] else None,
        "otb_rooms": row[2],
        "total_rooms": row[3],
        "occ_pct": float(row[4]) if row[4] is not None else None,
        "adr": float(row[5]) if row[5] is not None else None,
        "otb_revenue": float(row[6]) if row[6] is not None else None,
        "source": row[7],
        "confidence": float(row[8]) if row[8] is not None else None,
        "status": row[9],
        "error": row[10],
    }


def _import_payload(row: tuple) -> dict[str, Any]:
    return {
        "id": row[0],
        "filename": row[1],
        "parser": row[2],
        "source_format": row[3],
        "status": row[4],
        "parsed_count": row[5],
        "saved_count": row[6],
        "error_count": row[7],
        "warnings": row[8] or [],
        "created_at": row[9].isoformat() if row[9] else None,
        "confirmed_at": row[10].isoformat() if row[10] else None,
    }
