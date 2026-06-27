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

from app.services.ai_pricing import ai_price_advice
from app.services.analysis import analysis_summary
from app.services.app_settings import get_app_settings
from app.services.occupancy import occupancy_summary


BRAND = "13877c"
DARK = "172033"
SOFT = "e8f3f1"
LINE = "d9e1e8"


def build_report_data(tenant_id: int, days: int) -> dict[str, Any]:
    period = max(7, min(int(days or 30), 90))
    settings = get_app_settings(tenant_id)
    occupancy = occupancy_summary(tenant_id, period)
    analysis = analysis_summary(tenant_id, period)
    ai_result = ai_price_advice(tenant_id)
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
    daily_sheet = workbook.create_sheet("Daily Performance")
    ai_sheet = workbook.create_sheet("AI Insight")

    summary_sheet.merge_cells("A1:D1")
    summary_sheet["A1"] = "Hinsig Revenue Performance Report"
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

    headers = [
        "Date",
        "Occupancy",
        "OTB Rooms",
        "Total Rooms",
        "ADR",
        "Own Price",
        "Market Average",
        "Market Minimum",
        "Market Maximum",
    ]
    daily_sheet.append(headers)
    for row in data["daily_rows"]:
        daily_sheet.append(
            [
                _excel_date(row.get("date")),
                _percent_value(row.get("occupancy_pct")),
                row.get("otb"),
                row.get("total_rooms"),
                row.get("adr"),
                row.get("own_price"),
                row.get("market_avg"),
                row.get("market_min"),
                row.get("market_max"),
            ]
        )
    _style_table_header(daily_sheet, len(headers))
    daily_sheet.freeze_panes = "A2"
    daily_sheet.auto_filter.ref = daily_sheet.dimensions
    daily_sheet.column_dimensions["A"].width = 14
    for column in range(2, len(headers) + 1):
        daily_sheet.column_dimensions[get_column_letter(column)].width = 17
    for row_index in range(2, daily_sheet.max_row + 1):
        daily_sheet.cell(row_index, 1).number_format = "yyyy-mm-dd"
        daily_sheet.cell(row_index, 2).number_format = "0.0%"
        for column in range(5, 10):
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
        title="Hinsig Revenue Performance Report",
        author="Hinsig",
    )
    story: list[Any] = [
        Paragraph("Hinsig Revenue Performance Report", title_style),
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
    story.extend([summary_table, Paragraph("Hinsig AI Recommendation", heading_style)])

    advice = data["ai_recommendation"]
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

    story.append(Paragraph("Daily Performance", heading_style))
    table_rows: list[list[Any]] = [
        ["Date", "Occupancy", "OTB", "Rooms", "ADR", "Own Price", "Market Avg", "Market Min", "Market Max"]
    ]
    for row in data["daily_rows"]:
        table_rows.append(
            [
                row.get("date") or "-",
                _pct(row.get("occupancy_pct")),
                _plain(row.get("otb")),
                _plain(row.get("total_rooms")),
                _money(row.get("adr")),
                _money(row.get("own_price")),
                _money(row.get("market_avg")),
                _money(row.get("market_min")),
                _money(row.get("market_max")),
            ]
        )
    daily_table = Table(
        table_rows,
        repeatRows=1,
        colWidths=[29 * mm, 25 * mm, 19 * mm, 20 * mm, 28 * mm, 31 * mm, 31 * mm, 31 * mm, 31 * mm],
    )
    daily_table.setStyle(_pdf_table_style(font_name, bold_font_name, header=True))
    story.append(daily_table)
    document.build(story, onFirstPage=_draw_pdf_footer, onLaterPages=_draw_pdf_footer)
    return output.getvalue()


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
