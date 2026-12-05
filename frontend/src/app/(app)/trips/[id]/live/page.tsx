"use client";

import { useEffect, useMemo, useState } from "react";
import { useParams, useSearchParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import { z } from "zod";
import { TripWorkspace } from "@/components/trip-workspace";
import { ErrorState, LoadingState } from "@/components/page-state";
import { useRunStream } from "@/hooks/use-run-stream";
import type { RunEvent } from "@/hooks/use-run-stream";
import { api, apiRequest, errorMessage } from "@/lib/api";
import { taskMetrics } from "@/lib/run-metrics";

const runSchema = z.object({
  run_id: z.string(),
  status: z.string(),
  task_states: z.record(z.string(), z.unknown()).nullish().transform((value) => value ?? {}),
  clarification_questions: z.array(z.string()).nullish().transform((value) => value ?? []),
}).passthrough();

const runsSchema = z.array(runSchema);

const taskDependencies: Record<string, string[]> = {
  destination: [],
  transport: ["destination"],
  accommodation: ["destination"],
  weather: ["destination"],
  activity: ["destination"],
  local_intelligence: ["destination"],
  budget: ["transport", "accommodation", "activity"],
  itinerary: ["destination", "transport", "accommodation", "weather", "activity", "local_intelligence"],
  validation: ["itinerary", "budget"],
};

function stateName(value: unknown): string {
  if (typeof value === "string") return value;
  if (typeof value === "object" && value !== null && "status" in value && typeof value.status === "string") {
    return value.status;
  }
  return "pending";
}

function stateColor(value: string): string {
  const colors: Record<string, string> = {
    pending: "bg-slate-200 text-slate-800",
    running: "bg-blue-100 text-blue-800",
    retrying: "bg-amber-100 text-amber-800",
    succeeded: "bg-emerald-100 text-emerald-800",
    failed: "bg-red-100 text-red-800",
    skipped: "bg-slate-100 text-slate-500",
  };
  return colors[value] ?? colors.pending;
}

export default function LiveRunPage() {
  const params = useParams<{ id: string }>();
  const search = useSearchParams();
  const [clarification, setClarification] = useState("");
  const runId = search.get("run");
  return (
    <TripWorkspace active="/live">
      {(tripId) => (
        <LiveRunMonitor
          clarification={clarification}
          runId={runId}
          setClarification={setClarification}
          tripId={tripId || params.id}
        />
      )}
    </TripWorkspace>
  );
}

function LiveRunMonitor({
  tripId,
  runId,
  clarification,
  setClarification,
}: {
  tripId: string;
  runId: string | null;
  clarification: string;
  setClarification: (value: string) => void;
}) {
  const stream = useRunStream(tripId, runId);
  const events = useMemo(() => [...stream.events].sort((a, b) => a.sequence - b.sequence), [stream.events]);
  const terminalEvent = events.find((event) =>
    ["run_completed", "run_failed", "replan_completed"].includes(event.event_type),
  );
  const runQuery = useQuery({
    queryKey: ["run", runId],
    queryFn: async () => {
      if (!runId) return null;
      const result = runSchema.safeParse(await api.getRun(runId));
      if (!result.success) throw result.error;
      return result.data;
    },
    enabled: Boolean(runId),
    refetchInterval: (query) => {
      if (stream.connectionState === "polling") return 2500;
      if (!terminalEvent) return false;
      const status = query.state.data?.status;
      return ["completed", "completed_with_issues", "failed", "cancelled"].includes(
        status ?? "",
      )
        ? false
        : 1000;
    },
  });
  const run = runQuery.data;
  const refetchRun = runQuery.refetch;
  const taskStates = run?.task_states ?? {};
  const entries = Object.entries(taskStates);
  const succeeded = entries.filter(([, value]) => stateName(value) === "succeeded").length;
  const progress = entries.length ? Math.round((succeeded / entries.length) * 100) : 0;
  useEffect(() => {
    if (terminalEvent) void refetchRun();
  }, [terminalEvent, refetchRun]);

  async function submitClarification(): Promise<void> {
    if (!runId || !clarification.trim()) return;
    try {
      await apiRequest(`/runs/${runId}/clarifications`, {
        method: "POST",
        body: JSON.stringify({ answers: { response: clarification.trim() } }),
      });
      setClarification("");
      await runQuery.refetch();
    } catch (error) {
      toast.error(errorMessage(error));
    }
  }

  async function controlRun(action: "resume" | "cancel"): Promise<void> {
    if (!runId) return;
    const confirmed =
      action !== "cancel" || window.confirm("Cancel this planning run? Work completed so far will remain saved.");
    if (!confirmed) return;
    try {
      await apiRequest(`/runs/${runId}/${action}`, { method: "POST" });
      toast.success(action === "cancel" ? "Run cancelled." : "Run resumed.");
      await runQuery.refetch();
    } catch (error) {
      toast.error(errorMessage(error));
    }
  }

  if (!runId) {
    return (
      <section className="panel">
        <h2 className="text-xl font-semibold text-ink">No active run selected</h2>
        <p className="mt-2 text-sm text-slate-600">Start a plan from the trip creation flow or choose a run below.</p>
        <RunsForTrip tripId={tripId} />
      </section>
    );
  }
  if (runQuery.isLoading) return <LoadingState label="Connecting to the live run…" />;
  if (runQuery.error || !run) return <ErrorState message={errorMessage(runQuery.error)} />;

  return (
    <div className="grid gap-5 xl:grid-cols-[1.25fr_0.75fr]">
      <section className="space-y-5">
        <div className="panel">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <p className="text-sm font-semibold text-coral">Live workflow</p>
              <h2 className="mt-1 text-xl font-semibold text-ink">Run {run.run_id.slice(0, 8)}</h2>
              <p className="mt-1 text-sm text-slate-600" aria-live="polite">
                Status: {stream.status ?? run.status} · Stream: {stream.connectionState}
              </p>
            </div>
            <div className="flex gap-2">
              <button className="button-secondary" onClick={() => void controlRun("resume")} type="button">Resume</button>
              <button className="button-secondary" onClick={() => void controlRun("cancel")} type="button">Cancel</button>
            </div>
          </div>
          <div className="mt-5">
            <div className="mb-2 flex justify-between text-xs text-slate-600">
              <span>Workflow progress</span><span>{progress}%</span>
            </div>
            <div aria-label={`Workflow ${progress}% complete`} className="h-2 overflow-hidden rounded-full bg-slate-100" role="progressbar" aria-valuenow={progress} aria-valuemin={0} aria-valuemax={100}>
              <div className="h-full rounded-full bg-moss transition-all" style={{ width: `${progress}%` }} />
            </div>
          </div>
        </div>
        <section className="panel">
          <h3 className="text-lg font-semibold text-ink">Task graph</h3>
          <p className="mt-1 text-xs text-slate-500">Dependencies are shown above each task.</p>
          <ul className="mt-4 grid gap-3 sm:grid-cols-2">
            {Object.keys(taskDependencies).map((key) => {
              const status = stateName(taskStates[key]);
              const metrics = taskMetrics(taskStates[key]);
              return (
                <li className="rounded-xl border border-ink/10 p-4" key={key}>
                  <p className="text-xs text-slate-500">Edges: {taskDependencies[key].length ? `${taskDependencies[key].join(", ")} → ${key}` : `start → ${key}`}</p>
                  <div className="mt-2 flex items-center justify-between gap-2">
                    <h4 className="font-semibold capitalize text-ink">{key.replaceAll("_", " ")}</h4>
                    <span className={`rounded-full px-2.5 py-1 text-xs font-medium ${stateColor(status)}`}>{status}</span>
                  </div>
                  <p className="mt-2 text-xs text-slate-500">Duration {metrics.duration} · tokens {metrics.tokens} · cost {metrics.cost} · attempts {metrics.attempts}</p>
                </li>
              );
            })}
          </ul>
        </section>
        {(run.clarification_questions ?? []).length > 0 && (
          <section aria-live="polite" className="panel">
            <h3 className="font-semibold text-ink">A little more detail would help</h3>
            <ul className="mt-2 list-disc pl-5 text-sm text-slate-600">
              {(run.clarification_questions ?? []).map((question) => <li key={question}>{question}</li>)}
            </ul>
            <label className="field-label mt-4" htmlFor="clarification-answer">Your answer</label>
            <textarea className="field-input" id="clarification-answer" value={clarification} onChange={(event) => setClarification(event.target.value)} />
            <button className="button-primary mt-3" onClick={() => void submitClarification()} type="button">Send answer and resume</button>
          </section>
        )}
      </section>
      <section className="panel">
        <h3 className="text-lg font-semibold text-ink">Event timeline</h3>
        <ol aria-live="polite" className="mt-4 max-h-[42rem] space-y-3 overflow-y-auto">
          {events.map((event: RunEvent) => (
            <li className="border-l-2 border-coral/60 pl-3" key={event.sequence}>
              <p className="text-xs font-semibold text-coral">#{event.sequence} · {event.event_type} · {event.task_key ?? "run"}</p>
              {typeof event.payload?.message === "string" && <p className="mt-1 text-sm text-slate-600">{event.payload.message}</p>}
            </li>
          ))}
          {events.length === 0 && <li className="text-sm text-slate-500">Waiting for the first event…</li>}
        </ol>
      </section>
    </div>
  );
}

function RunsForTrip({ tripId }: { tripId: string }) {
  const runs = useQuery({
    queryKey: ["runs", tripId],
    queryFn: async () => {
      const result = runsSchema.safeParse(
        await apiRequest<unknown>(`/trips/${tripId}/runs`),
      );
      if (!result.success) throw result.error;
      return result.data;
    },
  });
  if (runs.isLoading) return <LoadingState label="Loading recent runs…" />;
  if (runs.error) return <ErrorState message={errorMessage(runs.error)} />;
  return (
    <ul className="mt-5 space-y-2">
      {(runs.data ?? []).map((run) => (
        <li className="rounded-lg bg-sand p-3 text-sm" key={run.run_id}>
          <span className="font-medium">{run.status}</span> · {run.run_id}
        </li>
      ))}
      {runs.data?.length === 0 && <li className="text-sm text-slate-500">No runs have been started yet.</li>}
    </ul>
  );
}
