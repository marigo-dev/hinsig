import { Activity, AlertTriangle, CalendarDays, LineChart, TrendingUp } from "lucide-react";
import { AppShell } from "../../components/AppShell";
import { AiAdvicePanel } from "../../components/AiAdvicePanel";
import { AiInsightsTabs } from "../../components/AiInsightsTabs";
import { apiGet, type AnalysisSummary, type Dashboard } from "../../lib/api";
import { copy } from "../../lib/i18n";
import { getLocale } from "../../lib/i18n-server";

function money(value?: number | null) {
  if (!value) return "-";
  return `${Math.round(value).toLocaleString("en-US")} TL`;
}

function pct(value?: number | null) {
  if (value === null || value === undefined) return "-";
  return `${Math.round(value)}%`;
}

function barWidth(value?: number | null, max?: number) {
  if (!value || !max) return "0%";
  return `${Math.max(4, Math.min(100, (value / max) * 100))}%`;
}

export default async function AnalysisPage() {
  const locale = getLocale();
  const t = copy[locale];
  const [dashboard, data] = await Promise.all([
    apiGet<Dashboard>("/dashboard"),
    apiGet<AnalysisSummary>("/analysis?days=30"),
  ]);
  const trendMax = Math.max(1, ...data.market_trend.flatMap((row) => [row.own_price ?? 0, row.market_avg ?? 0]));
  const volMax = Math.max(1, ...data.volatility.map((row) => row.volatility_pct ?? 0));
  const weekday = data.weekday_analysis.weekday;
  const weekend = data.weekday_analysis.weekend;

  return (
    <AppShell locale={locale}>
      <div className="topbar">
        <div className="title">
          <h1>{t.ai.title}</h1>
          <p>{t.ai.subtitle}</p>
        </div>
        <span className="badge soft">{t.ai.adviceBadge}</span>
      </div>

      <AiInsightsTabs locale={locale}>
        <AiAdvicePanel dashboard={dashboard} locale={locale} />

      {!data.ok ? (
        <section className="panel section">
          <p className="status-text error">{data.error ?? t.ai.loadError}</p>
        </section>
      ) : null}

      {data.ok ? (
        <>
          <section className="metric-grid section">
            <div className="metric-card">
              <div className="metric-top">
                <span>{t.ai.pricedDays}</span>
                <CalendarDays size={18} />
              </div>
              <div className="metric-value">{data.summary.priced_days}</div>
              <div className="metric-note">30 days</div>
            </div>
            <div className="metric-card accent-blue">
              <div className="metric-top">
                <span>{t.ai.avgGap}</span>
                <Activity size={18} />
              </div>
              <div className="metric-value">{pct(data.summary.avg_gap_pct)}</div>
              <div className="metric-note">Own vs market</div>
            </div>
            <div className="metric-card accent-amber">
              <div className="metric-top">
                <span>{t.ai.changedHotels}</span>
                <LineChart size={18} />
              </div>
              <div className="metric-value">{data.summary.changed_hotels}</div>
              <div className="metric-note">Recent changes</div>
            </div>
            <div className="metric-card accent-red">
              <div className="metric-top">
                <span>{t.ai.opportunities}</span>
                <AlertTriangle size={18} />
              </div>
              <div className="metric-value">{data.opportunities.length}</div>
              <div className="metric-note">Price gap signals</div>
            </div>
          </section>

          <section className="content-grid">
            <div className="panel">
              <div className="panel-head">
                <div>
                  <h2><TrendingUp size={18} /> {t.ai.trendTitle}</h2>
                  <p>{t.ai.trendSubtitle}</p>
                </div>
              </div>
              <div className="trend-list">
                {data.market_trend.slice(0, 14).map((row) => (
                  <div className="trend-row" key={row.date}>
                    <span className="trend-date">{row.date.slice(5)}</span>
                    <div className="trend-bars">
                      <span className="trend-bar own" style={{ width: barWidth(row.own_price, trendMax) }} />
                      <span className="trend-bar market" style={{ width: barWidth(row.market_avg, trendMax) }} />
                    </div>
                    <span className="trend-price">{money(row.own_price)} / {money(row.market_avg)}</span>
                  </div>
                ))}
                {data.market_trend.length === 0 ? <p className="muted">{t.ai.noTrend}</p> : null}
              </div>
            </div>

            <div className="panel">
              <div className="panel-head compact">
                <h2><CalendarDays size={18} /> {t.ai.weekdayTitle}</h2>
              </div>
              <div className="summary-list">
                <span>{t.ai.weekdayOwn} <strong>{money(weekday?.own_avg)}</strong></span>
                <span>{t.ai.weekdayMarket} <strong>{money(weekday?.market_avg)}</strong></span>
                <span>{t.ai.weekendOwn} <strong>{money(weekend?.own_avg)}</strong></span>
                <span>{t.ai.weekendMarket} <strong>{money(weekend?.market_avg)}</strong></span>
              </div>
              <div className="section">
                {data.opportunities.map((item) => (
                  <div className={`signal-row ${item.type}`} key={`${item.date}-${item.type}`}>
                    <strong>{item.date.slice(5)} · {item.title}</strong>
                    <span>{item.message}</span>
                  </div>
                ))}
                {data.opportunities.length === 0 ? <p className="muted">{t.ai.noSignal}</p> : null}
              </div>
            </div>
          </section>

          <section className="section two-col">
            <div className="panel">
              <div className="panel-head compact">
                <h2><Activity size={18} /> {t.ai.volatilityTitle}</h2>
              </div>
              <div className="volatility-list">
                {data.volatility.map((row) => (
                  <div className="volatility-row" key={row.hotel_name}>
                    <div>
                      <strong>{row.hotel_name}</strong>
                      <span>{money(row.min_price)} - {money(row.max_price)}</span>
                    </div>
                    <div className="volatility-meter">
                      <span style={{ width: barWidth(row.volatility_pct, volMax) }} />
                    </div>
                    <em>{pct(row.volatility_pct)}</em>
                  </div>
                ))}
                {data.volatility.length === 0 ? <p className="muted">{t.ai.noVolatility}</p> : null}
              </div>
            </div>

            <div className="panel table-wrap">
              <div className="panel-head compact">
                <h2><LineChart size={18} /> {t.ai.recentTitle}</h2>
              </div>
              <table className="table">
                <thead>
                  <tr>
                    <th>{t.common.hotel}</th>
                    <th>Date</th>
                    <th>Last</th>
                    <th>Change</th>
                  </tr>
                </thead>
                <tbody>
                  {data.recent_changes.map((row) => (
                    <tr key={`${row.hotel_name}-${row.date_of_stay}`} className={row.is_own ? "owner-row" : ""}>
                      <td>{row.hotel_name}</td>
                      <td>{row.date_of_stay.slice(5)}</td>
                      <td>{money(row.price)}</td>
                      <td className={row.change_amount > 0 ? "change-up" : row.change_amount < 0 ? "change-down" : ""}>
                        {row.change_amount ? money(row.change_amount) : "-"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {data.recent_changes.length === 0 ? <p className="muted">{t.ai.noChanges}</p> : null}
            </div>
          </section>
        </>
      ) : null}
      </AiInsightsTabs>
    </AppShell>
  );
}
