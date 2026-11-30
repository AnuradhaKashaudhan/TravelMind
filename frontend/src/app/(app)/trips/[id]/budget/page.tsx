"use client";

import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { TripWorkspace } from "@/components/trip-workspace";
import { ErrorState, LoadingState } from "@/components/page-state";
import { BudgetCharts } from "@/components/budget-charts";
import { api, errorMessage } from "@/lib/api";
import { mapBudgetChartData } from "@/lib/budget";
import { budgetSchema } from "@/lib/travel";
import { formatMoney } from "@/lib/money";

export default function BudgetPage() {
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
    <TripWorkspace active="/budget">
      {(versions.isLoading || detail.isLoading) && <LoadingState label="Calculating the budget view…" />}
      {(versions.error || detail.error) && <ErrorState message={errorMessage(versions.error ?? detail.error)} />}
      {detail.data && (() => {
        const result = budgetSchema.safeParse(detail.data.budget ?? {});
        if (!result.success) {
          return (
            <ErrorState
              message={
                process.env.NODE_ENV === "development"
                  ? result.error.message
                  : "Budget data could not be validated."
              }
            />
          );
        }
        const budget = result.data;
        const chartData = mapBudgetChartData(budget);
        const currency = budget.currency;
        const estimated = budget.total_estimated ?? 0;
        const allocated = budget.total_allocated ?? 0;
        return (
          <div className="space-y-5">
            <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {[
                ["Estimated", formatMoney(estimated, currency)],
                ["Allocated", formatMoney(allocated, currency)],
                ["Total budget", formatMoney(budget.total_budget ?? allocated, currency)],
                ["Savings", formatMoney(budget.savings_achieved ?? 0, currency)],
              ].map(([label, amount]) => (
                <article className="panel" key={label}>
                  <p className="text-sm text-slate-500">{label}</p>
                  <p className="mt-2 text-2xl font-semibold text-ink">{amount}</p>
                </article>
              ))}
            </section>
            <div className={`inline-flex rounded-full px-3 py-1.5 text-sm font-semibold ${budget.over_budget ? "bg-red-100 text-red-800" : "bg-emerald-100 text-emerald-800"}`}>
              {budget.over_budget ? "Over budget" : "Within budget"}
            </div>
            <BudgetCharts data={chartData} />
            {chartData.length === 0 && <p className="text-sm text-slate-500">No category allocations are available yet.</p>}
            <p className="text-xs text-slate-500">Travel and provider costs are estimates, not live fares or guaranteed prices.</p>
            <section className="panel">
              <h2 className="font-semibold text-ink">Ways to save</h2>
              {budget.suggestions.length > 0
                ? <ul className="mt-3 list-disc space-y-2 pl-5 text-sm text-slate-600">{budget.suggestions.map((suggestion, index) => <li key={`${suggestion}-${index}`}>{suggestion}</li>)}</ul>
                : <p className="mt-2 text-sm text-slate-500">No savings suggestions are available yet.</p>}
            </section>
          </div>
        );
      })()}
      {versions.data && versions.data.length === 0 && <p className="panel text-sm text-slate-600">Plan this trip to see a budget.</p>}
    </TripWorkspace>
  );
}
