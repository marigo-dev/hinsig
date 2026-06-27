"use client";

import { Check, Loader2, Save } from "lucide-react";
import { useState } from "react";
import { useRouter } from "next/navigation";
import type { AppSettings } from "../lib/api";
import { authHeaders } from "../lib/client-auth";
import { copy, type Locale } from "../lib/i18n";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "/api";

type SettingsFormProps = {
  initial: AppSettings;
  locale: Locale;
};

type Draft = {
  tenant_name: string;
  timezone: string;
  currency: string;
  own_hotel_id: string;
  total_rooms: string;
  base_price: string;
  target_occupancy_pct: string;
  default_scrape_days: string;
};

function toDraft(settings: AppSettings): Draft {
  return {
    tenant_name: settings.tenant_name ?? "",
    timezone: settings.timezone ?? "Europe/Istanbul",
    currency: settings.currency ?? "TRY",
    own_hotel_id: settings.own_hotel_id ? String(settings.own_hotel_id) : "",
    total_rooms: String(settings.total_rooms ?? 119),
    base_price: String(Math.round(settings.base_price ?? 0)),
    target_occupancy_pct: String(settings.target_occupancy_pct ?? 75),
    default_scrape_days: String(settings.default_scrape_days ?? 8),
  };
}

export function SettingsForm({ initial, locale }: SettingsFormProps) {
  const router = useRouter();
  const t = copy[locale].settings;
  const [draft, setDraft] = useState<Draft>(() => toDraft(initial));
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  function update(field: keyof Draft, value: string) {
    setDraft((current) => ({ ...current, [field]: value }));
    setMessage(null);
    setError(null);
  }

  async function save() {
    setSaving(true);
    setMessage(null);
    setError(null);
    try {
      const res = await fetch(`${API_BASE}/settings`, {
        method: "PUT",
        headers: authHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({
          tenant_name: draft.tenant_name,
          timezone: draft.timezone,
          currency: draft.currency,
          own_hotel_id: draft.own_hotel_id ? Number(draft.own_hotel_id) : null,
          total_rooms: Number(draft.total_rooms),
          base_price: Number(draft.base_price),
          target_occupancy_pct: Number(draft.target_occupancy_pct),
          default_scrape_days: Number(draft.default_scrape_days),
        }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) throw new Error(data.error ?? `API error ${res.status}`);
      setDraft(toDraft(data));
      setMessage(t.saved);
      router.refresh();
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : t.saveError);
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="settings-layout">
      <div className="panel settings-panel">
        <div className="panel-head">
          <div>
            <h2>{t.hotelInfo}</h2>
            <p>{t.hotelInfoCopy}</p>
          </div>
        </div>

        <div className="settings-grid">
          <label className="field">
            <span>{t.hotelName}</span>
            <input value={draft.tenant_name} onChange={(event) => update("tenant_name", event.target.value)} />
          </label>

          <label className="field">
            <span>{t.ownHotel}</span>
            <select value={draft.own_hotel_id} onChange={(event) => update("own_hotel_id", event.target.value)}>
              <option value="">{t.notSelected}</option>
              {initial.hotel_options.map((hotel) => (
                <option key={hotel.id} value={hotel.id}>
                  {hotel.name}
                </option>
              ))}
            </select>
          </label>

          <label className="field">
            <span>{t.roomCount}</span>
            <input value={draft.total_rooms} onChange={(event) => update("total_rooms", event.target.value)} inputMode="numeric" />
          </label>

          <label className="field">
            <span>{t.currency}</span>
            <select value={draft.currency} onChange={(event) => update("currency", event.target.value)}>
              <option value="TRY">TRY</option>
              <option value="EUR">EUR</option>
              <option value="USD">USD</option>
            </select>
          </label>
        </div>
      </div>

      <div className="panel settings-panel">
        <div className="panel-head">
          <div>
            <h2>{t.pricingTitle}</h2>
            <p>{t.pricingCopy}</p>
          </div>
        </div>

        <div className="settings-grid">
          <label className="field">
            <span>{t.basePrice}</span>
            <input value={draft.base_price} onChange={(event) => update("base_price", event.target.value)} inputMode="numeric" />
          </label>

          <label className="field">
            <span>{t.targetOccupancy}</span>
            <input
              value={draft.target_occupancy_pct}
              onChange={(event) => update("target_occupancy_pct", event.target.value)}
              inputMode="numeric"
            />
          </label>

          <label className="field">
            <span>{t.trackingWindow}</span>
            <input
              value={draft.default_scrape_days}
              onChange={(event) => update("default_scrape_days", event.target.value)}
              inputMode="numeric"
            />
            <em>{t.trackingHint}</em>
          </label>

          <label className="field">
            <span>{t.timezone}</span>
            <input value={draft.timezone} onChange={(event) => update("timezone", event.target.value)} />
          </label>
        </div>
      </div>

      <div className="settings-actions">
        {(message || error) && <div className={error ? "save-message error" : "save-message"}>{error ?? message}</div>}
        <button className="button" type="button" onClick={save} disabled={saving}>
          {saving ? <Loader2 size={17} className="spin" /> : message ? <Check size={17} /> : <Save size={17} />}
          {t.saveButton}
        </button>
      </div>
    </section>
  );
}
