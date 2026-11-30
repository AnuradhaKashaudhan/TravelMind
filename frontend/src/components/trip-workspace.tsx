"use client";

import { useQuery } from "@tanstack/react-query";
import { useParams } from "next/navigation";
import { api, errorMessage } from "@/lib/api";
import { ErrorState, LoadingState } from "@/components/page-state";
import { TripHeader } from "@/components/trip-header";

export function TripWorkspace({
  active,
  children,
}: {
  active: string;
  children: React.ReactNode | ((tripId: string) => React.ReactNode);
}) {
  const params = useParams<{ id: string }>();
  const tripId = params.id;
  const trip = useQuery({ queryKey: ["trip", tripId], queryFn: () => api.getTrip(tripId) });
  if (trip.isLoading) return <div className="mx-auto max-w-7xl px-5 py-10"><LoadingState label="Loading your trip…" /></div>;
  if (trip.error || !trip.data) {
    return <div className="mx-auto max-w-7xl px-5 py-10"><ErrorState message={errorMessage(trip.error)} /></div>;
  }
  return (
    <div className="mx-auto max-w-7xl px-5 py-10">
      <TripHeader active={active} trip={trip.data} />
      <div className="mt-7">{typeof children === "function" ? children(tripId) : children}</div>
    </div>
  );
}
