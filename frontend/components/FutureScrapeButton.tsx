"use client";

import { CalendarDays, CheckCircle2, Clock3, RefreshCw, XCircle } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import type { ScrapeJob } from "../lib/api";
import { authHeaders } from "../lib/client-auth";
import type { Locale } from "../lib/i18n";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "/api";

type Props = {
  initialStartDate: string;
  initialEndDate: string;
  locale: Locale;
};

function addDays(dateText: string, days: number) {
  const date = new Date(`${dateText}T00:00:00`);
  date.setDate(date.getDate() + days);
  return date.toISOString().slice(0, 10);
}

function rangeDays(startDate: string, endDate: string) {
  const start = new Date(`${startDate}T00:00:00`).getTime();
  const end = new Date(`${endDate}T00:00:00`).getTime();
  return Math.max(1, Math.min(Math.round((end - start) / 86_400_000), 30));
}

export function FutureScrapeButton({ initialStartDate, initialEndDate, locale }: Props) {
  const router = useRouter();
  const [startDate, setStartDate] = useState(initialStartDate);
  const [endDate, setEndDate] = useState(initialEndDate);
  const [job, setJob] = useState<ScrapeJob | null>(null);
  const [error, setError] = useState<string | null>(null);

  const isActive = job?.status === "queued" || job?.status === "running";
  const finished = job?.status === "success";
  const failed = job?.status === "error";
  const progress = job?.progress_pct ?? 0;
  const days = rangeDays(startDate, endDate);
  const text = locale === "tr"
    ? {
        range: "Tarih aralığı",
        start: "Başlangıç",
        end: "Bitiş",
        show: "Tarihleri Göster",
        running: "Gelecek fiyatlar çekiliyor...",
        pull: "geceyi tara",
        rangeSummary: `${startDate}–${endDate} arasındaki ${days} gece ayrı ayrı taranır.`,
        preparing: "Hazırlanıyor",
        seconds: "sn",
        result: "kayıt güncellendi",
        alerts: "uyarı oluştu",
        failed: "İşlem tamamlanamadı.",
        statusError: "Durum alınamadı",
        startError: "Başlatılamadı",
      }
    : {
        range: "Date range",
        start: "Start date",
        end: "End date",
        show: "Show Dates",
        running: "Updating future prices...",
        pull: "nights to scan",
        rangeSummary: `${days} nights from ${startDate} to ${endDate} are scanned separately.`,
        preparing: "Preparing",
        seconds: "sec",
        result: "records updated",
        alerts: "alerts created",
        failed: "Process could not be completed.",
        statusError: "Could not get status",
        startError: "Could not start",
      };

  async function fetchJob(jobId: string) {
    const res = await fetch(`${API_BASE}/dashboard/scrape/${jobId}`, {
      cache: "no-store",
      headers: authHeaders(),
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = (await res.json()) as { ok: boolean; job: ScrapeJob | null };
    if (data.job) setJob(data.job);
    return data.job;
  }

  useEffect(() => {
    if (!job?.id || !isActive) return;

    const timer = window.setInterval(async () => {
      try {
        const fresh = await fetchJob(job.id);
        if (fresh?.status === "success" || fresh?.status === "error") {
          window.clearInterval(timer);
          if (fresh.status === "success") {
            setTimeout(() => router.refresh(), 800);
          }
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : text.statusError);
        window.clearInterval(timer);
      }
    }, 2000);

    return () => window.clearInterval(timer);
  }, [job?.id, isActive, router]);

  async function runFutureScrape() {
    setError(null);
    setJob(null);
    try {
      const params = new URLSearchParams({
        days: String(days),
        start_date: startDate,
        end_date: endDate,
      });
      const res = await fetch(`${API_BASE}/dashboard/scrape/future?${params.toString()}`, {
        method: "POST",
        headers: authHeaders(),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = (await res.json()) as { job?: ScrapeJob };
      if (data.job) {
        setJob(data.job);
        await fetchJob(data.job.id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : text.startError);
    }
  }

  function updateStartDate(value: string) {
    setStartDate(value);
    if (value >= endDate) {
      setEndDate(addDays(value, 1));
    }
  }

  function showSelectedDates() {
    const params = new URLSearchParams({
      start_date: startDate,
      end_date: endDate,
    });
    router.push(`/prices?${params.toString()}`);
  }

  return (
    <div className="future-scrape">
      <div className="future-controls">
        <div className="date-range-control" aria-label={text.range}>
          <CalendarDays size={16} />
          <label>
            <span>{text.start}</span>
            <input type="date" value={startDate} onChange={(event) => updateStartDate(event.target.value)} disabled={isActive} />
          </label>
          <label>
            <span>{text.end}</span>
            <input
              type="date"
              min={addDays(startDate, 1)}
              value={endDate}
              onChange={(event) => setEndDate(event.target.value)}
              disabled={isActive}
            />
          </label>
        </div>
        <button className="button secondary" type="button" onClick={showSelectedDates} disabled={isActive}>
          {text.show}
        </button>
        <button className="button" type="button" onClick={runFutureScrape} disabled={isActive}>
          <RefreshCw size={16} className={isActive ? "spin" : ""} />
          {isActive ? text.running : `${days} ${text.pull}`}
        </button>
      </div>
      <span className="range-summary">{text.rangeSummary}</span>

      {job ? (
        <div className={`scrape-status ${failed ? "error" : ""} ${finished ? "success" : ""}`}>
          <div className="scrape-status-head">
            <span>
              {finished ? <CheckCircle2 size={16} /> : failed ? <XCircle size={16} /> : <Clock3 size={16} />}
              {job.message}
            </span>
            <strong>{job.total ? `${job.completed}/${job.total}` : job.status}</strong>
          </div>
          <div className="scrape-progress">
            <span style={{ width: `${progress}%` }} />
          </div>
          <div className="scrape-meta">
            <span>{job.current_hotel ?? text.preparing}</span>
            <span>{job.elapsed_seconds} {text.seconds}</span>
          </div>
          {finished ? (
            <div className="scrape-result">
              {job.result?.saved ?? 0} {text.result}, {job.result?.alert_count ?? 0} {text.alerts}.
            </div>
          ) : null}
          {failed ? <div className="scrape-result">{job.error ?? text.failed}</div> : null}
        </div>
      ) : null}

      {error ? <span className="status-text error">{error}</span> : null}
    </div>
  );
}
