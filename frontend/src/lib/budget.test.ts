import { describe, expect, it } from "vitest";
import { mapBudgetChartData } from "@/lib/budget";

describe("budget chart data mapping", () => {
  it("maps typed category allocations to chart series", () => {
    expect(
      mapBudgetChartData({
        allocations: [
          { category: "food", allocated_amount: "200.00", estimated_amount: "175.50" },
          { category: "transportation", allocated_amount: "300.00", estimated_amount: "320.00" },
        ],
      }),
    ).toEqual([
      { category: "food", allocated: 200, estimated: 175.5 },
      { category: "transportation", allocated: 300, estimated: 320 },
    ]);
  });
});
