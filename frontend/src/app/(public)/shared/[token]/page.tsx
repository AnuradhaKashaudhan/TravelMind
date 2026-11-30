"use client";

import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { ErrorState, LoadingState } from "@/components/page-state";
import { apiRequest } from "@/lib/api";
import { formatMoney } from "@/lib/money";
import { itinerarySchema } from "@/lib/travel";

type SharedTrip = {
  trip: { title: string; destination: string; origin: string | null };
  version: {
    version: { version_number: number };
    itinerary: Record<string, unknown>;
    budget: Record<string, unknown>;
  } | null;
};

export default function SharedTripPage() {
  const params = useParams<{ token: string }>();
  const query = useQuery({
    queryKey: ["shared-trip", params.token],
    queryFn: () => apiRequest<SharedTrip>(`/shared/${params.token}`),
    retry: false,
  });
  if (query.isLoading) return <main className="mx-auto max-w-5xl px-5 py-12"><LoadingState label="Opening shared trip…" /></main>;
  if (query.error || !query.data) return (
    <main className="mx-auto max-w-xl px-5 py-20">
      <ErrorState message="This shared trip is unavailable or the link has expired." />
      <Link className="mt-5 inline-block text-sm font-semibold text-moss underline" href="/login">Sign in to TravelMind</Link>
    </main>
  );
  const itineraryResult = query.data.version
    ? itinerarySchema.safeParse(query.data.version.itinerary ?? {})
    : null;
  const budget = query.data.version?.budget ?? {};
  return (
    <main className="mx-auto max-w-5xl px-5 py-10">
      <header className="panel">
        <p className="text-sm font-semibold uppercase tracking-wider text-coral">Shared read-only itinerary</p>
        <h1 className="mt-2 text-3xl font-semibold text-ink">{query.data.trip.title}</h1>
        <p className="mt-2 text-slate-600">{query.data.trip.origin ? `${query.data.trip.origin} → ` : ""}{query.data.trip.destination}</p>
        {query.data.version && <p className="mt-2 text-xs text-slate-500">Version {query.data.version.version.version_number}</p>}
      </header>
      {itineraryResult && !itineraryResult.success && (
        <ErrorState message="The shared itinerary could not be validated." />
      )}
      {itineraryResult?.success && <section className="mt-6 space-y-4">
        {itineraryResult.data.days.map((day) => <article className="panel" key={day.day_number}>
          <h2 className="text-xl font-semibold text-ink">Day {day.day_number}{day.date ? ` · ${day.date}` : ""}</h2>
          <ul className="mt-4 space-y-2">{day.items.map((item, index) => <li className="rounded-lg bg-sand p-3" key={item.id ?? `${item.title}-${index}`}>
            <span className="font-medium text-ink">{item.start_time ?? "Flexible"} · {item.title}</span>
            {item.estimated_cost !== undefined && item.estimated_cost !== null && <span className="ml-3 text-sm text-slate-600">{formatMoney(item.estimated_cost, item.currency ?? "USD")}</span>}
          </li>)}</ul>
        </article>)}
      </section>}
      <section className="panel mt-6">
        <h2 className="font-semibold text-ink">Budget summary</h2>
        <p className="mt-2 text-sm text-slate-600">Estimated total: {String(budget.total_estimated ?? "Not provided")}</p>
        <p className="mt-1 text-xs text-slate-500">All travel prices are estimates.</p>
      </section>
    </main>
  );
}
