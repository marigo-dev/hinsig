import { AppShell } from "../../../components/AppShell";
import { AdminHotelMappings } from "../../../components/AdminHotelMappings";
import { apiGet, type HotelCatalog } from "../../../lib/api";
import { getLocale } from "../../../lib/i18n-server";

export default async function AdminHotelsPage() {
  const locale = getLocale();
  const data = await apiGet<HotelCatalog>("/setup/hotels/catalog?include_inactive=true");

  return (
    <AppShell locale={locale}>
      <div className="topbar">
        <div className="title">
          <h1>Admin Otel Esleme</h1>
          <p>Trivago ID ve slug bilgileri burada yonetilir</p>
        </div>
      </div>

      {!data.ok && (
        <section className="panel">
          <p className="status-text error">{data.error ?? "Otel katalogu yuklenemedi."}</p>
        </section>
      )}

      {data.ok && <AdminHotelMappings items={data.items} />}
    </AppShell>
  );
}
