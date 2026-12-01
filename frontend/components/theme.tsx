"use client";

import { useEffect, useState } from "react";

export function useTheme() {
  const [dark, setDark] = useState<boolean | null>(null);

  useEffect(() => {
    const stored = window.localStorage.getItem("ris.theme");
    const prefers = window.matchMedia("(prefers-color-scheme: dark)").matches;
    const isDark = stored ? stored === "dark" : prefers;
    setDark(isDark);
    document.documentElement.classList.toggle("dark", isDark);
  }, []);

  const toggle = () => {
    setDark((d) => {
      const next = !d;
      document.documentElement.classList.toggle("dark", next);
      window.localStorage.setItem("ris.theme", next ? "dark" : "light");
      return next;
    });
  };

  return { dark: dark === true, toggle, ready: dark !== null };
}

export function ThemeToggle() {
  const { dark, toggle, ready } = useTheme();
  if (!ready) return <div className="h-9 w-9" />;
  return (
    <button
      onClick={toggle}
      title={dark ? "Switch to light" : "Switch to dark"}
      className="flex h-9 w-9 items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-500 transition hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-400 dark:hover:bg-slate-800"
    >
      {dark ? "☀" : "☾"}
    </button>
  );
}
