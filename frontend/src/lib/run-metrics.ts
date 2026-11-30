type TaskMetrics = {
  duration: string;
  tokens: string;
  cost: string;
  attempts: string;
};

const numberFormat = new Intl.NumberFormat("en-US");
const costFormat = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  minimumFractionDigits: 2,
  maximumFractionDigits: 8,
});

export function taskMetrics(value: unknown): TaskMetrics {
  if (typeof value !== "object" || value === null) {
    return { duration: "—", tokens: "—", cost: "—", attempts: "—" };
  }
  const task = value as Record<string, unknown>;
  const usage = task.token_usage;
  const tokenUsage =
    typeof usage === "object" && usage !== null
      ? (usage as Record<string, unknown>)
      : {};
  const totalTokens =
    typeof tokenUsage.total_tokens === "number"
      ? `${numberFormat.format(tokenUsage.total_tokens)} tokens`
      : "—";
  const promptTokens =
    typeof tokenUsage.prompt_tokens === "number"
      ? numberFormat.format(tokenUsage.prompt_tokens)
      : null;
  const completionTokens =
    typeof tokenUsage.completion_tokens === "number"
      ? numberFormat.format(tokenUsage.completion_tokens)
      : null;
  const tokenBreakdown =
    promptTokens !== null || completionTokens !== null
      ? ` (${promptTokens ?? "—"} prompt · ${completionTokens ?? "—"} completion)`
      : "";

  return {
    duration:
      typeof task.duration_ms === "number"
        ? `${(task.duration_ms / 1000).toFixed(1)} s`
        : "—",
    tokens: `${totalTokens}${tokenBreakdown}`,
    cost:
      typeof tokenUsage.estimated_cost_usd === "number"
        ? costFormat.format(tokenUsage.estimated_cost_usd)
        : "—",
    attempts:
      typeof task.attempts === "number"
        ? numberFormat.format(task.attempts)
        : "—",
  };
}
