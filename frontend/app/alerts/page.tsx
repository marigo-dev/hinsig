import { AppShell } from "../../components/AppShell";
import { apiGet, type Dashboard } from "../../lib/api";
import { getLocale } from "../../lib/i18n-server";

const alertLabels: Record<string, string> = {
  sold_out: "Sold out",
  low_avail: "Low availability",
  price_drop: "Rate dropped",
  price_surge: "Rate increased",
  below_market: "Rate below market",
  above_market: "Rate above market",
  future_high_demand: "High demand for an upcoming stay",
  future_price_drop: "Rate dropped for an upcoming stay",
  future_above_market: "Rate above market for an upcoming stay",
};

export default async function AlertsPage() {
  const locale = getLocale();
  const data = await apiGet<Dashboard>("/dashboard");

  return (
    <AppShell locale={locale}>
      <div className="topbar">
        <div className="title">
          <h1>Alerts</h1>
          <p>Price changes and market alerts</p>
        </div>
      </div>

      <section className="panel">
        {data.alerts.length ? (
          data.alerts.map((alert) => (
            <div className="alert-row" key={alert.id}>
              <strong>{alert.severity}</strong>
              <span>
                {[
                  alertLabels[alert.alert_type] ?? "Market alert",
                  alert.hotel_name,
                  alert.date_of_stay,
                  alert.change_pct == null ? null : `${alert.change_pct}%`,
                ].filter(Boolean).join(" / ")}
              </span>
            </div>
          ))
        ) : (
          <p className="muted">No alerts yet.</p>
        )}
      </section>
    </AppShell>
  );
}
