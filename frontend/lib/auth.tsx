"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api, getToken, setToken } from "./api";

export type Me = { id: string; email: string; full_name?: string; roles: string[] };

type AuthCtx = {
  me: Me | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  logout: () => void;
  hasRole: (...roles: string[]) => boolean;
};

const Ctx = createContext<AuthCtx>({
  me: null,
  loading: true,
  login: async () => {},
  logout: () => {},
  hasRole: () => false,
});

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    if (!getToken()) {
      setMe(null);
      setLoading(false);
      return;
    }
    try {
      const user = await api<Me>("/auth/me");
      setMe(user);
    } catch {
      setToken(null);
      setMe(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const login = useCallback(
    async (email: string, password: string) => {
      const res = await api<{ access_token: string }>("/auth/login", {
        method: "POST",
        body: { email, password },
      });
      setToken(res.access_token);
      await refresh();
    },
    [refresh]
  );

  const logout = useCallback(() => {
    setToken(null);
    setMe(null);
    window.location.href = "/login";
  }, []);

  const hasRole = useCallback(
    (...roles: string[]) => !!me?.roles?.some((r) => roles.includes(r)),
    [me]
  );

  const value = useMemo(
    () => ({ me, loading, login, logout, hasRole }),
    [me, loading, login, logout, hasRole]
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAuth() {
  return useContext(Ctx);
}
