import { describe, expect, it } from "vitest";
import { formatMoney, moneyDelta } from "@/lib/money";

describe("money formatting", () => {
  it("formats decimal-string amounts without floating point arithmetic", () => {
    expect(formatMoney("1234.56", "USD")).toContain("1,234.56");
    expect(moneyDelta("100.10", "80.05")).toBe("-20.05");
  });
});
