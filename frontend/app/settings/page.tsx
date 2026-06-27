import { AppShell } from "../../components/AppShell";
import { SettingsForm } from "../../components/SettingsForm";
import { apiGet, type AppSettings } from "../../lib/api";
import { copy } from "../../lib/i18n";
import { getLocale } from "../../lib/i18n-server";

export default async function SettingsPage() {
  const locale = getLocale();
  const t = copy[locale];
  const data = await apiGet<AppSettings>("/settings");

  return (
    <AppShell locale={locale}>
      <div className="topbar">
        <div className="title">
          <h1>{t.settings.title}</h1>
          <p>{t.settings.subtitle}</p>
        </div>
      </div>

      {!data.ok && (
        <section className="panel">
          <p className="status-text error">{data.error ?? t.settings.loadError}</p>
        </section>
      )}

      {data.ok && <SettingsForm initial={data} locale={locale} />}
    </AppShell>
  );
}
