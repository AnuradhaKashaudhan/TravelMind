"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { toast } from "sonner";
import type { Itinerary } from "@/lib/travel";
import { apiRequest, errorMessage } from "@/lib/api";
import { useTripRole } from "@/hooks/use-trip-role";
import { ReplanPreviewActions } from "@/components/replan-preview-actions";
import { RoleSensitiveControls } from "@/components/role-sensitive-controls";

type ChangeKind = "reduce_budget" | "replace_activity" | "change_dates" | "exclude_place";
type ReplanBody =
  | { kind: "reduce_budget"; percent: string }
  | { kind: "reduce_budget"; amount: string }
  | { kind: "replace_activity"; item_id: string; replacement: string }
  | { kind: "change_dates"; start_date: string; end_date: string }
  | { kind: "exclude_place"; place_id: string }
  | { kind: "weather_risk"; day: string };
type ImpactPreview = {
  rerun: string[];
  reused: string[];
  affected_days: number[];
};

function isImpact(value: unknown): value is ImpactPreview {
  if (typeof value !== "object" || value === null) return false;
  return (
    "rerun" in value &&
    Array.isArray(value.rerun) &&
    value.rerun.every((item) => typeof item === "string") &&
    "reused" in value &&
    Array.isArray(value.reused) &&
    value.reused.every((item) => typeof item === "string") &&
    "affected_days" in value &&
    Array.isArray(value.affected_days) &&
    value.affected_days.every((item) => typeof item === "number")
  );
}

export function ReplanControls({
  tripId,
  itinerary,
}: {
  tripId: string;
  itinerary: Itinerary;
}) {
  const router = useRouter();
  const { role, isOwner } = useTripRole(tripId);
  const [kind, setKind] = useState<ChangeKind>("reduce_budget");
  const [percent, setPercent] = useState("20");
  const [amount, setAmount] = useState("");
  const [useAmount, setUseAmount] = useState(false);
  const [itemId, setItemId] = useState("");
  const [replacement, setReplacement] = useState("");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [placeId, setPlaceId] = useState("");
  const [preview, setPreview] = useState<ImpactPreview | null>(null);
  const [previewBody, setPreviewBody] = useState<ReplanBody | null>(null);
  const [weatherProposal, setWeatherProposal] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  const selectableItems = itinerary.days.flatMap((day) =>
    day.items.map((item) => ({
      id: item.id ?? item.title,
      title: item.title,
      placeId: item.place_id ?? "",
    })),
  );
  if (role === "loading") return null;

  function makeBody(): ReplanBody {
    if (kind === "reduce_budget") {
      return useAmount
        ? { kind, amount }
        : { kind, percent };
    }
    if (kind === "replace_activity") {
      return { kind, item_id: itemId, replacement };
    }
    if (kind === "change_dates") {
      return { kind, start_date: startDate, end_date: endDate };
    }
    return { kind, place_id: placeId };
  }

  async function requestPreview(body: ReplanBody): Promise<void> {
    setBusy(true);
    try {
      const result = await apiRequest<unknown>(`/trips/${tripId}/replan/preview`, {
        method: "POST",
        body: JSON.stringify(body),
      });
      if (!isImpact(result)) throw new Error("The server returned an invalid replan preview.");
      setPreviewBody(body);
      setPreview(result);
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }

  async function confirmReplan(): Promise<void> {
    if (!preview || !previewBody) return;
    setBusy(true);
    try {
      const response = await apiRequest<{ run_id: string }>(`/trips/${tripId}/replan`, {
        method: "POST",
        body: JSON.stringify(previewBody),
      });
      toast.success("Replan started.");
      router.push(`/trips/${tripId}/live?run=${response.run_id}`);
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }

  async function checkWeather(): Promise<void> {
    setBusy(true);
    try {
      const proposal = await apiRequest<unknown>(`/trips/${tripId}/weather-check`, { method: "POST" });
      setWeatherProposal(proposal);
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }

  return (
    <RoleSensitiveControls role={isOwner ? "owner" : "viewer"}>
    <section className="panel" aria-labelledby="replan-title">
      <h2 className="text-lg font-semibold text-ink" id="replan-title">Refine your plan</h2>
      <p className="mt-1 text-sm text-slate-600">Preview exactly what will rerun before you confirm any changes.</p>
      <label className="field-label mt-4" htmlFor="replan-kind">Change</label>
      <select className="field-input" id="replan-kind" onChange={(event) => {
        setKind(event.target.value as ChangeKind);
        setPreview(null);
      }} value={kind}>
        <option value="reduce_budget">Reduce budget</option>
        <option value="replace_activity">Replace activity</option>
        <option value="change_dates">Change dates</option>
        <option value="exclude_place">Exclude place</option>
      </select>
      {kind === "reduce_budget" && (
        <div className="mt-3">
          <label className="flex items-center gap-2 text-sm text-slate-600">
            <input checked={useAmount} onChange={(event) => setUseAmount(event.target.checked)} type="checkbox" />
            Use a fixed amount instead of a percentage
          </label>
          <label className="field-label mt-2" htmlFor="budget-reduction">{useAmount ? "Amount to reduce" : "Percent to reduce"}</label>
          <input className="field-input" id="budget-reduction" min="0.01" max={useAmount ? undefined : "99.99"} step="0.01" type="number" value={useAmount ? amount : percent} onChange={(event) => useAmount ? setAmount(event.target.value) : setPercent(event.target.value)} />
        </div>
      )}
      {kind === "replace_activity" && (
        <div className="mt-3 space-y-3">
          <div>
            <label className="field-label" htmlFor="replace-item">Activity to replace</label>
            <select className="field-input" id="replace-item" onChange={(event) => setItemId(event.target.value)} value={itemId}>
              <option value="">Choose an activity</option>
              {selectableItems.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}
            </select>
          </div>
          <div>
            <label className="field-label" htmlFor="replacement-name">Replacement suggestion</label>
            <input className="field-input" id="replacement-name" value={replacement} onChange={(event) => setReplacement(event.target.value)} />
          </div>
        </div>
      )}
      {kind === "change_dates" && (
        <div className="mt-3 grid gap-3 sm:grid-cols-2">
          <div><label className="field-label" htmlFor="replan-start">Start date</label><input className="field-input" id="replan-start" type="date" value={startDate} onChange={(event) => setStartDate(event.target.value)} /></div>
          <div><label className="field-label" htmlFor="replan-end">End date</label><input className="field-input" id="replan-end" type="date" value={endDate} onChange={(event) => setEndDate(event.target.value)} /></div>
        </div>
      )}
      {kind === "exclude_place" && (
        <div className="mt-3">
          <label className="field-label" htmlFor="exclude-place">Place</label>
          <select className="field-input" id="exclude-place" onChange={(event) => setPlaceId(event.target.value)} value={placeId}>
            <option value="">Choose a place</option>
            {selectableItems.filter((item) => item.placeId).map((item) => <option key={item.placeId} value={item.placeId}>{item.title}</option>)}
          </select>
        </div>
      )}
      <ReplanPreviewActions
        busy={busy}
        onConfirm={() => void confirmReplan()}
        onPreview={() => void requestPreview(makeBody())}
        preview={preview}
      />
      <div className="mt-5 border-t border-ink/10 pt-4">
        <button className="text-sm font-semibold text-moss underline" disabled={busy} onClick={() => void checkWeather()} type="button">
          Check weather for replan ideas
        </button>
        {weatherProposal !== null && (
          <div className="mt-3 rounded-xl bg-sand p-3">
            <h3 className="font-semibold text-ink">Weather proposal</h3>
            <pre className="mt-2 max-h-40 overflow-auto whitespace-pre-wrap break-words text-xs text-slate-600">{JSON.stringify(weatherProposal, null, 2)}</pre>
            <button
              className="button-secondary mt-3 w-full"
              disabled={busy || itinerary.days.length === 0}
              onClick={() => {
                const day = itinerary.days[0]?.date;
                if (!day) return;
                const weatherChange: ReplanBody = {
                  kind: "weather_risk",
                  day,
                };
                void requestPreview(weatherChange);
              }}
              type="button"
            >
              Review and apply weather proposal
            </button>
          </div>
        )}
      </div>
    </section>
    </RoleSensitiveControls>
  );
}
