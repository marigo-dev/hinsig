import { Activity, BedDouble, Building2, CalendarCheck, ShieldCheck, UploadCloud } from "lucide-react";
import { AppShell } from "../components/AppShell";
import { OccupancyUpload } from "../components/OccupancyUpload";
import { ScrapeButton } from "../components/ScrapeButton";
import { apiGet, type Dashboard } from "../lib/api";
import { copy } from "../lib/i18n";
import { getLocale } from "../lib/i18n-server";

function money(value?: number | null) {
  if (!value) return "-";
  return `${Math.round(value).toLocaleString("en-US")} TL`;
}

function percent(value?: number | null) {
  if (value === null || value === undefined) return "-";
  return `${Math.round(value)}%`;
}

function priceLabel(entry: { price?: number | null; avail?: string } | undefined, unavailable: string, error: string) {
  if (entry?.avail === "sold_out") return unavailable;
  if (entry?.avail === "error") return error;
  return money(entry?.price);
}

function englishAction(tone?: string) {
  if (tone === "up") {
    return {
      title: "Consider increasing the price",
      message: "Demand or market position looks strong. Review the recommendation before updating public rates.",
    };
  }
  if (tone === "down") {
    return {
      title: "Consider a tactical decrease",
      message: "Demand or market position looks soft. Check occupancy and competitor prices before taking action.",
    };
  }
  if (tone === "warning") {
    return {
      title: "Review data before changing price",
      message: "The system needs clearer occupancy or market data before making a confident move.",
    };
  }
  return {
    title: "Hold and monitor",
    message: "Current signals do not require an immediate price move.",
  };
}

export default async function Page() {
  const locale = getLocale();
  const t = copy[locale];
  let data: Dashboard | null = null;
  let error: string | null = null;

  try {
    data = await apiGet<Dashboard>("/dashboard");
  } catch (err) {
    error = err instanceof Error ? err.message : "API connection failed";
  }

  const stats = data?.stats ?? {};
  const occ = data?.occupancy;
  const action = data?.daily_action;
  const actionText = locale === "en" ? englishAction(action?.tone) : {
    title: action?.title ?? t.dashboard.waitingTitle,
    message: action?.message ?? t.dashboard.waitingMessage,
  };
  const position = stats.position_pct;
  const hotelName = data?.compset?.find((row) => row.is_own)?.hotel_name ?? "Ibis Styles Ankara";

  return (
    <AppShell locale={locale}>
      <div className="topbar hero-bar">
        <div className="title">
          <div className="eyebrow">{t.dashboard.eyebrow}</div>
          <h1>{hotelName}</h1>
          <p>{t.dashboard.subtitle}</p>
        </div>
        <ScrapeButton locale={locale} />
      </div>

      {error ? (
        <section className="panel">
          <strong>{t.dashboard.connectionTitle}</strong>
          <p className="muted">{t.dashboard.connectionHint}</p>
          <p className="muted">{error}</p>
        </section>
      ) : null}

      <section className={`panel daily-action ${action?.tone ?? "neutral"}`}>
        <div>
          <div className="eyebrow">{t.dashboard.actionQuestion}</div>
          <h2>{actionText.title}</h2>
          <p>{actionText.message}</p>
        </div>
        <div className="daily-action-meta">
          <span>{t.dashboard.targetOccupancy} <strong>{percent(data?.settings?.target_occupancy_pct)}</strong></span>
          <span>{t.dashboard.basePrice} <strong>{money(data?.settings?.base_price)}</strong></span>
        </div>
      </section>

      <section className="metric-grid section">
        <div className="metric-card accent-teal">
          <div className="metric-top">
            <span>{t.dashboard.ownPrice}</span>
            <ShieldCheck size={18} />
          </div>
          <div className="metric-value">{money(stats.own_price)}</div>
          <div className="metric-note">{t.dashboard.ownPriceNote}</div>
        </div>
        <div className="metric-card accent-blue">
          <div className="metric-top">
            <span>{t.dashboard.marketAverage}</span>
            <Activity size={18} />
          </div>
          <div className="metric-value">{money(stats.market_avg)}</div>
          <div className="metric-note">{stats.comp_count ?? 0} {t.dashboard.marketNote}</div>
        </div>
        <div className="metric-card accent-amber">
          <div className="metric-top">
            <span>{t.dashboard.occupancy}</span>
            <BedDouble size={18} />
          </div>
          <div className="metric-value">{percent(occ?.occupancy_pct)}</div>
          <div className="metric-note">{occ?.otb ?? "-"} / {occ?.total_rooms ?? data?.settings?.total_rooms ?? "-"} {t.dashboard.rooms}</div>
        </div>
        <div className="metric-card">
          <div className="metric-top">
            <span>{t.dashboard.adr}</span>
            <CalendarCheck size={18} />
          </div>
          <div className="metric-value">{money(occ?.adr)}</div>
          <div className="metric-note">{t.dashboard.adrNote}</div>
        </div>
      </section>

      <section className="content-grid">
        <div className="panel panel-large">
          <div className="panel-head">
            <div>
              <h2><Building2 size={18} /> {t.dashboard.compSet}</h2>
              <p>{t.dashboard.compSetNote}</p>
            </div>
            <span className="badge soft">{position ? `%${position}` : t.common.noPosition}</span>
          </div>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>{t.common.hotel}</th>
                  <th>{t.dashboard.type}</th>
                  <th>{t.common.average}</th>
                  <th>{t.common.today}</th>
                </tr>
              </thead>
              <tbody>
                {(data?.compset ?? []).map((row) => {
                  const today = data?.date ?? "";
                  return (
                    <tr key={row.hotel_name} className={row.is_own ? "owner-row" : ""}>
                      <td>{row.hotel_name}</td>
                      <td>{row.is_own ? <span className="badge">{t.common.own}</span> : t.common.competitor}</td>
                      <td>{money(row.avg_price)}</td>
                      <td className="price-cell">{priceLabel(row.prices[today], t.common.unavailable, t.common.error)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>

        <div className="side-stack">
          <div className="panel upload-panel">
            <div className="panel-head compact">
              <div>
                <h2><UploadCloud size={18} /> {t.dashboard.uploadTitle}</h2>
                <p>{t.dashboard.uploadCopy}</p>
              </div>
            </div>
            <OccupancyUpload locale={locale} />
          </div>

        </div>
      </section>

      <section className="section panel">
        <div className="panel-head compact">
          <h2><Activity size={18} /> {t.dashboard.marketSummary}</h2>
        </div>
        <div className="summary-list compact-summary">
          <span>{t.dashboard.minPrice} <strong>{money(stats.market_min)}</strong></span>
          <span>{t.dashboard.maxPrice} <strong>{money(stats.market_max)}</strong></span>
          <span>{t.dashboard.soldOutCompetitors} <strong>{stats.sold_out_count ?? 0}</strong></span>
        </div>
      </section>
    </AppShell>
  );
}
