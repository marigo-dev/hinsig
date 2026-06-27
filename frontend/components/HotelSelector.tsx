"use client";

import { Check, Loader2, Search, Star, X } from "lucide-react";
import { useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import type { HotelCatalogItem } from "../lib/api";
import { authHeaders } from "../lib/client-auth";
import { copy, type Locale } from "../lib/i18n";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "/api";

type HotelSelectorProps = {
  initialItems: HotelCatalogItem[];
  locale: Locale;
};

function normalize(text: string) {
  return text.toLocaleLowerCase("tr-TR");
}

export function HotelSelector({ initialItems, locale }: HotelSelectorProps) {
  const router = useRouter();
  const t = copy[locale].hotelSelector;
  const [query, setQuery] = useState("");
  const [selectedIds, setSelectedIds] = useState<Set<number>>(
    () => new Set(initialItems.filter((item) => item.selected).map((item) => item.id)),
  );
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const filteredItems = useMemo(() => {
    const needle = normalize(query.trim());
    if (!needle) return initialItems;
    return initialItems.filter((item) => normalize(item.name).includes(needle));
  }, [initialItems, query]);

  const selectedCount = selectedIds.size;
  const trackableCount = initialItems.filter((item) => item.trackable && !item.is_own_property).length;

  function toggle(item: HotelCatalogItem) {
    if (item.is_own_property || !item.trackable) return;
    setMessage(null);
    setError(null);
    setSelectedIds((current) => {
      const next = new Set(current);
      if (next.has(item.id)) next.delete(item.id);
      else next.add(item.id);
      return next;
    });
  }

  async function saveSelection() {
    setSaving(true);
    setMessage(null);
    setError(null);
    try {
      const res = await fetch(`${API_BASE}/setup/hotels/competitors`, {
        method: "PUT",
        headers: authHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({ hotel_ids: Array.from(selectedIds) }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) throw new Error(data.error ?? `API error ${res.status}`);
      setMessage(`${data.selected_count} ${t.saved}`);
      router.refresh();
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : t.saveError);
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="panel hotel-selector">
      <div className="selector-toolbar">
        <label className="search-box">
          <Search size={17} />
          <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder={t.search} />
        </label>
        <div className="selector-actions">
          <span className="status-text">
            {selectedCount} {t.selected} / {trackableCount} {t.trackable}
          </span>
          <button className="button" type="button" onClick={saveSelection} disabled={saving}>
            {saving ? <Loader2 size={17} className="spin" /> : <Check size={17} />}
            {t.save}
          </button>
        </div>
      </div>

      {(message || error) && <div className={error ? "save-message error" : "save-message"}>{error ?? message}</div>}

      <div className="hotel-list">
        {filteredItems.map((item) => {
          const selected = selectedIds.has(item.id);
          const disabled = item.is_own_property || !item.trackable;
          return (
            <button
              key={item.id}
              type="button"
              className={["hotel-row", selected ? "selected" : "", item.is_own_property ? "own" : "", disabled ? "disabled" : ""].join(" ")}
              onClick={() => toggle(item)}
              disabled={item.is_own_property}
            >
              <span className="hotel-check">
                {item.is_own_property ? <Star size={16} /> : selected ? <Check size={16} /> : null}
              </span>
              <span className="hotel-main">
                <strong>{item.name}</strong>
                <small>
                  {item.city}
                  {item.star_rating ? ` · ${item.star_rating} ${t.stars}` : ""}
                </small>
              </span>
              <span className={item.trackable ? "badge" : "badge muted-badge"}>
                {item.is_own_property ? t.own : item.trackable ? t.ready : t.missing}
              </span>
            </button>
          );
        })}
      </div>

      {filteredItems.length === 0 ? (
        <div className="empty-state">
          <X size={18} />
          {t.empty}
        </div>
      ) : null}
    </section>
  );
}
