"use client";

import { useEffect, type ReactNode } from "react";
import { useAuth } from "@/components/providers";

export function AuthGuard({ children }: { children: ReactNode }) {
  const { user, ready } = useAuth();

  useEffect(() => {
    if (ready && !user) window.location.replace("/login");
  }, [ready, user]);

  if (!ready || !user) {
    return (
      <main className="mx-auto max-w-6xl px-6 py-16" aria-live="polite">
        <div className="skeleton h-8 w-56" />
        <p className="mt-4 text-sm text-slate-500">Checking your session…</p>
      </main>
    );
  }
  return <>{children}</>;
}
