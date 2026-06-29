import { Activity, BarChart3, BedDouble, Brain, CalendarDays, Target, TrendingUp } from "lucide-react";
import type { AnalysisSummary, Dashboard, OccupancySummary } from "../lib/api";
import type { Locale } from "../lib/i18n";

type ReportType = "executive" | "occupancy" | "market" | "ai_action";

type ReportRow = {
  check_date: string;
  occupancy_pct?: number | null;
  otb?: number | null;
  total_rooms?: number | null;
  adr?: number | null;
  trend?: AnalysisSummary["market_trend"][number];
};

function money(value?: number | null) {
  if (value === null || value === undefined) return "-";
  return `${Math.round(value).toLocaleString("tr-TR")} TL`;
}

function pct(value?: number | null) {
  if (value === null || value === undefined) return "-";
  return `%${Math.round(value)}`;
}

function Metric({
  label,
  value,
  note,
  icon,
  accent = "",
}: {
  label: string;
  value: string | number;
  note: string;
  icon: React.ReactNode;
  accent?: string;
}) {
  return (
    <div className={`metric-card ${accent}`}>
      <div className="metric-top"><span>{label}</span>{icon}</div>
      <div className="metric-value">{value}</div>
      <div className="metric-note">{note}</div>
    </div>
  );
}

export function ReportPreview({
  locale,
  reportType,
  days,
  occupancy,
  analysis,
  dashboard,
  rows,
}: {
  locale: Locale;
  reportType: ReportType;
  days: number;
  occupancy: OccupancySummary;
  analysis: AnalysisSummary;
  dashboard: Dashboard;
  rows: ReportRow[];
}) {
  const tr = locale === "tr";
  const latestOccupancy = occupancy.rows[0];
  const latestMarket = analysis.market_trend[0];
  const recommendation = dashboard.recommendation;

  if (reportType === "occupancy") {
    return (
      <>
        <section className="metric-grid report-metrics report-metrics-special">
          <Metric label={tr ? "Ortalama doluluk" : "Average occupancy"} value={pct(occupancy.avg_occupancy_pct)} note={`${days} ${tr ? "gün" : "days"}`} icon={<BedDouble size={18} />} />
          <Metric label={tr ? "Ortalama ADR" : "Average ADR"} value={money(occupancy.avg_adr)} note={tr ? "PMS verisinden" : "From PMS data"} icon={<Activity size={18} />} accent="accent-blue" />
          <Metric label={tr ? "Güncel OTB" : "Current OTB"} value={`${latestOccupancy?.otb ?? "-"} / ${latestOccupancy?.total_rooms ?? "-"}`} note={latestOccupancy?.check_date ?? "-"} icon={<CalendarDays size={18} />} accent="accent-amber" />
          <Metric label="Pickup 7d" value={latestOccupancy?.pickup_7d ?? 0} note={tr ? "Son 7 gün net oda" : "Net rooms in 7 days"} icon={<TrendingUp size={18} />} accent="accent-red" />
        </section>
        <ReportTable title={tr ? "Doluluk ve ADR Detayı" : "Occupancy & ADR Detail"} copy={tr ? "Günlük OTB, kapasite, doluluk ve ADR." : "Daily OTB, capacity, occupancy and ADR."}>
          <thead><tr><th>{tr ? "Tarih" : "Date"}</th><th>{tr ? "Doluluk" : "Occupancy"}</th><th>OTB</th><th>ADR</th></tr></thead>
          <tbody>{rows.map((row) => <tr key={row.check_date}><td>{row.check_date}</td><td>{pct(row.occupancy_pct)}</td><td>{row.otb ?? "-"} / {row.total_rooms ?? "-"}</td><td>{money(row.adr)}</td></tr>)}</tbody>
        </ReportTable>
      </>
    );
  }

  if (reportType === "market") {
    return (
      <>
        <section className="metric-grid report-metrics report-metrics-special">
          <Metric label={tr ? "Fiyatlı gün" : "Priced days"} value={analysis.summary.priced_days} note={`${days} ${tr ? "günlük dönem" : "day period"}`} icon={<CalendarDays size={18} />} />
          <Metric label={tr ? "Ortalama piyasa farkı" : "Average market gap"} value={pct(analysis.summary.avg_gap_pct)} note={tr ? "Bizim fiyat / piyasa" : "Own rate / market"} icon={<BarChart3 size={18} />} accent="accent-blue" />
          <Metric label={tr ? "Güncel kendi fiyatımız" : "Latest own rate"} value={money(latestMarket?.own_price)} note={latestMarket?.date ?? "-"} icon={<Target size={18} />} accent="accent-amber" />
          <Metric label={tr ? "Güncel piyasa" : "Latest market"} value={money(latestMarket?.market_avg)} note={tr ? "Ham piyasa ortalaması" : "Raw market average"} icon={<TrendingUp size={18} />} accent="accent-red" />
        </section>
        <ReportTable title={tr ? "Piyasa Konumu" : "Market Position"} copy={tr ? "Tarih bazında kendi fiyatımız ile piyasa aralığı." : "Own rate versus the market range by stay date."}>
          <thead><tr><th>{tr ? "Tarih" : "Date"}</th><th>{tr ? "Bizim fiyat" : "Own rate"}</th><th>{tr ? "Piyasa ort." : "Market avg."}</th><th>{tr ? "Minimum" : "Minimum"}</th><th>{tr ? "Maksimum" : "Maximum"}</th></tr></thead>
          <tbody>{rows.map((row) => <tr key={row.check_date}><td>{row.check_date}</td><td>{money(row.trend?.own_price)}</td><td>{money(row.trend?.market_avg)}</td><td>{money(row.trend?.market_min)}</td><td>{money(row.trend?.market_max)}</td></tr>)}</tbody>
        </ReportTable>
      </>
    );
  }

  if (reportType === "ai_action") {
    const factors = recommendation?.factors ?? [];
    const warnings = recommendation?.warnings ?? [];
    return (
      <>
        <section className="metric-grid report-metrics report-metrics-special">
          <Metric label={tr ? "Önerilen fiyat" : "Recommended price"} value={money(recommendation?.recommended_price)} note={recommendation?.strategy_label ?? "Hinsig AI"} icon={<Brain size={18} />} />
          <Metric label={tr ? "Mevcut fiyat" : "Current price"} value={money(recommendation?.current_price)} note={tr ? "Son görünen fiyat" : "Last observed rate"} icon={<Target size={18} />} accent="accent-blue" />
          <Metric label={tr ? "Güven" : "Confidence"} value={recommendation?.confidence === undefined ? "-" : `%${Math.round(recommendation.confidence * 100)}`} note={tr ? "Veri kapsamı" : "Data coverage"} icon={<Activity size={18} />} accent="accent-amber" />
          <Metric label={tr ? "Hedef doluluk" : "Target occupancy"} value={pct(dashboard.settings?.target_occupancy_pct)} note={`${tr ? "Taban" : "Floor"} ${money(dashboard.settings?.base_price)}`} icon={<TrendingUp size={18} />} accent="accent-red" />
        </section>
        <section className="section two-col report-ai-preview">
          <div className="panel">
            <div className="panel-head compact"><h2>{tr ? "Fiyat Gerekçeleri" : "Pricing Reasons"}</h2></div>
            {factors.map(([factor, impact]) => <div className="signal-row" key={factor}><span>{factor}</span><strong>{impact ? `${impact > 0 ? "+" : ""}%${impact}` : "•"}</strong></div>)}
            {!factors.length ? <p className="muted">{tr ? "Henüz öneri verisi yok." : "No recommendation data yet."}</p> : null}
          </div>
          <div className="panel">
            <div className="panel-head compact"><h2>{tr ? "Riskler ve Aksiyonlar" : "Risks & Actions"}</h2></div>
            {warnings.map((warning) => <div className="signal-row" key={warning}>{warning}</div>)}
            {!warnings.length ? <p className="muted">{tr ? "Belirgin risk bulunmuyor." : "No material risk detected."}</p> : null}
          </div>
        </section>
      </>
    );
  }

  return (
    <>
      <section className="metric-grid report-metrics">
        <Metric label={tr ? "Ortalama doluluk" : "Average occupancy"} value={pct(occupancy.avg_occupancy_pct)} note={`${days} ${tr ? "günlük görünüm" : "day view"}`} icon={<BedDouble size={18} />} />
        <Metric label={tr ? "Ortalama ADR" : "Average ADR"} value={money(occupancy.avg_adr)} note={tr ? "Doluluk geçmişinden" : "From occupancy history"} icon={<Activity size={18} />} accent="accent-blue" />
        <Metric label={tr ? "Fiyatlı gün" : "Priced days"} value={analysis.summary.priced_days} note={tr ? "Piyasa fiyatı olan tarihler" : "Dates with market prices"} icon={<CalendarDays size={18} />} accent="accent-amber" />
        <Metric label={tr ? "Piyasa farkı" : "Market gap"} value={pct(analysis.summary.avg_gap_pct)} note={tr ? "Kendi fiyatımız ve piyasa" : "Own rate versus market"} icon={<BarChart3 size={18} />} accent="accent-red" />
      </section>
      <ReportTable title={tr ? "Günlük Performans" : "Daily Performance"} copy={tr ? "Doluluk, ADR ve piyasa konumunun birleşik görünümü." : "Combined occupancy, ADR and market position."}>
        <thead><tr><th>{tr ? "Tarih" : "Date"}</th><th>{tr ? "Doluluk" : "Occupancy"}</th><th>OTB</th><th>ADR</th><th>{tr ? "Bizim fiyat" : "Own rate"}</th><th>{tr ? "Piyasa ort." : "Market avg."}</th></tr></thead>
        <tbody>{rows.map((row) => <tr key={row.check_date}><td>{row.check_date}</td><td>{pct(row.occupancy_pct)}</td><td>{row.otb ?? "-"} / {row.total_rooms ?? "-"}</td><td>{money(row.adr)}</td><td>{money(row.trend?.own_price)}</td><td>{money(row.trend?.market_avg)}</td></tr>)}</tbody>
      </ReportTable>
    </>
  );
}

function ReportTable({ title, copy, children }: { title: string; copy: string; children: React.ReactNode }) {
  return (
    <section className="section panel report-table-panel">
      <div className="panel-head"><div><h2>{title}</h2><p>{copy}</p></div></div>
      <div className="table-wrap"><table className="table report-table">{children}</table></div>
    </section>
  );
}
