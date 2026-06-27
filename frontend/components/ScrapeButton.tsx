"use client";

import { CheckCircle2, Clock3, RefreshCw, XCircle } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import type { ScrapeJob } from "../lib/api";
import { authHeaders } from "../lib/client-auth";
import type { Locale } from "../lib/i18n";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "/api";

export function ScrapeButton({ locale }: { locale: Locale }) {
  const router = useRouter();
  const [status, setStatus] = useState<"idle" | "running" | "done" | "error">("idle");
  const [job, setJob] = useState<ScrapeJob | null>(null);

  useEffect(() => {
    async function loadLatestJob() {
      try {
        const res = await fetch(`${API_BASE}/dashboard/scrape/latest`, {
          cache: "no-store",
          headers: authHeaders(),
        });
        if (!res.ok) return;
        const data = (await res.json()) as { ok: boolean; job: ScrapeJob | null };
        if (!data.job) return;
        setJob(data.job);
        if (data.job.status === "queued" || data.job.status === "running") {
          setStatus("running");
        }
        if (data.job.status === "success") setStatus("done");
        if (data.job.status === "error") setStatus("error");
      } catch {
        // Latest job is optional; the button can still start a new run.
      }
    }

    loadLatestJob();
  }, []);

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
    if (!job?.id || (job.status !== "queued" && job.status !== "running")) return;

    const timer = window.setInterval(async () => {
      try {
        const fresh = await fetchJob(job.id);
        if (fresh?.status === "success") {
          setStatus("done");
          window.clearInterval(timer);
          setTimeout(() => router.refresh(), 800);
        }
        if (fresh?.status === "error") {
          setStatus("error");
          window.clearInterval(timer);
        }
      } catch {
        setStatus("error");
        window.clearInterval(timer);
      }
    }, 2000);

    return () => window.clearInterval(timer);
  }, [job?.id, job?.status, router]);

  async function runScrape() {
    setStatus("running");
    setJob(null);
    try {
      const res = await fetch(`${API_BASE}/dashboard/scrape`, {
        method: "POST",
        headers: authHeaders(),
      });

      if (!res.ok) {
        throw new Error(`HTTP ${res.status}`);
      }

      const data = (await res.json()) as { job?: ScrapeJob };
      if (data.job) {
        setJob(data.job);
        await fetchJob(data.job.id);
      }
    } catch {
      setStatus("error");
    }
  }

  const isActive = job?.status === "queued" || job?.status === "running";
  const progress = job?.progress_pct ?? 0;
  const finished = job?.status === "success";
  const failed = job?.status === "error";

  const text = locale === "tr"
    ? {
        idle: "Fiyatları Çek",
        running: "Fiyatlar çekiliyor...",
        preparing: "Hazırlanıyor",
        seconds: "sn",
        result: "kayıt güncellendi",
        alerts: "uyarı oluştu",
        failed: "İşlem tamamlanamadı.",
        startFailed: "Başlatılamadı.",
      }
    : {
        idle: "Update Prices",
        running: "Updating prices...",
        preparing: "Preparing",
        seconds: "sec",
        result: "records updated",
        alerts: "alerts created",
        failed: "Process could not be completed.",
        startFailed: "Could not start.",
      };

  return (
    <div className="action-stack">
      <button className="button" type="button" onClick={runScrape} disabled={isActive}>
        <RefreshCw size={16} className={isActive ? "spin" : ""} />
        {isActive ? text.running : text.idle}
      </button>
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
      {status === "error" && !job ? <span className="status-text error">{text.startFailed}</span> : null}
    </div>
  );
}
