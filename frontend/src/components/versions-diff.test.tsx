import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { VersionDiffView } from "@/components/version-diff-view";
import type { VersionDiff } from "@/lib/api";

describe("version diff rendering", () => {
  it("shows version direction, Decimal cost delta, and item-change counts", () => {
    const diff: VersionDiff = {
      from_version: 1,
      to_version: 2,
      total_cost_delta: "-20.50",
      cost_delta: { food: "-20.50" },
      days_added: [],
      days_removed: [],
      days_changed: [{}],
      items_added: [{}],
      items_removed: [],
      items_moved: [],
      items_modified: [],
      validation_status_change: {},
      itinerary_changes: [],
    };
    render(<VersionDiffView diff={diff} />);
    expect(screen.getByText("Version 1 → 2")).toBeInTheDocument();
    expect(screen.getByText("Total cost delta: -20.50")).toBeInTheDocument();
    expect(screen.getByText(/items added: 1/)).toBeInTheDocument();
  });
});
