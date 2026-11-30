"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Toaster } from "sonner";
import { apiRequest, getRefreshToken, saveRefreshToken, setAccessToken, type User } from "@/lib/api";

type AuthContextValue = {
  user: User | null;
  ready: boolean;
  acceptSession: (user: User, accessToken: string, refreshToken: string) => void;
  logout: () => Promise<void>;
};

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(false);

  const acceptSession = useCallback(
    (profile: User, accessToken: string, refreshToken: string) => {
      setAccessToken(accessToken);
      saveRefreshToken(refreshToken);
      setUser(profile);
      setReady(true);
    },
    [],
  );

  const logout = useCallback(async () => {
    const refresh = getRefreshToken();
    try {
      if (refresh) {
        await apiRequest<void>("/auth/logout", {
          method: "POST",
          body: JSON.stringify({ refresh_token: refresh }),
        });
      }
    } finally {
      setAccessToken(null);
      saveRefreshToken(null);
      setUser(null);
      setReady(true);
    }
  }, []);

  useEffect(() => {
    let active = true;
    const onExpired = () => {
      setUser(null);
      setReady(true);
    };
    window.addEventListener("travelmind:auth-expired", onExpired);
    if (getRefreshToken()) {
      apiRequest<User>("/auth/me")
        .then((profile) => {
          if (active) setUser(profile);
        })
        .catch(() => {
          if (active) setUser(null);
        })
        .finally(() => {
          if (active) setReady(true);
        });
    } else {
      setReady(true);
    }
    return () => {
      active = false;
      window.removeEventListener("travelmind:auth-expired", onExpired);
    };
  }, []);

  const value = useMemo(
    () => ({ user, ready, acceptSession, logout }),
    [user, ready, acceptSession, logout],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth must be used within AuthProvider");
  return value;
}

export function Providers({ children }: { children: ReactNode }) {
  const [queryClient] = useState(() => new QueryClient());
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        {children}
        <Toaster position="top-right" richColors />
      </AuthProvider>
    </QueryClientProvider>
  );
}
