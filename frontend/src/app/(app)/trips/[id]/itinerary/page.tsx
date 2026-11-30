"use client";

import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { TripWorkspace } from "@/components/trip-workspace";
import { ErrorState, LoadingState } from "@/components/page-state";
import { ReplanControls } from "@/components/replan-controls";
import { api, errorMessage } from "@/lib/api";
import { itinerarySchema, validationSchema } from "@/lib/travel";
import { formatMoney } from "@/lib/money";

function timingDetails(metadata: Record<string, unknown>): string[] {
  return ["arrival", "departure", "check_in", "check_out"].flatMap((key) => {
    const value = metadata[key];
    return typeof value === "string" ? [value] : [];
  });
}

export default function ItineraryPage() {
  const params = useParams<{ id: string }>();
  const tripId = params.id;
  const versions = useQuery({ queryKey: ["versions", tripId], queryFn: () => api.getVersions(tripId) });
  const latest = versions.data?.[0];
  const detail = useQuery({
    queryKey: ["version", tripId, latest?.version_number],
    queryFn: () => api.getVersion(tripId, latest?.version_number ?? 0),
    enabled: Boolean(latest),
  });
  return (
    <TripWorkspace active="/itinerary">
      {tripId && (versions.isLoading || detail.isLoading) && <LoadingState label="Loading the itinerary…" />}
      {(versions.error || detail.error) && <ErrorState message={errorMessage(versions.error ?? detail.error)} />}
      {detail.data && (() => {
        const itineraryResult = itinerarySchema.safeParse(detail.data.itinerary ?? {});
        if (!itineraryResult.success) {
          return (
            <ErrorState
              message={
                process.env.NODE_ENV === "development"
                  ? itineraryResult.error.message
                  : "Itinerary data could not be validated."
              }
            />
          );
        }
        const parsed = itineraryResult.data;
        const validationResult = validationSchema.safeParse(detail.data.validation ?? {});
        return (
          <div className="grid gap-5 xl:grid-cols-[1fr_0.38fr]">
            <section className="space-y-4">
              {parsed.days.length === 0 && (
                <p className="panel text-sm text-slate-600">No itinerary days are available yet.</p>
              )}
              {parsed.days.map((day) => (
                <article className="panel" key={day.day_number}>
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <h2 className="text-xl font-semibold text-ink">Day {day.day_number}</h2>
                    {day.date
                      ? <time className="text-sm text-slate-500" dateTime={day.date}>{day.date}</time>
                      : <span className="text-sm text-slate-500">Date not set</span>}
                  </div>
                  {day.summary && <p className="mt-1 text-sm text-slate-600">{day.summary}</p>}
                  <ol className="mt-5 space-y-3">
                    {day.items.map((item, index) => (
                      <li className="flex gap-3 rounded-xl bg-sand/70 p-4" key={item.id ?? `${item.title}-${index}`}>
                        <span className="min-w-16 text-sm font-semibold text-moss">{item.start_time ?? "Flexible"}</span>
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <h3 className="font-semibold text-ink">{item.title}</h3>
                            <span className="rounded-full bg-white px-2 py-0.5 text-xs capitalize text-slate-600">{item.item_type}</span>
                            {item.verified === false && <span className="badge-warning">Unverified</span>}
                            {item.tentative && <span className="badge-warning">Tentative</span>}
                            {item.is_estimate && <span className="text-xs text-slate-500">Estimate</span>}
                          </div>
                          {item.description && <p className="mt-1 text-sm text-slate-600">{item.description}</p>}
                          {item.weather_risk_warning && <p className="mt-2 text-sm text-amber-800">Weather risk: {item.weather_risk_warning}</p>}
                          {timingDetails(item.metadata).length > 0 && (
                            <p className="mt-2 text-xs text-slate-600">
                              {timingDetails(item.metadata).join(" · ")}
                            </p>
                          )}
                        </div>
                        {item.estimated_cost !== undefined && item.estimated_cost !== null && (
                          <span className="text-sm font-medium text-ink">{formatMoney(item.estimated_cost, item.currency ?? "USD")}</span>
                        )}
                      </li>
                    ))}
                    {day.items.length === 0 && <li className="text-sm text-slate-500">No items scheduled for this day.</li>}
                  </ol>
                </article>
              ))}
            </section>
            <aside className="space-y-5">
              <section className="panel">
                <h2 className="text-lg font-semibold text-ink">Validation report</h2>
                {!validationResult.success
                  ? <p className="mt-2 text-sm text-slate-500">Validation findings are unavailable.</p>
                  : validationResult.data.issues.length === 0
                    ? <p className="mt-2 text-sm text-slate-500">No validation findings.</p>
                    : validationResult.data.issues.map((issue, index) => (
                        <div className="mt-3 rounded-lg bg-sand p-3" key={`${issue.type}-${index}`}>
                          <p className="text-xs font-semibold uppercase text-coral">{issue.severity}</p>
                          <p className="mt-1 text-sm text-ink">{issue.message}</p>
                          {issue.suggested_fix && <p className="mt-1 text-xs text-slate-600">Suggestion: {issue.suggested_fix}</p>}
                        </div>
                      ))}
              </section>
              <ReplanControls itinerary={parsed} tripId={tripId} />
            </aside>
          </div>
        );
      })()}
      {versions.data && versions.data.length === 0 && (
        <div className="panel text-sm text-slate-600">No itinerary yet. Start planning from the trip overview.</div>
      )}
    </TripWorkspace>
  );
}
