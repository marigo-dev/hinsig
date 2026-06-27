import { AppShell } from "../../components/AppShell";
import { HotelSelector } from "../../components/HotelSelector";
import { apiGet, type HotelCatalog } from "../../lib/api";
import { copy } from "../../lib/i18n";
import { getLocale } from "../../lib/i18n-server";

export default async function HotelsPage() {
  const locale = getLocale();
  const t = copy[locale];
  const data = await apiGet<HotelCatalog>("/setup/hotels/catalog");

  return (
    <AppShell locale={locale}>
      <div className="topbar">
        <div className="title">
          <h1>{t.hotels.title}</h1>
          <p>{t.hotels.subtitle}</p>
        </div>
      </div>

      {!data.ok && (
        <section className="panel">
          <p className="status-text error">{data.error ?? t.hotels.loadError}</p>
        </section>
      )}

      {data.ok && (
        <>
          <section className="metric-grid section">
            <div className="metric-card">
              <div className="metric-label">{t.hotels.catalog}</div>
              <div className="metric-value">{data.items.length}</div>
              <div className="metric-note">{t.hotels.catalogNote}</div>
            </div>
            <div className="metric-card accent-blue">
              <div className="metric-label">{t.hotels.selected}</div>
              <div className="metric-value">{data.selected_count}</div>
              <div className="metric-note">{t.hotels.selectedNote}</div>
            </div>
            <div className="metric-card accent-amber">
              <div className="metric-label">{t.hotels.ready}</div>
              <div className="metric-value">{data.trackable_count}</div>
              <div className="metric-note">{t.hotels.readyNote}</div>
            </div>
            <div className="metric-card accent-red">
              <div className="metric-label">{t.hotels.missing}</div>
              <div className="metric-value">
                {data.items.filter((item) => !item.trackable && !item.is_own_property).length}
              </div>
              <div className="metric-note">{t.hotels.missingNote}</div>
            </div>
          </section>

          <div className="section">
            <HotelSelector initialItems={data.items} locale={locale} />
          </div>
        </>
      )}
    </AppShell>
  );
}
