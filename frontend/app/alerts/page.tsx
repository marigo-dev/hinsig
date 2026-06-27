import { AppShell } from "../../components/AppShell";
import { apiGet, type Dashboard } from "../../lib/api";
import { getLocale } from "../../lib/i18n-server";

export default async function AlertsPage() {
  const locale = getLocale();
  const data = await apiGet<Dashboard>("/dashboard");

  return (
    <AppShell locale={locale}>
      <div className="topbar">
        <div className="title">
          <h1>Uyarilar</h1>
          <p>Fiyat degisimi ve piyasa uyarilari</p>
        </div>
      </div>

      <section className="panel">
        {data.alerts.length ? (
          data.alerts.map((alert) => (
            <div className="alert-row" key={alert.id}>
              <strong>{alert.severity}</strong>
              <span>{alert.message}</span>
            </div>
          ))
        ) : (
          <p className="muted">Simdilik uyarı yok.</p>
        )}
      </section>
    </AppShell>
  );
}
