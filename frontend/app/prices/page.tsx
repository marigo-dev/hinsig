import { AppShell } from "../../components/AppShell";
import { FutureScrapeButton } from "../../components/FutureScrapeButton";
import { apiGet, type Dashboard } from "../../lib/api";
import { copy } from "../../lib/i18n";
import { getLocale } from "../../lib/i18n-server";

function money(value?: number | null) {
  if (!value) return "-";
  return `${Math.round(value).toLocaleString("en-US")} TL`;
}

function priceLabel(entry?: { price?: number | null; avail?: string }) {
  if (entry?.price) return money(entry.price);
  if (entry?.avail === "sold_out") return "Sold out";
  if (entry?.avail === "error") return "Error";
  if (entry?.avail?.includes("TL")) return entry.avail;
  return "-";
}

function addDays(dateText: string, days: number) {
  const date = new Date(`${dateText}T00:00:00`);
  date.setDate(date.getDate() + days);
  return date.toISOString().slice(0, 10);
}

function todayIso() {
  return new Date().toISOString().slice(0, 10);
}

function nightLabel(dateText: string, locale: "en" | "tr") {
  const start = new Date(`${dateText}T00:00:00`);
  const end = new Date(start);
  end.setDate(end.getDate() + 1);
  const formatter = new Intl.DateTimeFormat(locale === "tr" ? "tr-TR" : "en-US", { month: "short" });
  const startMonth = formatter.format(start);
  const endMonth = formatter.format(end);

  if (start.getMonth() !== end.getMonth()) {
    return `${start.getDate()} ${startMonth}–${end.getDate()} ${endMonth}`;
  }
  return locale === "tr"
    ? `${start.getDate()}–${end.getDate()} ${startMonth}`
    : `${startMonth} ${start.getDate()}–${end.getDate()}`;
}

type PricesPageProps = {
  searchParams?: {
    start_date?: string;
    end_date?: string;
  };
};

export default async function PricesPage({ searchParams }: PricesPageProps) {
  const locale = getLocale();
  const t = copy[locale];
  const startDate = searchParams?.start_date ?? todayIso();
  const endDate = searchParams?.end_date && searchParams.end_date > startDate
    ? searchParams.end_date
    : addDays(startDate, 8);
  const query = new URLSearchParams({ start_date: startDate, end_date: endDate });
  const data = await apiGet<Dashboard>(`/dashboard?${query.toString()}`);
  const dates = data.compset[0] ? Object.keys(data.compset[0].prices) : [];

  return (
    <AppShell locale={locale}>
      <div className="topbar">
        <div className="title">
          <h1>{t.prices.title}</h1>
          <p>{t.prices.subtitle}</p>
        </div>
        <FutureScrapeButton initialStartDate={startDate} initialEndDate={endDate} locale={locale} />
      </div>

      <section className="panel table-wrap price-matrix-wrap">
        <table className="table price-matrix">
          <thead>
            <tr>
              <th>{t.common.hotel}</th>
              {dates.map((date) => (
                <th key={date}>{nightLabel(date, locale)}</th>
              ))}
              <th>{t.common.average}</th>
            </tr>
          </thead>
          <tbody>
            {data.compset.map((row) => (
              <tr key={row.hotel_name} className={row.is_own ? "owner-row" : ""}>
                <td>{row.is_own ? `${row.hotel_name} *` : row.hotel_name}</td>
                {dates.map((date) => (
                  <td key={date}>{priceLabel(row.prices[date])}</td>
                ))}
                <td>{money(row.avg_price)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </AppShell>
  );
}
