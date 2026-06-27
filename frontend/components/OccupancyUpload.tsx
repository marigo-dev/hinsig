"use client";

import { CheckCircle2, FileUp, Loader2, XCircle } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { authHeaders } from "../lib/client-auth";
import { copy, type Locale } from "../lib/i18n";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "/api";

type UploadResult = {
  ok: boolean;
  filename?: string;
  parser?: string;
  source_format?: string;
  ai_confidence?: number | null;
  parsed?: number;
  saved?: number;
  errors?: number;
  warnings?: string[];
  error?: string;
};

export function OccupancyUpload({ locale }: { locale: Locale }) {
  const router = useRouter();
  const t = copy[locale].upload;
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<UploadResult | null>(null);

  async function upload() {
    if (!file) return;
    setBusy(true);
    setResult(null);
    try {
      const form = new FormData();
      form.append("file", file);
      const res = await fetch(`${API_BASE}/occupancy/upload`, {
        method: "POST",
        body: form,
        headers: authHeaders(),
      });
      const data = (await res.json()) as UploadResult;
      setResult(data);
      if (data.ok) {
        router.refresh();
      }
    } catch (err) {
      setResult({ ok: false, error: err instanceof Error ? err.message : t.uploadError });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="upload-box">
      <label className="file-picker">
        <FileUp size={20} />
        <span>{file ? file.name : t.choose}</span>
        <input
          type="file"
          accept="application/pdf,.pdf"
          onChange={(event) => setFile(event.target.files?.[0] ?? null)}
          disabled={busy}
        />
      </label>
      <button className="button" type="button" onClick={upload} disabled={!file || busy}>
        {busy ? <Loader2 size={16} className="spin" /> : <FileUp size={16} />}
        {t.button}
      </button>
      {result ? (
        <div className={`upload-result ${result.ok ? "success" : "error"}`}>
          {result.ok ? <CheckCircle2 size={16} /> : <XCircle size={16} />}
          <span>
            {result.ok
              ? `${result.saved ?? 0} ${t.uploaded} (${result.parsed ?? 0} ${t.parsed}${
                  result.parser === "ai_pdf" ? `, ${t.aiParsed}` : ""
                }).`
              : result.error ?? t.failed}
          </span>
        </div>
      ) : null}
    </div>
  );
}
