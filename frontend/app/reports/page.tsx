import { AppShell } from "../../components/AppShell";
import { ReportExportPanel } from "../../components/ReportExportPanel";
import { ReportPreview } from "../../components/ReportPreview";
import { apiGet, type AnalysisSummary, type Dashboard, type OccupancySummary } from "../../lib/api";
import { copy } from "../../lib/i18n";
import { getLocale } from "../../lib/i18n-server";

type ReportsPageProps = {
  searchParams?: {
    days?: string;
    type?: string;
  };
};

export default async function ReportsPage({ searchParams }: ReportsPageProps) {
  const locale = getLocale();
  const t = copy[locale];
  const requestedDays = Number(searchParams?.days ?? 30);
  const days = [14, 30, 60, 90].includes(requestedDays) ? requestedDays : 30;
  const reportTypes = ["executive", "occupancy", "market", "ai_action"] as const;
  const requestedType = searchParams?.type;
  const reportType = reportTypes.includes(requestedType as (typeof reportTypes)[number])
    ? (requestedType as (typeof reportTypes)[number])
    : "executive";
  const [occupancy, analysis, dashboard] = await Promise.all([
    apiGet<OccupancySummary>(`/occupancy?days=${days}`),
    apiGet<AnalysisSummary>(`/analysis?days=${days}`),
    apiGet<Dashboard>("/dashboard"),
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
          <ReportExportPanel locale={locale} initialDays={days} initialType={reportType} />
        </div>

        <ReportPreview
          locale={locale}
          reportType={reportType}
          days={days}
          occupancy={occupancy}
          analysis={analysis}
          dashboard={dashboard}
          rows={rows}
        />
      </div>
    </AppShell>
  );
}
