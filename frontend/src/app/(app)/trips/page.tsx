"use client";

import Link from "next/link";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Archive, Plus } from "lucide-react";
import { toast } from "sonner";
import { api, apiRequest, errorMessage } from "@/lib/api";
import { EmptyState, ErrorState, LoadingState } from "@/components/page-state";

export default function TripsPage() {
  const [status, setStatus] = useState("");
  const [offset, setOffset] = useState(0);
  const trips = useQuery({
    queryKey: ["trips", status, offset],
    queryFn: () => api.listTrips(offset, status || undefined),
  });

  async function archiveTrip(id: string): Promise<void> {
    if (!window.confirm("Archive this trip? You can still view its history.")) return;
    try {
      await apiRequest<void>(`/trips/${id}`, { method: "DELETE" });
      toast.success("Trip archived.");
      await trips.refetch();
    } catch (error) {
      toast.error(errorMessage(error));
    }
  }

  return (
    <div className="mx-auto max-w-7xl px-5 py-10">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-sm font-semibold uppercase tracking-[0.18em] text-coral">Your journeys</p>
          <h1 className="mt-2 text-3xl font-semibold text-ink">Trips</h1>
          <p className="mt-2 text-slate-600">Thoughtful plans, all in one place.</p>
        </div>
        <Link className="button-primary inline-flex items-center gap-2" href="/trips/new">
          <Plus size={18} aria-hidden="true" /> Create a trip
        </Link>
      </div>
      <div className="mt-8 flex items-center justify-between gap-3">
        <label className="text-sm font-medium text-ink" htmlFor="trip-status">Filter by status</label>
        <select
          className="rounded-lg border border-ink/15 bg-white px-3 py-2 text-sm"
          id="trip-status"
          onChange={(event) => {
            setOffset(0);
            setStatus(event.target.value);
          }}
          value={status}
        >
          <option value="">All trips</option>
          {["draft", "planning", "planned", "replanning", "failed", "archived"].map((item) => (
            <option key={item} value={item}>{item}</option>
          ))}
        </select>
      </div>
      {trips.isLoading && <LoadingState label="Gathering your trips…" />}
      {trips.error && <div className="mt-6"><ErrorState message={errorMessage(trips.error)} /></div>}
      {trips.data && trips.data.items.length === 0 && (
        <div className="mt-7">
          <EmptyState title="No trips here yet">
            <Link className="font-semibold text-moss underline" href="/trips/new">Create your first trip</Link>
          </EmptyState>
        </div>
      )}
      {trips.data && trips.data.items.length > 0 && (
        <>
          <ul className="mt-7 grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {trips.data.items.map((trip) => (
              <li className="panel" key={trip.id}>
                <div className="flex items-start justify-between gap-4">
                  <div>
                    <p className="text-xs font-semibold uppercase tracking-wider text-coral">{trip.status}</p>
                    <h2 className="mt-2 text-xl font-semibold text-ink">{trip.title}</h2>
                    <p className="mt-1 text-sm text-slate-600">
                      {trip.origin ? `${trip.origin} → ` : ""}{trip.destination}
                    </p>
                    <p className="mt-3 text-xs text-slate-500">
                      {trip.start_date ?? "Dates to be decided"}{trip.end_date ? ` — ${trip.end_date}` : ""}
                    </p>
                  </div>
                  <span className="rounded-full bg-sand px-3 py-1 text-xs font-medium text-ink">{trip.status}</span>
                </div>
                <div className="mt-6 flex items-center justify-between">
                  <Link className="inline-flex items-center gap-2 text-sm font-semibold text-moss hover:text-ink" href={`/trips/${trip.id}`}>
                    Open trip <ArrowRight size={16} aria-hidden="true" />
                  </Link>
                  {trip.status !== "archived" && (
                    <button
                      aria-label={`Archive ${trip.title}`}
                      className="rounded-lg p-2 text-slate-500 hover:bg-sand hover:text-ink"
                      onClick={() => void archiveTrip(trip.id)}
                      type="button"
                    >
                      <Archive size={17} />
                    </button>
                  )}
                </div>
              </li>
            ))}
          </ul>
          <div className="mt-7 flex justify-end gap-3">
            <button className="button-secondary" disabled={!offset} onClick={() => setOffset(Math.max(0, offset - 20))} type="button">Previous</button>
            <button className="button-secondary" disabled={offset + 20 >= trips.data.total} onClick={() => setOffset(offset + 20)} type="button">Next</button>
          </div>
        </>
      )}
    </div>
  );
}
