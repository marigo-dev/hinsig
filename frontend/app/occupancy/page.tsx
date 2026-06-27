import { Activity, CalendarClock, Hotel, ReceiptText } from "lucide-react";
import { AppShell } from "../../components/AppShell";
import { OccupancyUpload } from "../../components/OccupancyUpload";
import { apiGet, type OccupancySummary } from "../../lib/api";
import { getLocale } from "../../lib/i18n-server";

function pct(value?: number | null) {
  if (value === null || value === undefined) return "-";
  return `%${Math.round(value)}`;
}

function money(value?: number | null) {
  if (!value) return "-";
  return `${Math.round(value).toLocaleString("tr-TR")} TL`;
}

export default async function OccupancyPage() {
  const locale = getLocale();
  const data = await apiGet<OccupancySummary>("/occupancy?days=14");
  const latest = data.rows[0];

  return (
    <AppShell locale={locale}>
      <div className="topbar">
        <div className="title">
          <h1>Doluluk</h1>
          <p>PMS PDF raporlarını yükleyip doluluk ve ADR verisini güncelleyin.</p>
        </div>
      </div>

      <section className="metric-grid">
        <div className="metric-card accent-teal">
          <div className="metric-top">
            <span>Ortalama Doluluk</span>
            <Activity size={18} />
          </div>
          <div className="metric-value">{pct(data.avg_occupancy_pct)}</div>
          <div className="metric-note">{data.date_from} - {data.date_to}</div>
        </div>
        <div className="metric-card accent-blue">
          <div className="metric-top">
            <span>Bugun OTB</span>
            <Hotel size={18} />
          </div>
          <div className="metric-value">{latest?.otb ?? "-"}</div>
          <div className="metric-note">{latest ? `${latest.total_rooms} oda kapasite` : "PDF bekleniyor"}</div>
        </div>
        <div className="metric-card accent-amber">
          <div className="metric-top">
            <span>Ortalama ADR</span>
            <ReceiptText size={18} />
          </div>
          <div className="metric-value">{money(data.avg_adr)}</div>
          <div className="metric-note">Gorunen tarihlerin ortalamasi</div>
        </div>
        <div className="metric-card accent-red">
          <div className="metric-top">
            <span>Kayit Sayisi</span>
            <CalendarClock size={18} />
          </div>
          <div className="metric-value">{data.rows.length}</div>
          <div className="metric-note">Gorunen tarih satiri</div>
        </div>
      </section>

      <section className="section two-col">
        <div className="panel">
          <div className="panel-head compact">
            <h2><FileIcon /> PDF Yukle</h2>
          </div>
          <OccupancyUpload locale={locale} />
        </div>

        <div className="panel">
          <div className="panel-head compact">
            <h2><CalendarClock size={18} /> Son Durum</h2>
          </div>
          <div className="summary-list">
            <span>Ilk tarih <strong>{data.date_from}</strong></span>
            <span>Son tarih <strong>{data.date_to}</strong></span>
            <span>Ortalama <strong>{pct(data.avg_occupancy_pct)}</strong></span>
          </div>
        </div>
      </section>

      <section className="section panel table-wrap">
        <div className="panel-head compact">
          <h2><CalendarClock size={18} /> Doluluk Tablosu</h2>
        </div>
        <table className="table">
          <thead>
            <tr>
              <th>Tarih</th>
              <th>Doluluk</th>
              <th>OTB</th>
              <th>ADR</th>
            </tr>
          </thead>
          <tbody>
            {data.rows.map((row) => (
              <tr key={row.check_date}>
                <td>{row.check_date}</td>
                <td className="price-cell">{pct(row.occupancy_pct)}</td>
                <td>{row.otb}</td>
                <td>{money(row.adr)}</td>
              </tr>
            ))}
            {data.rows.length === 0 ? (
              <tr>
                <td colSpan={4}>Henuz doluluk verisi yok.</td>
              </tr>
            ) : null}
          </tbody>
        </table>
      </section>
    </AppShell>
  );
}

function FileIcon() {
  return <CalendarClock size={18} />;
}
