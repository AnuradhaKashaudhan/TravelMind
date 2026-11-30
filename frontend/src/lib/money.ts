import Decimal from "decimal.js";

export function formatMoney(
  amount: string | number | null | undefined,
  currency = "USD",
): string {
  const value = new Decimal(amount ?? 0);
  return new Intl.NumberFormat(undefined, {
    style: "currency",
    currency,
    maximumFractionDigits: 2,
  }).format(value.toNumber());
}

export function moneyDelta(
  before: string | number,
  after: string | number,
): string {
  return new Decimal(after).minus(before).toFixed(2);
}
