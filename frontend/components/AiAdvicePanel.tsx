"use client";

import {
  AlertTriangle,
  BarChart3,
  BedDouble,
  Brain,
  CheckCircle2,
  History,
  Loader2,
  SlidersHorizontal,
  TrendingDown,
  TrendingUp,
} from "lucide-react";
import { useEffect, useState } from "react";
import type { AiAdvice, AiPriceAdviceResponse, Dashboard } from "../lib/api";
import { authHeaders } from "../lib/client-auth";
import { readJsonResponse } from "../lib/http";
import type { Locale } from "../lib/i18n";
import { AiQuestionBox } from "./AiQuestionBox";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "/api";

function money(value?: number | null) {
  if (!value) return "-";
  return `${Math.round(value).toLocaleString("tr-TR")} TL`;
}

function labels(locale: Locale) {
  return locale === "tr"
    ? {
        increase: "Fiyatı artır",
        decrease: "Fiyatı düşür",
        wait: "Veri bekle",
        hold: "Koru",
        loadingTitle: "Hinsig AI fiyat tavsiyesi hazırlıyor",
        loadingBody: "Fiyat, doluluk, ADR ve piyasa verileri inceleniyor.",
        failed: "AI tavsiyesi alınamadı",
        noResponse: "Hinsig AI yanıt vermedi.",
        calculating: "Hesaplanıyor",
        aiPrice: "AI fiyat",
        aiAdvice: "AI Öneri",
        hinsigWorking: "Hinsig AI çalışıyor",
        currentPrice: "Mevcut Fiyat",
        lastSeen: "Trivago son görünen",
        aiConfidence: "AI Güven",
        waiting: "Bekleniyor",
        reasons: "Gerekçeler",
        reasonEmpty: "Gerekçe bekleniyor.",
        risks: "Riskler",
        riskEmpty: "Belirgin risk yok.",
        next: "Sonraki Adım",
        nextEmpty: "Ek aksiyon yok.",
        methodTitle: "Tavsiye neye göre hesaplanıyor?",
        methodCopy: "Hinsig AI yalnızca sistemde kayıtlı operasyon ve piyasa verilerini kullanır.",
        marketData: "Rakip piyasası",
        occupancyData: "Doluluk ve ADR",
        historyData: "Fiyat geçmişi",
        targetsData: "Otel hedefleri",
        historyValue: "14 günlük trend ve 60 günlük oynaklık",
        missingPms: "PMS verisi bekleniyor",
        hinsigRules: "Hinsig AI güvenli modu",
      }
    : {
        increase: "Increase price",
        decrease: "Decrease price",
        wait: "Wait for data",
        hold: "Hold",
        loadingTitle: "Hinsig AI is preparing a price recommendation",
        loadingBody: "Price, occupancy, ADR and market data are being reviewed.",
        failed: "AI recommendation is not available",
        noResponse: "Hinsig AI did not respond.",
        calculating: "Calculating",
        aiPrice: "AI price",
        aiAdvice: "AI Advice",
        hinsigWorking: "Hinsig AI is working",
        currentPrice: "Current Price",
        lastSeen: "Last seen on Trivago",
        aiConfidence: "AI Confidence",
        waiting: "Waiting",
        reasons: "Reasons",
        reasonEmpty: "Waiting for reasons.",
        risks: "Risks",
        riskEmpty: "No clear risk.",
        next: "Next Step",
        nextEmpty: "No extra action.",
        methodTitle: "What is the recommendation based on?",
        methodCopy: "Hinsig AI uses only the operational and market data stored in the system.",
        marketData: "Competitor market",
        occupancyData: "Occupancy and ADR",
        historyData: "Price history",
        targetsData: "Hotel targets",
        historyValue: "14-day trend and 60-day volatility",
        missingPms: "Waiting for PMS data",
        hinsigRules: "Hinsig AI safe mode",
      };
}

function ActionIcon({ action }: { action?: string }) {
  if (action === "increase") return <TrendingUp size={20} />;
  if (action === "decrease") return <TrendingDown size={20} />;
  if (action === "wait_for_data") return <AlertTriangle size={20} />;
  return <CheckCircle2 size={20} />;
}

function actionLabel(action: string | undefined, t: ReturnType<typeof labels>) {
  if (action === "increase") return t.increase;
  if (action === "decrease") return t.decrease;
  if (action === "wait_for_data") return t.wait;
  return t.hold;
}

function fallbackAdvice(dashboard: Dashboard, locale: Locale): AiAdvice {
  const recommendation = dashboard.recommendation;
  const current = recommendation?.current_price ?? dashboard.stats.own_price;
  const recommended = recommendation?.recommended_price;
  let action: AiAdvice["action"] = "hold";
  if (current && recommended && recommended > current * 1.05) action = "increase";
  if (current && recommended && recommended < current * 0.95) action = "decrease";
  if (!recommended) action = "wait_for_data";

  return {
    recommended_price: recommended,
    action,
    confidence: Math.min(recommendation?.confidence ?? 0.5, 0.65),
    title: locale === "tr" ? "Hinsig AI fiyat tavsiyesi" : "Hinsig AI price recommendation",
    summary:
      locale === "tr"
        ? "Tavsiye güncel otel, doluluk ve kaliteye göre düzeltilmiş piyasa verileriyle oluşturuldu."
        : "The recommendation uses current hotel, occupancy and quality-adjusted market data.",
    reasons: (recommendation?.factors ?? []).map(([reason]) => reason).slice(0, 4),
    risks: (recommendation?.warnings ?? []).slice(0, 3),
    next_steps: [
      locale === "tr"
        ? "Fiyatı yayınlamadan önce güncel doluluk ve rakip fiyatlarını kontrol edin."
        : "Review current occupancy and competitor prices before publishing.",
    ],
  };
}

function AdviceList({ title, items, empty }: { title: string; items?: string[]; empty: string }) {
  return (
    <div className="panel">
      <div className="panel-head compact">
        <h2>{title}</h2>
      </div>
      {(items ?? []).map((item) => (
        <div className="signal-row" key={item}>
          {item}
        </div>
      ))}
      {!items?.length && <p className="muted">{empty}</p>}
    </div>
  );
}

export function AiAdvicePanel({ dashboard, locale }: { dashboard: Dashboard; locale: Locale }) {
  const t = labels(locale);
  const [response, setResponse] = useState<AiPriceAdviceResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;

    async function loadAdvice() {
      setLoading(true);
      setError(null);
      try {
        const res = await fetch(`${API_BASE}/ai/price-advice?language=${locale}`, { cache: "no-store", headers: authHeaders() });
        const data = await readJsonResponse<AiPriceAdviceResponse>(res);
        if (!res.ok) throw new Error(data.error ?? `API error ${res.status}`);
        if (!cancelled) setResponse(data);
      } catch (exc) {
        if (!cancelled) setError(exc instanceof Error ? exc.message : t.failed);
      } finally {
        if (!cancelled) setLoading(false);
      }
    }

    loadAdvice();
    return () => {
      cancelled = true;
    };
  }, [locale]);

  const advice: AiAdvice = response?.advice ?? dashboard.ai_recommendation ?? fallbackAdvice(dashboard, locale);
  const occupancy = dashboard.occupancy;
  const marketBasis = locale === "tr"
    ? `${dashboard.stats.comp_count ?? 0} rakip fiyatı, ${dashboard.stats.sold_out_count ?? 0} dolu otel`
    : `${dashboard.stats.comp_count ?? 0} competitor prices, ${dashboard.stats.sold_out_count ?? 0} sold-out hotels`;
  const marketAverageBasis = locale === "tr"
    ? `${dashboard.stats.comp_count ?? 0} rakip · Ham ortalama ${money(dashboard.stats.market_avg)}`
    : `${dashboard.stats.comp_count ?? 0} competitors · Raw average ${money(dashboard.stats.market_avg)}`;
  const qualityBasis = locale === "tr"
    ? `Kalite emsali ${money(dashboard.stats.quality_adjusted_benchmark)}. Rakip fiyatları otel puanı farkına göre Ibis Styles seviyesine çevrilir; bu önerilen fiyat değildir.`
    : `Quality benchmark ${money(dashboard.stats.quality_adjusted_benchmark)}. Competitor rates are converted to the Ibis Styles level using hotel scores; this is not the recommended price.`;
  const occupancyBasis = occupancy?.occupancy_pct !== null && occupancy?.occupancy_pct !== undefined
    ? `%${Math.round(occupancy.occupancy_pct)} · ADR ${money(occupancy.adr)}`
    : t.missingPms;
  const targetBasis = locale === "tr"
    ? `Hedef %${dashboard.settings?.target_occupancy_pct ?? "-"} · Taban ${money(dashboard.settings?.base_price)}`
    : `Target ${dashboard.settings?.target_occupancy_pct ?? "-"}% · Base ${money(dashboard.settings?.base_price)}`;

  return (
    <>
      <section className={`panel ai-hero ${advice?.action ?? "hold"}`}>
        <div className="ai-hero-icon">
          {loading ? <Loader2 size={30} className="spin" /> : <Brain size={30} />}
        </div>
        <div>
          <div className="eyebrow">Hinsig AI</div>
          <h2>{loading ? t.loadingTitle : advice.title}</h2>
          <p>
            {loading
              ? t.loadingBody
              : advice.summary || error || response?.error || t.noResponse}
          </p>
        </div>
        <div className="ai-price-box">
          <span>{t.aiPrice}</span>
          <strong>{loading ? "..." : money(advice.recommended_price)}</strong>
          <em>{loading ? t.calculating : actionLabel(advice.action, t)}</em>
        </div>
      </section>

      <section className="metric-grid ai-metrics section">
        <div className="metric-card">
          <div className="metric-top">
            <span>{t.aiAdvice}</span>
            {loading ? <Loader2 size={20} className="spin" /> : <ActionIcon action={advice.action} />}
          </div>
          <div className="metric-value">{loading ? "..." : money(advice.recommended_price)}</div>
          <div className="metric-note">{loading ? t.hinsigWorking : actionLabel(advice.action, t)}</div>
        </div>
        <div className="metric-card accent-amber">
          <div className="metric-label">{t.currentPrice}</div>
          <div className="metric-value">{money(dashboard.stats.own_price)}</div>
          <div className="metric-note">{t.lastSeen}</div>
        </div>
        <div className="metric-card accent-red">
          <div className="metric-label">{t.aiConfidence}</div>
          <div className="metric-value">{loading ? "-" : `${Math.round(advice.confidence * 100)}%`}</div>
          <div className="metric-note">{response?.source === "ollama" ? "Hinsig AI" : t.hinsigRules}</div>
        </div>
      </section>

      <section className="panel section ai-basis">
        <div className="panel-head">
          <div>
            <h2><Brain size={18} /> {t.methodTitle}</h2>
            <p>{t.methodCopy}</p>
          </div>
        </div>
        <div className="ai-basis-grid">
          <div className="ai-basis-item">
            <BarChart3 size={19} />
            <span>{t.marketData}</span>
            <strong>{marketAverageBasis}</strong>
            <small>{qualityBasis}</small>
          </div>
          <div className="ai-basis-item">
            <BedDouble size={19} />
            <span>{t.occupancyData}</span>
            <strong>{occupancyBasis}</strong>
          </div>
          <div className="ai-basis-item">
            <History size={19} />
            <span>{t.historyData}</span>
            <strong>{t.historyValue}</strong>
          </div>
          <div className="ai-basis-item">
            <SlidersHorizontal size={19} />
            <span>{t.targetsData}</span>
            <strong>{targetBasis}</strong>
          </div>
        </div>
      </section>

      <AiQuestionBox locale={locale} dateOfStay={dashboard.date} />

      <section className="section three-col">
        <AdviceList title={t.reasons} items={advice.reasons} empty={t.reasonEmpty} />
        <AdviceList title={t.risks} items={advice.risks} empty={t.riskEmpty} />
        <AdviceList title={t.next} items={advice.next_steps} empty={t.nextEmpty} />
      </section>
    </>
  );
}
