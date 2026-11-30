export type BudgetChartDatum = {
  category: string;
  allocated: number;
  estimated: number;
};

function toAmount(value: unknown): number {
  if (typeof value === "number") return value;
  if (typeof value === "string" && /^-?\d+(\.\d+)?$/.test(value)) {
    return Number(value);
  }
  return 0;
}

export function mapBudgetChartData(
  budget: Record<string, unknown>,
): BudgetChartDatum[] {
  const rows = budget.allocations;
  if (Array.isArray(rows)) {
    return rows.flatMap((row) => {
      if (typeof row !== "object" || row === null) return [];
      const item = row as Record<string, unknown>;
      if (typeof item.category !== "string") return [];
      return [{
        category: item.category,
        allocated: toAmount(item.allocated_amount),
        estimated: toAmount(item.estimated_amount),
      }];
    });
  }
  const allocation = budget.allocation;
  const estimate = budget.estimate;
  const categories =
    allocation && typeof allocation === "object"
      ? Object.keys(allocation)
      : Object.keys(budget);
  return categories.map((category) => {
    const allocated =
      allocation && typeof allocation === "object"
        ? toAmount((allocation as Record<string, unknown>)[category])
        : toAmount(budget[category]);
    const estimated =
      estimate && typeof estimate === "object"
        ? toAmount((estimate as Record<string, unknown>)[category])
        : toAmount(
            (budget.estimated_by_category as Record<string, unknown> | undefined)?.[
              category
            ],
          );
    return { category, allocated, estimated };
  });
}
