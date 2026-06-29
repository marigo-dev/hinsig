"use client";

import { Check, Eye, EyeOff, KeyRound, Loader2, Plus, Power, RotateCcw, Save, Trash2 } from "lucide-react";
import { useState } from "react";
import { useRouter } from "next/navigation";
import type { HotelCatalogItem } from "../lib/api";
import { authHeaders } from "../lib/client-auth";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "/api";

type Draft = {
  name: string;
  star_rating: string;
  quality_score: string;
  trivago_id: string;
  trivago_slug: string;
};

type AdminHotelMappingsProps = {
  items: HotelCatalogItem[];
};

function draftFromItem(item: HotelCatalogItem): Draft {
  return {
    name: item.name,
    star_rating: item.star_rating ? String(item.star_rating) : "",
    quality_score: item.quality_score ? String(item.quality_score) : "",
    trivago_id: item.trivago_id ?? "",
    trivago_slug: item.trivago_slug ?? "",
  };
}

export function AdminHotelMappings({ items }: AdminHotelMappingsProps) {
  const router = useRouter();
  const [adminKey, setAdminKey] = useState("hinsig-admin");
  const [showInactive, setShowInactive] = useState(false);
  const [newHotel, setNewHotel] = useState<Draft>({
    name: "",
    star_rating: "",
    quality_score: "",
    trivago_id: "",
    trivago_slug: "",
  });
  const [drafts, setDrafts] = useState<Record<number, Draft>>(() =>
    Object.fromEntries(items.map((item) => [item.id, draftFromItem(item)])),
  );
  const [savingId, setSavingId] = useState<number | null>(null);
  const [changingId, setChangingId] = useState<number | null>(null);
  const [deletingId, setDeletingId] = useState<number | null>(null);
  const [creating, setCreating] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const editableItems = items.filter((item) => item.is_own_property || showInactive || item.active);

  function updateDraft(id: number, patch: Partial<Draft>) {
    setDrafts((current) => ({
      ...current,
      [id]: { ...current[id], ...patch },
    }));
  }

  function hasAdminKey() {
    if (adminKey.trim()) return true;
    setMessage(null);
    setError("Once admin anahtarini girmen gerekiyor.");
    return false;
  }

  async function saveItem(item: HotelCatalogItem) {
    if (!hasAdminKey()) return;
    const draft = drafts[item.id];
    setSavingId(item.id);
    setMessage(null);
    setError(null);

    try {
      const res = await fetch(`${API_BASE}/setup/hotels/${item.id}/mapping`, {
        method: "PUT",
        headers: authHeaders({
          "Content-Type": "application/json",
          "x-admin-key": adminKey.trim(),
        }),
        body: JSON.stringify({
          name: draft.name,
          star_rating: draft.star_rating ? Number(draft.star_rating) : null,
          quality_score: draft.quality_score ? Number(draft.quality_score) : null,
          trivago_id: draft.trivago_id,
          trivago_slug: draft.trivago_slug,
          active: item.active,
        }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        throw new Error(data.detail ?? data.error ?? `API error ${res.status}`);
      }
      setMessage(`${draft.name} kaydedildi.`);
      router.refresh();
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "Kayit basarisiz.");
    } finally {
      setSavingId(null);
    }
  }

  async function createItem() {
    if (!hasAdminKey()) return;
    setCreating(true);
    setMessage(null);
    setError(null);

    try {
      const res = await fetch(`${API_BASE}/setup/hotels`, {
        method: "POST",
        headers: authHeaders({
          "Content-Type": "application/json",
          "x-admin-key": adminKey.trim(),
        }),
        body: JSON.stringify({
          name: newHotel.name,
          star_rating: newHotel.star_rating ? Number(newHotel.star_rating) : null,
          quality_score: newHotel.quality_score ? Number(newHotel.quality_score) : null,
          trivago_id: newHotel.trivago_id,
          trivago_slug: newHotel.trivago_slug,
        }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        throw new Error(data.detail ?? data.error ?? `API error ${res.status}`);
      }
      setMessage(`${newHotel.name} eklendi.`);
      setNewHotel({ name: "", star_rating: "", quality_score: "", trivago_id: "", trivago_slug: "" });
      router.refresh();
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "Otel eklenemedi.");
    } finally {
      setCreating(false);
    }
  }

  async function changeActive(item: HotelCatalogItem, active: boolean) {
    if (!hasAdminKey()) return;
    setChangingId(item.id);
    setMessage(null);
    setError(null);

    try {
      const res = await fetch(`${API_BASE}/setup/hotels/${item.id}/active`, {
        method: "PATCH",
        headers: authHeaders({
          "Content-Type": "application/json",
          "x-admin-key": adminKey.trim(),
        }),
        body: JSON.stringify({ active }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        throw new Error(data.detail ?? data.error ?? `API error ${res.status}`);
      }
      setMessage(`${item.name} ${active ? "aktif edildi" : "pasife alindi"}.`);
      router.refresh();
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "Durum degistirilemedi.");
    } finally {
      setChangingId(null);
    }
  }

  async function deleteItem(item: HotelCatalogItem) {
    if (!hasAdminKey() || item.is_own_property) return;
    const confirmed = window.confirm(
      `${item.name} kalici olarak silinsin mi?\n\nBu otele ait rakip secimi ve fiyat gecmisi de silinecek.`,
    );
    if (!confirmed) return;

    setDeletingId(item.id);
    setMessage(null);
    setError(null);
    try {
      const res = await fetch(`${API_BASE}/setup/hotels/${item.id}`, {
        method: "DELETE",
        headers: authHeaders({ "x-admin-key": adminKey.trim() }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        throw new Error(data.detail ?? data.error ?? `API error ${res.status}`);
      }
      setMessage(`${item.name} kalici olarak silindi.`);
      setDrafts((current) => {
        const next = { ...current };
        delete next[item.id];
        return next;
      });
      router.refresh();
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "Otel silinemedi.");
    } finally {
      setDeletingId(null);
    }
  }

  return (
    <section className="panel admin-mapping">
      <div className="admin-key-row">
        <label className="admin-key-box">
          <KeyRound size={17} />
          <input
            value={adminKey}
            onChange={(event) => setAdminKey(event.target.value)}
            type="password"
            placeholder="Admin anahtari"
          />
        </label>
        <span className="status-text">
          Bu ekran normal menude gosterilmez; sadece esleme yonetimi icindir.
        </span>
      </div>

      <div className="admin-create-box">
        <input
          className="admin-input name-input"
          value={newHotel.name}
          onChange={(event) => setNewHotel((current) => ({ ...current, name: event.target.value }))}
          placeholder="Yeni otel adi"
        />
        <input
          className="admin-input star-input"
          value={newHotel.star_rating}
          onChange={(event) => setNewHotel((current) => ({ ...current, star_rating: event.target.value }))}
          inputMode="numeric"
          maxLength={1}
          placeholder="*"
        />
        <input
          className="admin-input quality-input"
          value={newHotel.quality_score}
          onChange={(event) => setNewHotel((current) => ({ ...current, quality_score: event.target.value }))}
          inputMode="decimal"
          placeholder="Puan"
          title="Rekabet gucu puani (1-10)"
        />
        <input
          className="admin-input id-input"
          value={newHotel.trivago_id}
          onChange={(event) => setNewHotel((current) => ({ ...current, trivago_id: event.target.value }))}
          placeholder="Trivago ID"
        />
        <input
          className="admin-input slug-input"
          value={newHotel.trivago_slug}
          onChange={(event) => setNewHotel((current) => ({ ...current, trivago_slug: event.target.value }))}
          placeholder="Trivago slug"
        />
        <button
          className="button"
          type="button"
          onClick={createItem}
          disabled={!newHotel.name.trim() || creating}
        >
          {creating ? <Loader2 size={17} className="spin" /> : <Plus size={17} />}
          Yeni otel ekle
        </button>
      </div>

      <div className="admin-list-head">
        <span className="status-text">
          {editableItems.length} otel listeleniyor · {items.filter((item) => !item.is_own_property && !item.active).length} pasif
        </span>
        <small className="admin-quality-help">
          Kalite puani marka, konum, tesis ve misafir tercihini 1-10 araliginda temsil eder.
        </small>
        <button className="button secondary" type="button" onClick={() => setShowInactive((value) => !value)}>
          {showInactive ? <EyeOff size={17} /> : <Eye size={17} />}
          {showInactive ? "Pasifleri gizle" : "Pasifleri goster"}
        </button>
      </div>

      {(message || error) && (
        <div className={error ? "save-message error" : "save-message"}>
          {error ?? message}
        </div>
      )}

      <div className="table-wrap">
        <table className="table admin-table">
          <thead>
            <tr>
              <th>Otel</th>
              <th>Yildiz</th>
              <th>Kalite</th>
              <th>Trivago ID</th>
              <th>Trivago slug</th>
              <th>Durum</th>
              <th>Aktif</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {editableItems.map((item) => {
              const draft = drafts[item.id] ?? draftFromItem(item);
              const complete = Boolean(draft.trivago_id.trim() && draft.trivago_slug.trim());
              return (
                <tr key={item.id} className={!item.active ? "inactive-row" : undefined}>
                  <td>
                    <input
                      className="admin-input name-input"
                      value={draft.name}
                      onChange={(event) => updateDraft(item.id, { name: event.target.value })}
                    />
                  </td>
                  <td>
                    <input
                      className="admin-input star-input"
                      value={draft.star_rating}
                      onChange={(event) => updateDraft(item.id, { star_rating: event.target.value })}
                      inputMode="numeric"
                      maxLength={1}
                    />
                  </td>
                  <td>
                    <input
                      className="admin-input quality-input"
                      value={draft.quality_score}
                      onChange={(event) => updateDraft(item.id, { quality_score: event.target.value })}
                      inputMode="decimal"
                      placeholder="1-10"
                      title="Rekabet gucu puani (1-10)"
                    />
                  </td>
                  <td>
                    <input
                      className="admin-input id-input"
                      value={draft.trivago_id}
                      onChange={(event) => updateDraft(item.id, { trivago_id: event.target.value })}
                      placeholder="100-..."
                    />
                  </td>
                  <td>
                    <input
                      className="admin-input slug-input"
                      value={draft.trivago_slug}
                      onChange={(event) => updateDraft(item.id, { trivago_slug: event.target.value })}
                      placeholder="otel-slug"
                    />
                  </td>
                  <td>
                    <span className={complete ? "badge" : "badge muted-badge"}>
                      {!item.active ? "Pasif" : complete ? "Hazir" : "Eksik"}
                    </span>
                  </td>
                  <td>
                    <div className="admin-row-actions">
                      <button
                        className="icon-button"
                        type="button"
                        onClick={() => changeActive(item, !item.active)}
                        disabled={item.is_own_property || changingId === item.id || deletingId === item.id}
                        title={item.is_own_property ? "Kendi oteliniz aktif kalir" : item.active ? "Pasife al" : "Aktif et"}
                      >
                        {changingId === item.id ? (
                          <Loader2 size={16} className="spin" />
                        ) : item.active ? (
                          <Power size={16} />
                        ) : (
                          <RotateCcw size={16} />
                        )}
                      </button>
                      <button
                        className="icon-button danger"
                        type="button"
                        onClick={() => deleteItem(item)}
                        disabled={item.is_own_property || deletingId === item.id}
                        title={item.is_own_property ? "Kendi oteliniz silinemez" : "Kalici olarak sil"}
                        aria-label={`${item.name} otelini sil`}
                      >
                        {deletingId === item.id ? <Loader2 size={16} className="spin" /> : <Trash2 size={16} />}
                      </button>
                    </div>
                  </td>
                  <td>
                    <button
                      className="icon-button"
                      type="button"
                      onClick={() => saveItem(item)}
                      disabled={savingId === item.id}
                      title="Kaydet"
                    >
                      {savingId === item.id ? (
                        <Loader2 size={16} className="spin" />
                      ) : complete ? (
                        <Check size={16} />
                      ) : (
                        <Save size={16} />
                      )}
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
