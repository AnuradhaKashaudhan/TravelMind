"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { useParams } from "next/navigation";
import { ArrowRight, CalendarDays, CircleDollarSign, Map } from "lucide-react";
import { TripWorkspace } from "@/components/trip-workspace";
import { ErrorState, LoadingState } from "@/components/page-state";
import { api, errorMessage } from "@/lib/api";
import { formatMoney } from "@/lib/money";

export default function TripOverviewPage() {
  const params = useParams<{ id: string }>();
  const tripId = params.id;
  const versions = useQuery({ queryKey: ["versions", tripId], queryFn: () => api.getVersions(tripId) });
  const latest = versions.data?.[0];
  return (
    <TripWorkspace active="">
      {(id) => (
        <>
          {versions.isLoading && <LoadingState label="Loading your trip overview…" />}
          {versions.error && <ErrorState message={errorMessage(versions.error)} />}
          <div className="grid gap-5 lg:grid-cols-[1.4fr_0.8fr]">
            <section className="panel">
              <p className="text-sm font-semibold text-coral">Plan snapshot</p>
              <h2 className="mt-2 text-xl font-semibold text-ink">
                {latest ? `Version ${latest.version_number}` : "Ready when you are"}
              </h2>
              <p className="mt-2 text-sm text-slate-600">
                {latest?.change_reason ?? "Start a planning run to create your first itinerary and budget."}
              </p>
              <div className="mt-6 flex flex-wrap gap-3">
                <Link className="button-primary inline-flex items-center gap-2" href={`/trips/${id}/live`}>
                  View live run <ArrowRight size={16} aria-hidden="true" />
                </Link>
                <Link className="button-secondary inline-flex items-center gap-2" href={`/trips/${id}/itinerary`}>
                  <CalendarDays size={16} /> Itinerary
                </Link>
              </div>
            </section>
            <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-1">
              <article className="panel">
                <Map className="text-coral" size={20} aria-hidden="true" />
                <h2 className="mt-3 font-semibold text-ink">Explore the plan</h2>
                <Link className="mt-2 inline-flex items-center gap-2 text-sm font-semibold text-moss underline" href={`/trips/${id}/map`}>Open map <ArrowRight size={14} /></Link>
              </article>
              <article className="panel">
                <CircleDollarSign className="text-coral" size={20} aria-hidden="true" />
                <h2 className="mt-3 font-semibold text-ink">Budget guide</h2>
                <p className="mt-1 text-sm text-slate-600">
                  {latest ? `Current version ${latest.version_number}` : formatMoney(0)}
                </p>
                <Link className="mt-2 inline-flex items-center gap-2 text-sm font-semibold text-moss underline" href={`/trips/${id}/budget`}>Review budget <ArrowRight size={14} /></Link>
              </article>
            </section>
          </div>
        </>
      )}
    </TripWorkspace>
  );
}
