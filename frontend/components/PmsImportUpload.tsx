"use client";

import { CheckCircle2, FileUp, Loader2, XCircle } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { authHeaders } from "../lib/client-auth";
import type { Locale } from "../lib/i18n";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "/api";

type UploadResult = {
  ok: boolean;
  import_id?: number;
  parser?: string;
  parsed?: number;
  status?: string;
  error?: string;
};

export function PmsImportUpload({ locale }: { locale: Locale }) {
  const router = useRouter();
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<UploadResult | null>(null);
  const tr = locale === "tr";

  async function upload() {
    if (!file) return;
    setBusy(true);
    setResult(null);
    try {
      const form = new FormData();
      form.append("file", file);
      const res = await fetch(`${API_BASE}/imports/pms`, { method: "POST", body: form, headers: authHeaders() });
      const data = (await res.json()) as UploadResult;
      setResult(data);
      if (data.ok) router.refresh();
    } catch (exc) {
      setResult({ ok: false, error: exc instanceof Error ? exc.message : tr ? "Yüklenemedi" : "Upload failed" });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="upload-box">
      <label className="file-picker">
        <FileUp size={20} />
        <span>{file ? file.name : tr ? "PDF / Excel / CSV raporu seç" : "Choose PDF / Excel / CSV report"}</span>
        <input
          type="file"
          accept="application/pdf,.pdf,.xlsx,.csv,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
          onChange={(event) => setFile(event.target.files?.[0] ?? null)}
          disabled={busy}
        />
      </label>
      <button className="button" type="button" onClick={upload} disabled={!file || busy}>
        {busy ? <Loader2 size={16} className="spin" /> : <FileUp size={16} />}
        {tr ? "Import Oluştur" : "Create Import"}
      </button>
      {result ? (
        <div className={`upload-result ${result.ok ? "success" : "error"}`}>
          {result.ok ? <CheckCircle2 size={16} /> : <XCircle size={16} />}
          <span>
            {result.ok
              ? tr
                ? `Import #${result.import_id} oluşturuldu (${result.parsed ?? 0} satır, ${result.parser}).`
                : `Import #${result.import_id} created (${result.parsed ?? 0} rows, ${result.parser}).`
              : result.error ?? (tr ? "Rapor okunamadı." : "Report could not be read.")}
          </span>
        </div>
      ) : null}
    </div>
  );
}
