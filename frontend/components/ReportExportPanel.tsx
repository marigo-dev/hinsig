"use client";

import { FileSpreadsheet, FileText, Printer } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import type { Locale } from "../lib/i18n";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "/api";
type ReportType = "executive" | "occupancy" | "market" | "ai_action";

const REPORT_OPTIONS: Array<{ value: ReportType; en: string; tr: string; enCopy: string; trCopy: string }> = [
  {
    value: "executive",
    en: "Executive Summary",
    tr: "Yönetici Özeti",
    enCopy: "Core KPIs, market position and the current AI recommendation.",
    trCopy: "Temel KPI'lar, piyasa konumu ve güncel AI önerisi.",
  },
  {
    value: "occupancy",
    en: "Occupancy & ADR",
    tr: "Doluluk ve ADR",
    enCopy: "Daily occupancy, OTB rooms, capacity and ADR.",
    trCopy: "Günlük doluluk, OTB oda, kapasite ve ADR.",
  },
  {
    value: "market",
    en: "Market Position",
    tr: "Piyasa Konumu",
    enCopy: "Own rate versus market average, minimum and maximum.",
    trCopy: "Kendi fiyatımız ile piyasa ortalama, minimum ve maksimumu.",
  },
  {
    value: "ai_action",
    en: "AI Action Plan",
    tr: "AI Aksiyon Planı",
    enCopy: "Recommended price, reasons, risks and next steps.",
    trCopy: "Önerilen fiyat, gerekçeler, riskler ve sonraki adımlar.",
  },
];

export function ReportExportPanel({
  locale,
  initialDays,
  initialType,
}: {
  locale: Locale;
  initialDays: number;
  initialType: ReportType;
}) {
  const router = useRouter();
  const tr = locale === "tr";
  const [days, setDays] = useState(initialDays);
  const [reportType, setReportType] = useState<ReportType>(initialType);

  function changePeriod(value: number) {
    setDays(value);
    router.push(`/reports?days=${value}&type=${reportType}`);
  }

  function changeType(value: ReportType) {
    setReportType(value);
    router.push(`/reports?days=${days}&type=${value}`);
  }

  function exportUrl(format: "pdf" | "xlsx") {
    return `${API_BASE}/reports/export?format=${format}&days=${days}&report_type=${reportType}`;
  }

  return (
    <div className="report-export-panel no-print">
      <label className="report-period report-type">
        <span>{tr ? "Rapor türü" : "Report type"}</span>
        <select value={reportType} onChange={(event) => changeType(event.target.value as ReportType)}>
          {REPORT_OPTIONS.map((option) => (
            <option key={option.value} value={option.value}>
              {tr ? option.tr : option.en}
            </option>
          ))}
        </select>
        <small>
          {tr
            ? REPORT_OPTIONS.find((option) => option.value === reportType)?.trCopy
            : REPORT_OPTIONS.find((option) => option.value === reportType)?.enCopy}
        </small>
      </label>
      <label className="report-period">
        <span>{tr ? "Rapor dönemi" : "Report period"}</span>
        <select value={days} onChange={(event) => changePeriod(Number(event.target.value))}>
          <option value={14}>{tr ? "14 gün" : "14 days"}</option>
          <option value={30}>{tr ? "30 gün" : "30 days"}</option>
          <option value={60}>{tr ? "60 gün" : "60 days"}</option>
          <option value={90}>{tr ? "90 gün" : "90 days"}</option>
        </select>
      </label>
      <div className="report-actions">
        <a className="button secondary" href={exportUrl("xlsx")} download>
          <FileSpreadsheet size={17} />
          Excel
        </a>
        <a className="button" href={exportUrl("pdf")} download>
          <FileText size={17} />
          PDF
        </a>
        <button
          className="icon-button report-print"
          type="button"
          onClick={() => window.print()}
          title={tr ? "Yazdır" : "Print"}
        >
          <Printer size={18} />
        </button>
      </div>
    </div>
  );
}
