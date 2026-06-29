from __future__ import annotations

import io

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from app.api.deps import auth_context
from app.services.report_exports import REPORT_TYPES, build_report_data, create_excel_report, create_pdf_report


router = APIRouter(prefix="/reports", tags=["reports"])


@router.get("/export")
def export_report(
    format: str = "pdf",
    days: int = 30,
    report_type: str = "executive",
    ctx: dict = Depends(auth_context),
) -> StreamingResponse:
    report_format = format.lower()
    if report_format not in {"pdf", "xlsx"}:
        raise HTTPException(status_code=400, detail="Format must be pdf or xlsx")
    if report_type not in REPORT_TYPES:
        raise HTTPException(status_code=400, detail=f"Report type must be one of: {', '.join(REPORT_TYPES)}")

    data = build_report_data(int(ctx["tenant_id"]), days, report_type)
    hotel_slug = "".join(character.lower() if character.isalnum() else "-" for character in data["hotel_name"]).strip("-")
    if report_format == "xlsx":
        content = create_excel_report(data)
        media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        content = create_pdf_report(data)
        media_type = "application/pdf"

    filename = f"hinsig-{hotel_slug}-{report_type}-{days}-day.{report_format}"
    return StreamingResponse(
        io.BytesIO(content),
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
