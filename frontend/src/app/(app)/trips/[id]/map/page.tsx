"use client";

import dynamic from "next/dynamic";
import { useParams } from "next/navigation";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { TripWorkspace } from "@/components/trip-workspace";
import { ErrorState, LoadingState } from "@/components/page-state";
import { api, errorMessage } from "@/lib/api";
import { itinerarySchema } from "@/lib/travel";

const TripMap = dynamic(() => import("@/components/trip-map").then((module) => module.TripMap), {
  ssr: false,
  loading: () => <LoadingState label="Loading the map…" />,
});

export default function TripMapPage() {
  const params = useParams<{ id: string }>();
  const tripId = params.id;
  const [dayFilter, setDayFilter] = useState("");
  const versions = useQuery({ queryKey: ["versions", tripId], queryFn: () => api.getVersions(tripId) });
  const latest = versions.data?.[0];
  const detail = useQuery({
    queryKey: ["version", tripId, latest?.version_number],
    queryFn: () => api.getVersion(tripId, latest?.version_number ?? 0),
    enabled: Boolean(latest),
  });
  return (
    <TripWorkspace active="/map">
      {(versions.isLoading || detail.isLoading) && <LoadingState label="Preparing your map…" />}
      {(versions.error || detail.error) && <ErrorState message={errorMessage(versions.error ?? detail.error)} />}
      {detail.data && (() => {
        const result = itinerarySchema.safeParse(detail.data.itinerary ?? {});
        if (!result.success) {
          return (
            <ErrorState
              message={
                process.env.NODE_ENV === "development"
                  ? result.error.message
                  : "Itinerary data could not be validated."
              }
            />
          );
        }
        const itinerary = result.data;
        return (
          <>
            <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
              <p className="text-sm text-slate-600">Stops are connected in itinerary order using straight lines.</p>
              <label className="text-sm font-medium text-ink" htmlFor="day-filter">
                Show day
                <select className="ml-2 rounded-lg border border-ink/15 bg-white px-3 py-2" id="day-filter" onChange={(event) => setDayFilter(event.target.value)} value={dayFilter}>
                  <option value="">All days</option>
                  {itinerary.days.map((day) => <option key={day.day_number} value={day.day_number}>Day {day.day_number}</option>)}
                </select>
              </label>
            </div>
            <TripMap dayFilter={dayFilter ? Number(dayFilter) : null} itinerary={itinerary} />
          </>
        );
      })()}
      {versions.data && versions.data.length === 0 && <p className="panel text-sm text-slate-600">Plan this trip to see its map.</p>}
    </TripWorkspace>
  );
}
