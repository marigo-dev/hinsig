"use client";

import { Download, FileSpreadsheet, FileText, Loader2, Printer } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { authHeaders } from "../lib/client-auth";
import type { Locale } from "../lib/i18n";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "/api";

export function ReportExportPanel({ locale, initialDays }: { locale: Locale; initialDays: number }) {
  const router = useRouter();
  const tr = locale === "tr";
  const [days, setDays] = useState(initialDays);
  const [loading, setLoading] = useState<"pdf" | "xlsx" | null>(null);
  const [error, setError] = useState<string | null>(null);

  function changePeriod(value: number) {
    setDays(value);
    router.push(`/reports?days=${value}`);
  }

  async function download(format: "pdf" | "xlsx") {
    setLoading(format);
    setError(null);
    try {
      const response = await fetch(`${API_BASE}/reports/export?format=${format}&days=${days}`, {
        headers: authHeaders(),
      });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const blob = await response.blob();
      const disposition = response.headers.get("Content-Disposition") ?? "";
      const filename = disposition.match(/filename="([^"]+)"/)?.[1] ?? `hinsig-report.${format}`;
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = filename;
      anchor.click();
      URL.revokeObjectURL(url);
    } catch {
      setError(tr ? "Rapor oluşturulamadı." : "The report could not be generated.");
    } finally {
      setLoading(null);
    }
  }

  return (
    <div className="report-export-panel no-print">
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
        <button className="button secondary" type="button" onClick={() => download("xlsx")} disabled={loading !== null}>
          {loading === "xlsx" ? <Loader2 size={17} className="spin" /> : <FileSpreadsheet size={17} />}
          Excel
        </button>
        <button className="button" type="button" onClick={() => download("pdf")} disabled={loading !== null}>
          {loading === "pdf" ? <Loader2 size={17} className="spin" /> : <FileText size={17} />}
          PDF
        </button>
        <button className="icon-button report-print" type="button" onClick={() => window.print()} title={tr ? "Yazdır" : "Print"}>
          <Printer size={18} />
        </button>
      </div>
      {error ? <span className="status-text error">{error}</span> : null}
      {loading ? (
        <span className="status-text">
          <Download size={14} /> {tr ? "Rapor hazırlanıyor..." : "Preparing report..."}
        </span>
      ) : null}
    </div>
  );
}
