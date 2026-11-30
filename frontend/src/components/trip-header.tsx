import { TripTabs } from "@/components/trip-tabs";
import type { Trip } from "@/lib/api";

export function TripHeader({
  trip,
  active,
}: {
  trip: Trip;
  active: string;
}) {
  return (
    <div>
      <p className="text-sm font-semibold uppercase tracking-[0.18em] text-coral">{trip.status}</p>
      <h1 className="mt-2 text-3xl font-semibold text-ink">{trip.title}</h1>
      <p className="mt-2 text-slate-600">
        {trip.origin ? `${trip.origin} → ` : ""}{trip.destination}
        {trip.start_date ? ` · ${trip.start_date}` : ""}
        {trip.end_date ? ` — ${trip.end_date}` : ""}
      </p>
      <TripTabs active={active} tripId={trip.id} />
    </div>
  );
}
