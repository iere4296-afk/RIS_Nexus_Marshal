"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";
import { useAuth } from "@/lib/auth";
import { ThemeToggle } from "./theme";
import CommandPalette from "./CommandPalette";

const NAV: { href: string; label: string; icon: string; roles?: string[] }[] = [
  { href: "/", label: "Dashboard", icon: "◈" },
  { href: "/bookings", label: "Bookings", icon: "✉" },
  { href: "/students", label: "Students", icon: "◉" },
  { href: "/exams", label: "Exams & Schedule", icon: "▤" },
  { href: "/linguists", label: "Linguists", icon: "⚑" },
  { href: "/devices", label: "Devices", icon: "◈" },
  { href: "/quality", label: "Quality", icon: "♪" },
  { href: "/results", label: "Results", icon: "✓" },
  { href: "/finance", label: "Finance", icon: "₳", roles: ["CEO", "FINANCE", "ADMIN"] },
  { href: "/portal", label: "My Portal", icon: "☺", roles: ["LINGUIST"] },
  { href: "/admin", label: "Administration", icon: "⚙", roles: ["CEO", "ADMIN", "RIS_MANAGER"] },
];

export default function Shell({ children }: { children: React.ReactNode }) {
  const { me, loading, logout } = useAuth();
  const pathname = usePathname();
  const router = useRouter();

  useEffect(() => {
    if (!loading && !me) router.replace("/login");
  }, [loading, me, router]);

  if (loading || !me) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 dark:bg-slate-950">
        <span className="h-8 w-8 animate-spin rounded-full border-2 border-slate-300 border-t-brand-500" />
      </div>
    );
  }

  const visible = NAV.filter((n) => !n.roles || n.roles.some((r) => me.roles.includes(r)));

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900 dark:bg-slate-950 dark:text-slate-100">
      <CommandPalette />
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-60 flex-col border-r border-slate-200 bg-white/80 backdrop-blur lg:flex dark:border-slate-800/80 dark:bg-slate-900/60">
        <div className="flex items-center gap-2.5 px-5 py-5">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-brand-600 to-brand-400 text-sm font-bold text-white shadow-glow">
            RN
          </div>
          <div>
            <p className="text-sm font-semibold leading-tight">RIS Nexus</p>
            <p className="text-[10px] uppercase tracking-widest text-slate-400">The Kreative Co.</p>
          </div>
        </div>
        <nav className="flex-1 space-y-0.5 overflow-y-auto px-3 py-2">
          {visible.map((n) => {
            const active = n.href === "/" ? pathname === "/" : pathname.startsWith(n.href);
            return (
              <Link
                key={n.href}
                href={n.href}
                className={`flex items-center gap-3 rounded-xl px-3 py-2 text-sm transition ${
                  active
                    ? "bg-brand-50 font-medium text-brand-700 dark:bg-brand-500/10 dark:text-brand-300"
                    : "text-slate-600 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-slate-800/60"
                }`}
              >
                <span className="w-4 text-center opacity-70">{n.icon}</span>
                {n.label}
              </Link>
            );
          })}
        </nav>
        <div className="border-t border-slate-100 px-4 py-3 dark:border-slate-800">
          <button
            onClick={() => router.push("/admin")}
            className="mb-2 w-full rounded-lg border border-dashed border-slate-300 px-3 py-2 text-left text-xs text-slate-500 hover:border-brand-400 hover:text-brand-600 dark:border-slate-700 dark:text-slate-400"
          >
            ⌘K — command palette
          </button>
          <div className="flex items-center justify-between">
            <div className="min-w-0">
              <p className="truncate text-xs font-medium">{me.full_name || me.email}</p>
              <p className="truncate text-[10px] text-slate-400">{me.roles.join(", ")}</p>
            </div>
            <button onClick={logout} title="Sign out" className="text-slate-400 hover:text-red-500">⏻</button>
          </div>
        </div>
      </aside>
      <div className="lg:pl-60">
        <header className="sticky top-0 z-20 flex items-center justify-between gap-4 border-b border-slate-200 bg-white/70 px-6 py-3 backdrop-blur dark:border-slate-800 dark:bg-slate-950/70">
          <div className="flex items-center gap-3 lg:hidden">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-brand-600 to-brand-400 text-xs font-bold text-white">RN</div>
            <span className="text-sm font-semibold">RIS Nexus</span>
          </div>
          <div className="hidden text-xs text-slate-400 lg:block">
            {me.roles.join(" · ")}
          </div>
          <div className="flex items-center gap-2">
            <span className="hidden rounded-full bg-emerald-50 px-2.5 py-1 text-[11px] font-medium text-emerald-700 ring-1 ring-inset ring-emerald-600/20 sm:inline dark:bg-emerald-500/10 dark:text-emerald-400">
              Demo mode — mock integrations
            </span>
            <ThemeToggle />
          </div>
        </header>
        <main className="mx-auto max-w-7xl px-6 py-8">{children}</main>
      </div>
    </div>
  );
}
