"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { LogOut, MapPinned, Settings2 } from "lucide-react";
import { useAuth } from "@/components/providers";
import { apiRequest, errorMessage } from "@/lib/api";
import { toast } from "sonner";

export function AppShell({ children }: { children: React.ReactNode }) {
  const { user, logout } = useAuth();
  const [toolsOnline, setToolsOnline] = useState<boolean | null>(null);

  useEffect(() => {
    apiRequest<{ providers: Record<string, { available: boolean }> }>("/tools/status")
      .then(({ providers }) => setToolsOnline(Object.values(providers).some((item) => item.available)))
      .catch(() => setToolsOnline(false));
  }, []);

  async function signOut(): Promise<void> {
    try {
      await logout();
      toast.success("You are signed out.");
    } catch (error) {
      toast.error(errorMessage(error));
    }
  }

  return (
    <div className="min-h-screen">
      <header className="border-b border-ink/10 bg-white/80 backdrop-blur">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-5 py-4">
          <Link className="flex items-center gap-2 font-semibold text-ink" href="/trips">
            <MapPinned className="text-coral" size={21} aria-hidden="true" />
            <span>TravelMind</span>
          </Link>
          <nav className="flex items-center gap-4 text-sm">
            <span className="hidden text-slate-500 sm:inline">{user?.full_name ?? user?.email}</span>
            <span className="inline-flex items-center gap-2 rounded-full bg-sand px-3 py-1.5" aria-label="Travel tools status">
              <span className={`h-2 w-2 rounded-full ${toolsOnline ? "bg-emerald-500" : "bg-amber-500"}`} />
              Tools {toolsOnline === null ? "checking" : toolsOnline ? "online" : "limited"}
            </span>
            <Link aria-label="Settings" className="rounded-md p-2 hover:bg-sand focus-visible:outline focus-visible:outline-2" href="/settings">
              <Settings2 size={18} />
            </Link>
            <button
              aria-label="Log out"
              className="rounded-md p-2 hover:bg-sand focus-visible:outline focus-visible:outline-2"
              onClick={() => void signOut()}
              type="button"
            >
              <LogOut size={18} />
            </button>
          </nav>
        </div>
      </header>
      <main>{children}</main>
    </div>
  );
}
