"use client";

import { LogIn, Loader2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "/api";

export function LoginForm() {
  const router = useRouter();
  const [email, setEmail] = useState("admin@hinsig.local");
  const [password, setPassword] = useState("hinsig-admin");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function login() {
    setBusy(true);
    setMessage(null);
    setError(null);
    try {
      const res = await fetch(`${API_BASE}/auth/login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, password, tenant_id: 1 }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) throw new Error(data.error ?? `HTTP ${res.status}`);
      window.localStorage.setItem("hinsig_token", data.token);
      document.cookie = `hinsig_token=${data.token}; path=/; max-age=1209600; SameSite=Lax`;
      setMessage(`Logged in as ${data.user.email}`);
      setTimeout(() => router.push("/"), 400);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "Login failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel login-panel">
      <div className="settings-grid">
        <label className="field">
          <span>Email</span>
          <input value={email} onChange={(event) => setEmail(event.target.value)} />
        </label>
        <label className="field">
          <span>Password</span>
          <input type="password" value={password} onChange={(event) => setPassword(event.target.value)} />
        </label>
      </div>
      {(message || error) ? <div className={error ? "save-message error" : "save-message"}>{error ?? message}</div> : null}
      <button className="button" type="button" onClick={login} disabled={busy}>
        {busy ? <Loader2 size={16} className="spin" /> : <LogIn size={16} />}
        Login
      </button>
    </section>
  );
}
