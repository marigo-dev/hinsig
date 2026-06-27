"use client";

import { Check, Loader2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import type { Locale } from "../lib/i18n";
import { authHeaders } from "../lib/client-auth";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "/api";

export function ConfirmImportButton({ importId, locale }: { importId: number; locale: Locale }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const tr = locale === "tr";

  async function confirm() {
    setBusy(true);
    try {
      await fetch(`${API_BASE}/imports/${importId}/confirm`, { method: "POST", headers: authHeaders() });
      router.refresh();
    } finally {
      setBusy(false);
    }
  }

  return (
    <button className="button secondary" type="button" onClick={confirm} disabled={busy}>
      {busy ? <Loader2 size={15} className="spin" /> : <Check size={15} />}
      {tr ? "Onayla" : "Confirm"}
    </button>
  );
}
