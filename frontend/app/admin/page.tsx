import { Activity, Database, Shield, Users } from "lucide-react";
import { AppShell } from "../../components/AppShell";
import { apiGet, type AdminHealth, type AuditLogResponse, type UsersResponse } from "../../lib/api";
import { copy } from "../../lib/i18n";
import { getLocale } from "../../lib/i18n-server";

export default async function AdminPage() {
  const locale = getLocale();
  const t = copy[locale];
  const [health, logs, users] = await Promise.all([
    apiGet<AdminHealth>("/admin/system-health"),
    apiGet<AuditLogResponse>("/admin/logs?limit=20"),
    apiGet<UsersResponse>("/users"),
  ]);

  return (
    <AppShell locale={locale}>
      <div className="topbar">
        <div className="title">
          <h1>{t.admin.title}</h1>
          <p>{t.admin.subtitle}</p>
        </div>
      </div>

      <section className="metric-grid">
        {Object.entries(health.counts).slice(0, 4).map(([key, value]) => (
          <div className="metric-card" key={key}>
            <div className="metric-top">
              <span>{key}</span>
              <Database size={18} />
            </div>
            <div className="metric-value">{value}</div>
            <div className="metric-note">{t.admin.count}</div>
          </div>
        ))}
      </section>

      <section className="section two-col">
        <div className="panel table-wrap">
          <div className="panel-head compact">
            <h2><Users size={18} /> {t.admin.users}</h2>
          </div>
          <table className="table">
            <thead>
              <tr>
                <th>Email</th>
                <th>Role</th>
                <th>{t.admin.status}</th>
              </tr>
            </thead>
            <tbody>
              {users.items.map((user) => (
                <tr key={user.id}>
                  <td>{user.email}</td>
                  <td>{user.role}</td>
                  <td>{user.active ? "active" : "inactive"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="panel table-wrap">
          <div className="panel-head compact">
            <h2><Activity size={18} /> {t.admin.sources}</h2>
          </div>
          <table className="table">
            <thead>
              <tr>
                <th>{t.admin.source}</th>
                <th>{t.admin.enabled}</th>
                <th>{t.admin.status}</th>
              </tr>
            </thead>
            <tbody>
              {health.sources.map((source) => (
                <tr key={source.source}>
                  <td>{source.source}</td>
                  <td>{source.enabled ? "yes" : "no"}</td>
                  <td>{source.status}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="section panel table-wrap">
        <div className="panel-head compact">
          <h2><Shield size={18} /> {t.admin.logs}</h2>
        </div>
        <table className="table">
          <thead>
            <tr>
              <th>Time</th>
              <th>Action</th>
              <th>Entity</th>
            </tr>
          </thead>
          <tbody>
            {logs.items.map((log) => (
              <tr key={log.id}>
                <td>{log.created_at?.slice(0, 19).replace("T", " ")}</td>
                <td>{log.action}</td>
                <td>{log.entity_type ?? "-"} {log.entity_id ?? ""}</td>
              </tr>
            ))}
            {logs.items.length === 0 ? (
              <tr>
                <td colSpan={3}>{t.admin.noLogs}</td>
              </tr>
            ) : null}
          </tbody>
        </table>
      </section>
    </AppShell>
  );
}
