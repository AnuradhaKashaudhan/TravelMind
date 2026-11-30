import type { VersionDiff } from "@/lib/api";

export function VersionDiffView({ diff }: { diff: VersionDiff }) {
  return (
    <div className="mt-6" data-testid="version-diff">
      <h3 className="font-semibold text-ink">
        Version {diff.from_version} → {diff.to_version}
      </h3>
      <p className="mt-2 text-sm text-slate-600">
        Total cost delta: {String(diff.total_cost_delta)}
      </p>
      <p className="mt-1 text-sm text-slate-600">
        Days changed: {diff.days_changed?.length ?? 0} · items added:{" "}
        {diff.items_added?.length ?? 0} · removed: {diff.items_removed?.length ?? 0} · moved:{" "}
        {diff.items_moved?.length ?? 0} · modified: {diff.items_modified?.length ?? 0}
      </p>
      <h4 className="mt-4 text-sm font-semibold text-ink">Category cost deltas</h4>
      <pre className="mt-2 overflow-auto rounded-lg bg-sand p-3 text-xs">
        {JSON.stringify(diff.cost_delta, null, 2)}
      </pre>
      <details className="mt-3">
        <summary className="cursor-pointer text-sm font-medium text-moss">
          Show itinerary changes
        </summary>
        <pre className="mt-2 max-h-80 overflow-auto rounded-lg bg-sand p-3 text-xs">
          {JSON.stringify(
            {
              days_added: diff.days_added,
              days_removed: diff.days_removed,
              days_changed: diff.days_changed,
              items_added: diff.items_added,
              items_removed: diff.items_removed,
              items_moved: diff.items_moved,
              items_modified: diff.items_modified,
              validation_status_change: diff.validation_status_change,
            },
            null,
            2,
          )}
        </pre>
      </details>
    </div>
  );
}
