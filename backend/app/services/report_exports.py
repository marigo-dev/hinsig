from __future__ import annotations

import datetime as dt
import io
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.services.ai_pricing import cached_or_fast_price_advice
from app.services.analysis import analysis_summary
from app.services.app_settings import get_app_settings
from app.services.occupancy import occupancy_summary


BRAND = "13877c"
DARK = "172033"
SOFT = "e8f3f1"
LINE = "d9e1e8"
REPORT_TYPES = {
    "executive": "Executive Summary",
    "occupancy": "Occupancy & ADR",
    "market": "Market Position",
    "ai_action": "AI Action Plan",
}


def build_report_data(tenant_id: int, days: int, report_type: str = "executive") -> dict[str, Any]:
    period = max(7, min(int(days or 30), 90))
    selected_type = report_type if report_type in REPORT_TYPES else "executive"
    settings = get_app_settings(tenant_id)
    occupancy = occupancy_summary(tenant_id, period)
    analysis = analysis_summary(tenant_id, period)
    ai_result = cached_or_fast_price_advice(tenant_id, language="en")
    advice = ai_result.get("advice") or {}

    occupancy_by_date = {str(row.get("check_date")): row for row in occupancy.get("rows", [])}
    trend_by_date = {str(row.get("date")): row for row in analysis.get("market_trend", [])}
    dates = sorted(set(occupancy_by_date) | set(trend_by_date))
    daily_rows = []
    for date_text in dates:
        occ = occupancy_by_date.get(date_text, {})
        trend = trend_by_date.get(date_text, {})
        daily_rows.append(
            {
                "date": date_text,
                "occupancy_pct": occ.get("occupancy_pct"),
                "otb": occ.get("otb"),
                "total_rooms": occ.get("total_rooms"),
                "adr": occ.get("adr"),
                "own_price": trend.get("own_price"),
                "market_avg": trend.get("market_avg"),
                "market_min": trend.get("market_min"),
                "market_max": trend.get("market_max"),
            }
        )

    return {
        "generated_at": dt.datetime.now().astimezone().isoformat(timespec="minutes"),
        "period_days": period,
        "report_type": selected_type,
        "report_title": REPORT_TYPES[selected_type],
        "hotel_name": settings.get("own_hotel_name") or settings.get("tenant_name") or "Hotel",
        "currency": settings.get("currency") or "TRY",
        "summary": {
            "avg_occupancy_pct": occupancy.get("avg_occupancy_pct"),
            "avg_adr": occupancy.get("avg_adr"),
            "priced_days": (analysis.get("summary") or {}).get("priced_days"),
            "avg_gap_pct": (analysis.get("summary") or {}).get("avg_gap_pct"),
        },
        "ai_recommendation": advice,
        "daily_rows": daily_rows,
    }


def create_excel_report(data: dict[str, Any]) -> bytes:
    workbook = Workbook()
    summary_sheet = workbook.active
    summary_sheet.title = "Summary"
    daily_sheet = workbook.create_sheet(_daily_sheet_title(data["report_type"]))
    ai_sheet = workbook.create_sheet("AI Action Plan")

    summary_sheet.merge_cells("A1:D1")
    summary_sheet["A1"] = f"Hinsig {data['report_title']} Report"
    summary_sheet["A1"].font = Font(size=20, bold=True, color="FFFFFF")
    summary_sheet["A1"].fill = PatternFill("solid", fgColor=DARK)
    summary_sheet["A1"].alignment = Alignment(vertical="center")
    summary_sheet.row_dimensions[1].height = 34

    summary_rows = [
        ("Hotel", data["hotel_name"]),
        ("Generated", data["generated_at"]),
        ("Report period", f"{data['period_days']} days"),
        ("Average occupancy", data["summary"].get("avg_occupancy_pct")),
        ("Average ADR", data["summary"].get("avg_adr")),
        ("Priced days", data["summary"].get("priced_days")),
        ("Average market gap", data["summary"].get("avg_gap_pct")),
        ("Hinsig AI recommended price", data["ai_recommendation"].get("recommended_price")),
        ("Hinsig AI action", data["ai_recommendation"].get("action")),
        ("Hinsig AI confidence", data["ai_recommendation"].get("confidence")),
    ]
    for row_index, (label, value) in enumerate(summary_rows, start=3):
        summary_sheet.cell(row_index, 1, label)
        summary_sheet.cell(row_index, 2, value)
        summary_sheet.cell(row_index, 1).font = Font(bold=True, color=DARK)
        summary_sheet.cell(row_index, 1).fill = PatternFill("solid", fgColor=SOFT)
    summary_sheet["B6"].number_format = "0.0%"
    if summary_sheet["B6"].value is not None:
        summary_sheet["B6"] = float(summary_sheet["B6"].value) / 100
    summary_sheet["B7"].number_format = '#,##0 "TL"'
    summary_sheet["B9"].number_format = "0.0%"
    if summary_sheet["B9"].value is not None:
        summary_sheet["B9"] = float(summary_sheet["B9"].value) / 100
    summary_sheet["B10"].number_format = '#,##0 "TL"'
    summary_sheet["B12"].number_format = "0%"
    summary_sheet.column_dimensions["A"].width = 31
    summary_sheet.column_dimensions["B"].width = 30

    headers, keys = _report_columns(data["report_type"])
    daily_sheet.append(headers)
    for row in data["daily_rows"]:
        daily_sheet.append([_excel_cell_value(key, row.get(key)) for key in keys])
    _style_table_header(daily_sheet, len(headers))
    daily_sheet.freeze_panes = "A2"
    daily_sheet.auto_filter.ref = daily_sheet.dimensions
    daily_sheet.column_dimensions["A"].width = 14
    for column in range(2, len(headers) + 1):
        daily_sheet.column_dimensions[get_column_letter(column)].width = 17
    for column, key in enumerate(keys, start=1):
        for row_index in range(2, daily_sheet.max_row + 1):
            if key == "date":
                daily_sheet.cell(row_index, column).number_format = "yyyy-mm-dd"
            elif key == "occupancy_pct":
                daily_sheet.cell(row_index, column).number_format = "0.0%"
            elif key in {"adr", "own_price", "market_avg", "market_min", "market_max"}:
                daily_sheet.cell(row_index, column).number_format = '#,##0 "TL"'

    advice = data["ai_recommendation"]
    ai_rows = [
        ("Recommended price", advice.get("recommended_price")),
        ("Action", advice.get("action")),
        ("Confidence", advice.get("confidence")),
        ("Summary", advice.get("summary")),
        ("Reasons", "\n".join(advice.get("reasons") or [])),
        ("Risks", "\n".join(advice.get("risks") or [])),
        ("Next steps", "\n".join(advice.get("next_steps") or [])),
    ]
    ai_sheet.append(["Hinsig AI", "Recommendation Detail"])
    _style_table_header(ai_sheet, 2)
    for label, value in ai_rows:
        ai_sheet.append([label, value])
    ai_sheet.column_dimensions["A"].width = 24
    ai_sheet.column_dimensions["B"].width = 90
    for row_index in range(2, ai_sheet.max_row + 1):
        ai_sheet.cell(row_index, 1).font = Font(bold=True, color=DARK)
        ai_sheet.cell(row_index, 2).alignment = Alignment(wrap_text=True, vertical="top")
    ai_sheet["B2"].number_format = '#,##0 "TL"'
    ai_sheet["B4"].number_format = "0%"
    if data["report_type"] not in {"executive", "ai_action"}:
        workbook.remove(ai_sheet)
    if data["report_type"] == "ai_action":
        workbook.remove(daily_sheet)

    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


def create_pdf_report(data: dict[str, Any]) -> bytes:
    output = io.BytesIO()
    font_name, bold_font_name = _register_pdf_fonts()
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "HinsigTitle",
        parent=styles["Title"],
        fontName=bold_font_name,
        fontSize=21,
        leading=25,
        textColor=colors.HexColor(f"#{DARK}"),
        alignment=TA_LEFT,
        spaceAfter=5 * mm,
    )
    heading_style = ParagraphStyle(
        "HinsigHeading",
        parent=styles["Heading2"],
        fontName=bold_font_name,
        fontSize=12,
        leading=15,
        textColor=colors.HexColor(f"#{DARK}"),
        spaceBefore=4 * mm,
        spaceAfter=2 * mm,
    )
    body_style = ParagraphStyle(
        "HinsigBody",
        parent=styles["BodyText"],
        fontName=font_name,
        fontSize=8.5,
        leading=12,
        textColor=colors.HexColor("#334155"),
    )
    document = SimpleDocTemplate(
        output,
        pagesize=landscape(A4),
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=13 * mm,
        bottomMargin=15 * mm,
        title=f"Hinsig {data['report_title']} Report",
        author="Hinsig",
    )
    story: list[Any] = [
        Paragraph(f"Hinsig {data['report_title']} Report", title_style),
        Paragraph(
            f"{data['hotel_name']} | {data['period_days']} day view | Generated {data['generated_at']}",
            body_style,
        ),
        Spacer(1, 4 * mm),
    ]

    summary = data["summary"]
    summary_table = Table(
        [
            ["Average Occupancy", "Average ADR", "Priced Days", "Average Market Gap"],
            [
                _pct(summary.get("avg_occupancy_pct")),
                _money(summary.get("avg_adr")),
                _plain(summary.get("priced_days")),
                _pct(summary.get("avg_gap_pct")),
            ],
        ],
        colWidths=[62 * mm] * 4,
    )
    summary_table.setStyle(_pdf_table_style(font_name, bold_font_name, header=True))
    story.append(summary_table)

    advice = data["ai_recommendation"]
    if data["report_type"] in {"executive", "ai_action"}:
        story.append(Paragraph("Hinsig AI Recommendation", heading_style))
        advice_table = Table(
            [
                ["Recommended Price", "Action", "Confidence"],
                [
                    _money(advice.get("recommended_price")),
                    str(advice.get("action") or "-").replace("_", " ").title(),
                    _pct(_confidence_pct(advice.get("confidence"))),
                ],
            ],
            colWidths=[82 * mm, 82 * mm, 82 * mm],
        )
        advice_table.setStyle(_pdf_table_style(font_name, bold_font_name, header=True))
        story.append(advice_table)
        if advice.get("summary"):
            story.extend([Spacer(1, 2 * mm), Paragraph(str(advice["summary"]), body_style)])
        for heading, values in (
            ("Reasons", advice.get("reasons") or []),
            ("Risks", advice.get("risks") or []),
            ("Next Steps", advice.get("next_steps") or []),
        ):
            if values:
                story.extend(
                    [
                        Paragraph(heading, heading_style),
                        Paragraph("<br/>".join(f"• {value}" for value in values), body_style),
                    ]
                )

    if data["report_type"] != "ai_action":
        story.append(Paragraph(_daily_sheet_title(data["report_type"]), heading_style))
        headers, keys = _report_columns(data["report_type"])
        table_rows = [headers]
        for row in data["daily_rows"]:
            table_rows.append([_pdf_cell_value(key, row.get(key)) for key in keys])
        column_width = 246 * mm / len(headers)
        daily_table = Table(table_rows, repeatRows=1, colWidths=[column_width] * len(headers))
        daily_table.setStyle(_pdf_table_style(font_name, bold_font_name, header=True))
        story.append(daily_table)
    document.build(story, onFirstPage=_draw_pdf_footer, onLaterPages=_draw_pdf_footer)
    return output.getvalue()


def _daily_sheet_title(report_type: str) -> str:
    return {
        "occupancy": "Occupancy & ADR",
        "market": "Market Position",
    }.get(report_type, "Daily Performance")


def _report_columns(report_type: str) -> tuple[list[str], list[str]]:
    if report_type == "occupancy":
        return (
            ["Date", "Occupancy", "OTB Rooms", "Total Rooms", "ADR"],
            ["date", "occupancy_pct", "otb", "total_rooms", "adr"],
        )
    if report_type == "market":
        return (
            ["Date", "Own Price", "Market Average", "Market Minimum", "Market Maximum"],
            ["date", "own_price", "market_avg", "market_min", "market_max"],
        )
    return (
        [
            "Date",
            "Occupancy",
            "OTB Rooms",
            "Total Rooms",
            "ADR",
            "Own Price",
            "Market Average",
            "Market Minimum",
            "Market Maximum",
        ],
        [
            "date",
            "occupancy_pct",
            "otb",
            "total_rooms",
            "adr",
            "own_price",
            "market_avg",
            "market_min",
            "market_max",
        ],
    )


def _excel_cell_value(key: str, value: Any) -> Any:
    if key == "date":
        return _excel_date(value)
    if key == "occupancy_pct":
        return _percent_value(value)
    return value


def _pdf_cell_value(key: str, value: Any) -> str:
    if key == "occupancy_pct":
        return _pct(value)
    if key in {"adr", "own_price", "market_avg", "market_min", "market_max"}:
        return _money(value)
    return _plain(value)


def _style_table_header(sheet, column_count: int) -> None:
    thin = Side(style="thin", color=LINE)
    for cell in sheet[1][:column_count]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor=DARK)
        cell.alignment = Alignment(vertical="center")
        cell.border = Border(bottom=thin)
    sheet.row_dimensions[1].height = 26


def _excel_date(value: Any) -> Any:
    try:
        return dt.date.fromisoformat(str(value))
    except (TypeError, ValueError):
        return value


def _percent_value(value: Any) -> float | None:
    return float(value) / 100 if value is not None else None


def _register_pdf_fonts() -> tuple[str, str]:
    regular_candidates = [
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ]
    bold_candidates = [
        Path("C:/Windows/Fonts/arialbd.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ]
    regular = next((path for path in regular_candidates if path.exists()), None)
    bold = next((path for path in bold_candidates if path.exists()), None)
    if regular and bold:
        pdfmetrics.registerFont(TTFont("HinsigSans", str(regular)))
        pdfmetrics.registerFont(TTFont("HinsigSansBold", str(bold)))
        return "HinsigSans", "HinsigSansBold"
    return "Helvetica", "Helvetica-Bold"


def _pdf_table_style(font_name: str, bold_font_name: str, header: bool) -> TableStyle:
    commands = [
        ("FONTNAME", (0, 0), (-1, -1), font_name),
        ("FONTSIZE", (0, 0), (-1, -1), 7.5),
        ("TEXTCOLOR", (0, 0), (-1, -1), colors.HexColor("#243244")),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor(f"#{LINE}")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f7fafc")]),
    ]
    if header:
        commands.extend(
            [
                ("FONTNAME", (0, 0), (-1, 0), bold_font_name),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(f"#{DARK}")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ]
        )
    return TableStyle(commands)


def _draw_pdf_footer(canvas, document) -> None:
    canvas.saveState()
    canvas.setFillColor(colors.HexColor("#64748b"))
    canvas.setFont("Helvetica", 7)
    canvas.drawString(14 * mm, 8 * mm, "Hinsig Revenue Intelligence")
    canvas.drawRightString(landscape(A4)[0] - 14 * mm, 8 * mm, f"Page {document.page}")
    canvas.restoreState()


def _money(value: Any) -> str:
    if value is None:
        return "-"
    return f"{float(value):,.0f} TL"


def _pct(value: Any) -> str:
    if value is None:
        return "-"
    return f"{float(value):.1f}%"


def _plain(value: Any) -> str:
    return "-" if value is None else str(value)


def _confidence_pct(value: Any) -> float | None:
    return float(value) * 100 if value is not None else None
