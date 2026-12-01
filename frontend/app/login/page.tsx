"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/lib/auth";
import { useTheme } from "@/components/theme";

const DEMO_USERS = [
  ["ceo@tkc-demo.ae", "CEO"],
  ["manager@tkc-demo.ae", "RIS Manager"],
  ["operator@tkc-demo.ae", "Operations"],
  ["finance@tkc-demo.ae", "Finance"],
  ["admin@tkc-demo.ae", "Admin"],
  ["qa@tkc-demo.ae", "QA Reviewer"],
  ["linguist@tkc-demo.ae", "Linguist"],
];

export default function LoginPage() {
  const { login } = useAuth();
  const router = useRouter();
  const { dark, toggle } = useTheme();
  const [email, setEmail] = useState("ceo@tkc-demo.ae");
  const [password, setPassword] = useState("Demo#Pass1");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (e?: React.FormEvent) => {
    e?.preventDefault();
    setBusy(true);
    setError("");
    try {
      await login(email, password);
      router.replace("/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grid min-h-screen bg-slate-50 dark:bg-slate-950 lg:grid-cols-2">
      <div className="relative hidden overflow-hidden bg-gradient-to-br from-brand-800 via-brand-700 to-brand-500 lg:block">
        <div className="absolute inset-0 opacity-20 [background-image:radial-gradient(circle_at_20%_20%,white_1px,transparent_1px)] [background-size:32px_32px]" />
        <div className="relative flex h-full flex-col justify-between p-12 text-white">
          <div className="flex items-center gap-3">
            <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-white/10 font-bold backdrop-blur">RN</div>
            <div>
              <p className="text-lg font-semibold">RIS Nexus</p>
              <p className="text-xs text-white/60">The Kreative Company · Dubai</p>
            </div>
          </div>
          <div className="max-w-md">
            <h1 className="text-4xl font-semibold leading-tight">
              Every booking, device, result and dirham — one system of record.
            </h1>
            <p className="mt-4 text-sm leading-relaxed text-white/70">
              Outlook-native booking intake, IANA-aware scheduling, device health, RTA result
              matching, three-failure investigations and the quarterly payment cycle engine —
              with maker-checker finance controls throughout.
            </p>
          </div>
          <p className="text-xs text-white/40">Demonstration environment · synthetic data · mock integrations</p>
        </div>
      </div>

      <div className="flex items-center justify-center px-6 py-12">
        <div className="w-full max-w-sm">
          <div className="mb-8 flex items-center justify-between">
            <div className="flex items-center gap-2 lg:hidden">
              <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-brand-600 to-brand-400 text-xs font-bold text-white">RN</div>
              <span className="font-semibold">RIS Nexus</span>
            </div>
            <button onClick={toggle} className="ml-auto text-slate-400 hover:text-slate-600 dark:hover:text-slate-200">
              {dark ? "☀" : "☾"}
            </button>
          </div>
          <h2 className="text-2xl font-semibold text-slate-900 dark:text-white">Sign in</h2>
          <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
            Demo accounts use password <code className="rounded bg-slate-100 px-1 py-0.5 text-xs dark:bg-slate-800">Demo#Pass1</code>
          </p>
          <form onSubmit={submit} className="mt-6 space-y-4">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">Email</label>
              <input
                value={email} onChange={(e) => setEmail(e.target.value)} type="email" required
                className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2.5 text-sm outline-none transition focus:border-brand-500 focus:ring-2 focus:ring-brand-500/20 dark:border-slate-700 dark:bg-slate-900 dark:text-white"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">Password</label>
              <input
                value={password} onChange={(e) => setPassword(e.target.value)} type="password" required
                className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2.5 text-sm outline-none transition focus:border-brand-500 focus:ring-2 focus:ring-brand-500/20 dark:border-slate-700 dark:bg-slate-900 dark:text-white"
              />
            </div>
            {error && (
              <p className="rounded-lg bg-red-50 px-3 py-2 text-xs text-red-700 ring-1 ring-inset ring-red-600/10 dark:bg-red-500/10 dark:text-red-400">
                {error}
              </p>
            )}
            <button
              type="submit" disabled={busy}
              className="w-full rounded-lg bg-brand-600 py-2.5 text-sm font-medium text-white shadow-sm transition hover:bg-brand-500 disabled:opacity-50"
            >
              {busy ? "Signing in…" : "Sign in"}
            </button>
          </form>
          <div className="mt-8">
            <p className="mb-2 text-[11px] uppercase tracking-wide text-slate-400">One-click demo roles</p>
            <div className="grid grid-cols-2 gap-2">
              {DEMO_USERS.map(([mail, label]) => (
                <button
                  key={mail}
                  onClick={() => { setEmail(mail); setPassword("Demo#Pass1"); }}
                  className={`rounded-lg border px-3 py-2 text-left text-xs transition ${
                    email === mail
                      ? "border-brand-400 bg-brand-50 text-brand-700 dark:border-brand-500/40 dark:bg-brand-500/10 dark:text-brand-300"
                      : "border-slate-200 text-slate-600 hover:border-brand-300 dark:border-slate-700 dark:text-slate-300"
                  }`}
                >
                  {label}
                  <span className="block truncate text-[10px] text-slate-400">{mail}</span>
                </button>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
