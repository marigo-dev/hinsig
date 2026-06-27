import { Activity, BarChart3, BedDouble, CalendarDays } from "lucide-react";
import { AppShell } from "../../components/AppShell";
import { ReportExportPanel } from "../../components/ReportExportPanel";
import { apiGet, type AnalysisSummary, type OccupancySummary } from "../../lib/api";
import { copy } from "../../lib/i18n";
import { getLocale } from "../../lib/i18n-server";

function money(value?: number | null) {
  if (value === null || value === undefined) return "-";
  return `${Math.round(value).toLocaleString("tr-TR")} TL`;
}

function pct(value?: number | null) {
  if (value === null || value === undefined) return "-";
  return `%${Math.round(value)}`;
}

type ReportsPageProps = {
  searchParams?: {
    days?: string;
  };
};

export default async function ReportsPage({ searchParams }: ReportsPageProps) {
  const locale = getLocale();
  const t = copy[locale];
  const requestedDays = Number(searchParams?.days ?? 30);
  const days = [14, 30, 60, 90].includes(requestedDays) ? requestedDays : 30;
  const [occupancy, analysis] = await Promise.all([
    apiGet<OccupancySummary>(`/occupancy?days=${days}`),
    apiGet<AnalysisSummary>(`/analysis?days=${days}`),
  ]);
  const occupancyByDate = new Map(occupancy.rows.map((row) => [row.check_date, row]));
  const trendByDate = new Map(analysis.market_trend.map((row) => [row.date, row]));
  const dates = Array.from(new Set([...occupancyByDate.keys(), ...trendByDate.keys()])).sort();
  const rows = dates.map((date) => {
    const occupancyRow = occupancyByDate.get(date);
    return {
      check_date: date,
      occupancy_pct: occupancyRow?.occupancy_pct,
      otb: occupancyRow?.otb,
      total_rooms: occupancyRow?.total_rooms,
      adr: occupancyRow?.adr,
      trend: trendByDate.get(date),
    };
  });

  return (
    <AppShell locale={locale}>
      <div className="report-document">
        <div className="topbar report-topbar">
          <div className="title">
            <div className="eyebrow">Hinsig Revenue Intelligence</div>
            <h1>{t.reports.title}</h1>
            <p>{t.reports.subtitle}</p>
          </div>
          <ReportExportPanel locale={locale} initialDays={days} />
        </div>

        <section className="metric-grid report-metrics">
          <div className="metric-card">
            <div className="metric-top">
              <span>{t.reports.avgOccupancy}</span>
              <BedDouble size={18} />
            </div>
            <div className="metric-value">{pct(occupancy.avg_occupancy_pct)}</div>
            <div className="metric-note">{days} {t.reports.days}</div>
          </div>
          <div className="metric-card accent-blue">
            <div className="metric-top">
              <span>{t.reports.avgAdr}</span>
              <Activity size={18} />
            </div>
            <div className="metric-value">{money(occupancy.avg_adr)}</div>
            <div className="metric-note">{t.reports.pmsData}</div>
          </div>
          <div className="metric-card accent-amber">
            <div className="metric-top">
              <span>{t.reports.pricedDays}</span>
              <CalendarDays size={18} />
            </div>
            <div className="metric-value">{analysis.summary.priced_days}</div>
            <div className="metric-note">{t.reports.marketData}</div>
          </div>
          <div className="metric-card accent-red">
            <div className="metric-top">
              <span>{t.reports.marketGap}</span>
              <BarChart3 size={18} />
            </div>
            <div className="metric-value">{pct(analysis.summary.avg_gap_pct)}</div>
            <div className="metric-note">{t.reports.ownVsMarket}</div>
          </div>
        </section>

        <section className="section panel report-table-panel">
          <div className="panel-head">
            <div>
              <h2>{t.reports.dailyPerformance}</h2>
              <p>{t.reports.dailyPerformanceCopy}</p>
            </div>
          </div>
          <div className="table-wrap">
            <table className="table report-table">
              <thead>
                <tr>
                  <th>{t.reports.date}</th>
                  <th>{t.reports.occupancy}</th>
                  <th>OTB</th>
                  <th>ADR</th>
                  <th>{t.reports.ownPrice}</th>
                  <th>{t.reports.marketAverage}</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.check_date}>
                    <td>{row.check_date}</td>
                    <td className="price-cell">{pct(row.occupancy_pct)}</td>
                    <td>{row.otb} / {row.total_rooms}</td>
                    <td>{money(row.adr)}</td>
                    <td>{money(row.trend?.own_price)}</td>
                    <td>{money(row.trend?.market_avg)}</td>
                  </tr>
                ))}
                {rows.length === 0 ? (
                  <tr>
                    <td colSpan={6}>{t.reports.noData}</td>
                  </tr>
                ) : null}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </AppShell>
  );
}
