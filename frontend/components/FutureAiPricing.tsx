"use client";

import {
  AlertTriangle,
  BarChart3,
  CalendarDays,
  CheckCircle2,
  Clock3,
  ExternalLink,
  Loader2,
  RefreshCw,
  Sparkles,
  XCircle,
} from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import type { AiAdvice, AiPriceAdviceResponse, ScrapeJob } from "../lib/api";
import { authHeaders } from "../lib/client-auth";
import { readJsonResponse } from "../lib/http";
import type { Locale } from "../lib/i18n";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "/api";

type PriceRow = {
  hotel_name: string;
  is_own: boolean;
  quality_score?: number | null;
  prices: Record<string, { price?: number | null; avail?: string; status?: string }>;
};

type FutureAdviceResponse = AiPriceAdviceResponse & {
  context?: {
    tool_results?: {
      market_snapshot?: {
        own_price?: number | null;
        market_avg?: number | null;
        quality_adjusted_benchmark?: number | null;
        comp_count?: number;
        sold_out_count?: number;
      };
      occupancy_snapshot?: {
        occupancy_pct?: number | null;
        adr?: number | null;
        pickup_1d?: number;
        pickup_7d?: number;
      };
      compset_today?: Array<{
        hotel_name: string;
        is_own: boolean;
        price?: number | null;
        availability?: string;
        quality_score?: number | null;
      }>;
    };
  };
};

function localIso(date: Date) {
  const adjusted = new Date(date.getTime() - date.getTimezoneOffset() * 60_000);
  return adjusted.toISOString().slice(0, 10);
}

function addDays(dateText: string, days: number) {
  if (!dateText) return "";
  const date = new Date(`${dateText}T00:00:00`);
  if (Number.isNaN(date.getTime())) return "";
  date.setDate(date.getDate() + days);
  return localIso(date);
}

function defaultDate() {
  const date = new Date();
  date.setDate(date.getDate() + 1);
  return localIso(date);
}

function money(value?: number | null) {
  if (value === null || value === undefined) return "-";
  return `${Math.round(value).toLocaleString("en-US")} TL`;
}

function actionLabel(action: AiAdvice["action"] | undefined, tr: boolean) {
  if (action === "increase") return tr ? "Fiyatı artır" : "Increase price";
  if (action === "decrease") return tr ? "Fiyatı düşür" : "Decrease price";
  if (action === "wait_for_data") return tr ? "Veri bekle" : "Wait for data";
  return tr ? "Fiyatı koru" : "Hold price";
}

function availabilityLabel(value: string | undefined, tr: boolean) {
  if (value === "available") return tr ? "Müsait" : "Available";
  if (value === "low") return tr ? "Son odalar" : "Low availability";
  if (value === "sold_out") return tr ? "Dolu" : "Sold out";
  if (value === "error") return tr ? "Veri alınamadı" : "Unavailable";
  return value ?? "-";
}

export function FutureAiPricing({ locale }: { locale: Locale }) {
  const tr = locale === "tr";
  const [date, setDate] = useState(defaultDate);
  const [checking, setChecking] = useState(false);
  const [scraping, setScraping] = useState(false);
  const [hasData, setHasData] = useState<boolean | null>(null);
  const [pricedCompetitors, setPricedCompetitors] = useState(0);
  const [adviceResponse, setAdviceResponse] = useState<FutureAdviceResponse | null>(null);
  const [job, setJob] = useState<ScrapeJob | null>(null);
  const [error, setError] = useState<string | null>(null);

  const endDate = addDays(date, 1);
  const validDate = Boolean(date && endDate);
  const pricesHref = validDate ? `/prices?start_date=${date}&end_date=${endDate}` : "/prices";
  const activeJob = job?.status === "queued" || job?.status === "running";

  async function checkMarketData(targetDate: string) {
    const params = new URLSearchParams({
      start_date: targetDate,
      end_date: addDays(targetDate, 1),
      days: "1",
    });
    const response = await fetch(`${API_BASE}/dashboard/prices?${params.toString()}`, {
      cache: "no-store",
      headers: authHeaders(),
    });
    const data = await readJsonResponse<{ items?: PriceRow[] }>(response);
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const competitorCount = (data.items ?? []).filter((row) => {
      const entry = row.prices?.[targetDate];
      return !row.is_own && entry?.price;
    }).length;
    setPricedCompetitors(competitorCount);
    setHasData(competitorCount > 0);
    return competitorCount > 0;
  }

  async function loadAdvice(targetDate: string) {
    const params = new URLSearchParams({ language: locale, date_of_stay: targetDate });
    const response = await fetch(`${API_BASE}/ai/price-advice?${params.toString()}`, {
      cache: "no-store",
      headers: authHeaders(),
    });
    const data = await readJsonResponse<FutureAdviceResponse>(response);
    if (!response.ok) throw new Error(data.error ?? `HTTP ${response.status}`);
    setAdviceResponse(data);
  }

  async function analyzeDate() {
    if (!validDate) return;
    setChecking(true);
    setError(null);
    setAdviceResponse(null);
    setJob(null);
    try {
      const available = await checkMarketData(date);
      if (available) await loadAdvice(date);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : tr ? "Tarih kontrol edilemedi." : "The date could not be checked.");
    } finally {
      setChecking(false);
    }
  }

  async function waitForJob(jobId: string) {
    for (;;) {
      await new Promise((resolve) => window.setTimeout(resolve, 2000));
      const response = await fetch(`${API_BASE}/dashboard/scrape/${jobId}`, {
        cache: "no-store",
        headers: authHeaders(),
      });
      const data = await readJsonResponse<{ job?: ScrapeJob }>(response);
      if (!response.ok || !data.job) throw new Error(`HTTP ${response.status}`);
      setJob(data.job);
      if (data.job.status === "success") return data.job;
      if (data.job.status === "error") throw new Error(data.job.error ?? data.job.message);
    }
  }

  async function scrapeDate() {
    if (!validDate) return;
    setScraping(true);
    setError(null);
    setAdviceResponse(null);
    try {
      const params = new URLSearchParams({ date_of_stay: date });
      const response = await fetch(`${API_BASE}/dashboard/scrape?${params.toString()}`, {
        method: "POST",
        headers: authHeaders(),
      });
      const data = await readJsonResponse<{ job?: ScrapeJob }>(response);
      if (!response.ok || !data.job) throw new Error(`HTTP ${response.status}`);
      setJob(data.job);
      await waitForJob(data.job.id);
      const available = await checkMarketData(date);
      if (available) await loadAdvice(date);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : tr ? "Fiyatlar çekilemedi." : "Prices could not be fetched.");
    } finally {
      setScraping(false);
    }
  }

  function changeDate(value: string) {
    setDate(value);
    setHasData(null);
    setPricedCompetitors(0);
    setAdviceResponse(null);
    setJob(null);
    setError(null);
  }

  const advice = adviceResponse?.advice;
  const tools = adviceResponse?.context?.tool_results;
  const market = tools?.market_snapshot;
  const occupancy = tools?.occupancy_snapshot;
  const hotels = tools?.compset_today ?? [];

  return (
    <div className="future-ai-layout">
      <section className="panel future-ai-picker">
        <div className="panel-head">
          <div>
            <h2><CalendarDays size={19} /> {tr ? "Gelecek Tarih Analizi" : "Future Date Analysis"}</h2>
            <p>
              {tr
                ? "Bir konaklama tarihi seçin. Hinsig AI o geceye ait rakip fiyatı, doluluk ve pickup verisini inceler."
                : "Choose a stay date. Hinsig AI reviews competitor rates, occupancy and pickup for that night."}
            </p>
          </div>
        </div>
        <div className="future-ai-controls">
          <label>
            <span>{tr ? "Konaklama tarihi" : "Stay date"}</span>
            <input type="date" min={localIso(new Date())} value={date} onChange={(event) => changeDate(event.target.value)} />
          </label>
          <button className="button" type="button" onClick={analyzeDate} disabled={!validDate || checking || scraping}>
            {checking ? <Loader2 size={17} className="spin" /> : <Sparkles size={17} />}
            {checking ? (tr ? "Veriler kontrol ediliyor" : "Checking data") : (tr ? "Tarihi analiz et" : "Analyze date")}
          </button>
          <Link className="button secondary" href={pricesHref}>
            <BarChart3 size={17} />
            {tr ? "Fiyat matrisini aç" : "Open price matrix"}
          </Link>
        </div>
      </section>

      {hasData === false && !scraping ? (
        <section className="panel future-ai-empty">
          <AlertTriangle size={28} />
          <div>
            <h2>{tr ? "Bu tarih için fiyat verisi yok" : "No price data for this date"}</h2>
            <p>
              {tr
                ? "Öneri üretebilmek için önce seçili rakiplerin bu geceye ait fiyatlarını çekin."
                : "Fetch competitor prices for this night before generating a recommendation."}
            </p>
          </div>
          <button className="button" type="button" onClick={scrapeDate}>
            <RefreshCw size={17} />
            {tr ? `${date} fiyatlarını çek` : `Fetch prices for ${date}`}
          </button>
        </section>
      ) : null}

      {job ? (
        <section className={`scrape-status future-ai-job ${job.status === "error" ? "error" : ""} ${job.status === "success" ? "success" : ""}`}>
          <div className="scrape-status-head">
            <span>
              {job.status === "success" ? <CheckCircle2 size={17} /> : job.status === "error" ? <XCircle size={17} /> : <Clock3 size={17} />}
              {job.message}
            </span>
            <strong>{job.total ? `${job.completed}/${job.total}` : job.status}</strong>
          </div>
          <div className="scrape-progress"><span style={{ width: `${job.progress_pct ?? 0}%` }} /></div>
          <div className="scrape-meta">
            <span>{job.current_hotel ?? (tr ? "Hazırlanıyor" : "Preparing")}</span>
            <span>{job.elapsed_seconds} sn</span>
          </div>
        </section>
      ) : null}

      {advice ? (
        <>
          <section className={`panel future-ai-result ${advice.action}`}>
            <div>
              <span className="eyebrow">Hinsig AI · {date}</span>
              <h2>{advice.title}</h2>
              <p>{advice.summary}</p>
            </div>
            <div className="future-ai-price">
              <span>{tr ? "Önerilen fiyat" : "Recommended price"}</span>
              <strong>{money(advice.recommended_price)}</strong>
              <em>{actionLabel(advice.action, tr)} · {Math.round(advice.confidence * 100)}%</em>
            </div>
          </section>

          <section className="metric-grid future-ai-metrics">
            <div className="metric-card">
              <span>{tr ? "Piyasa ortalaması" : "Market average"}</span>
              <strong>{money(market?.market_avg)}</strong>
              <small>{pricedCompetitors} {tr ? "fiyatlı rakip" : "priced competitors"}</small>
            </div>
            <div className="metric-card accent-blue">
              <span>{tr ? "Kalite emsali" : "Quality benchmark"}</span>
              <strong>{money(market?.quality_adjusted_benchmark)}</strong>
              <small>{tr ? "Otel puanlarına göre" : "Adjusted by hotel scores"}</small>
            </div>
            <div className="metric-card accent-amber">
              <span>{tr ? "Doluluk" : "Occupancy"}</span>
              <strong>{occupancy?.occupancy_pct === null || occupancy?.occupancy_pct === undefined ? "-" : `%${Math.round(occupancy.occupancy_pct)}`}</strong>
              <small>Pickup 7d: {occupancy?.pickup_7d ?? 0}</small>
            </div>
            <div className="metric-card accent-red">
              <span>{tr ? "Dolu rakip" : "Sold-out competitors"}</span>
              <strong>{market?.sold_out_count ?? 0}</strong>
              <small>{market?.comp_count ?? 0} {tr ? "fiyatlı rakip içinde" : "priced competitors"}</small>
            </div>
          </section>

          <section className="two-col future-ai-detail">
            <div className="panel">
              <div className="panel-head compact"><h2>{tr ? "Gerekçeler" : "Reasons"}</h2></div>
              {advice.reasons.map((reason) => <div className="signal-row" key={reason}>{reason}</div>)}
            </div>
            <div className="panel">
              <div className="panel-head compact"><h2>{tr ? "Riskler ve aksiyonlar" : "Risks and actions"}</h2></div>
              {[...advice.risks, ...advice.next_steps].map((item) => <div className="signal-row" key={item}>{item}</div>)}
            </div>
          </section>

          <section className="panel table-wrap">
            <div className="panel-head compact">
              <h2>{tr ? "Analizde kullanılan otel fiyatları" : "Hotel rates used in analysis"}</h2>
              <Link href={pricesHref}>{tr ? "Tümünü gör" : "View all"} <ExternalLink size={14} /></Link>
            </div>
            <table className="table">
              <thead><tr><th>{tr ? "Otel" : "Hotel"}</th><th>{tr ? "Kalite" : "Quality"}</th><th>{tr ? "Fiyat" : "Price"}</th><th>{tr ? "Durum" : "Status"}</th></tr></thead>
              <tbody>
                {hotels.map((hotel) => (
                  <tr key={hotel.hotel_name} className={hotel.is_own ? "owner-row" : ""}>
                    <td>{hotel.hotel_name}</td>
                    <td>{hotel.quality_score ?? "-"}</td>
                    <td>{money(hotel.price)}</td>
                    <td><span className={`availability ${hotel.availability ?? ""}`}>{availabilityLabel(hotel.availability, tr)}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        </>
      ) : null}

      {activeJob || scraping ? (
        <div className="future-ai-loading"><Loader2 size={18} className="spin" /> {tr ? "Seçili tarih için fiyatlar çekiliyor..." : "Fetching prices for the selected date..."}</div>
      ) : null}
      {hasData === true && !advice && checking ? (
        <div className="future-ai-loading"><Loader2 size={18} className="spin" /> {tr ? "Hinsig AI öneriyi hazırlıyor..." : "Hinsig AI is preparing the recommendation..."}</div>
      ) : null}
      {error ? <div className="save-message error">{error}</div> : null}
    </div>
  );
}
