import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { ApprovalActions } from "@/components/approval-actions";

describe("approval action confirmation", () => {
  it("does not approve until the booking consequence is explicitly confirmed", () => {
    const onDecision = vi.fn();
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    render(<ApprovalActions consequence="booking" onDecision={onDecision} role="owner" />);
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    expect(confirm).toHaveBeenCalledWith(
      "Approve this booking? This authorizes the requested booking or payment action.",
    );
    expect(onDecision).not.toHaveBeenCalled();
    confirm.mockRestore();
  });

  it("hides approve and reject controls from viewers", () => {
    render(<ApprovalActions consequence="payment" onDecision={vi.fn()} role="viewer" />);
    expect(screen.queryByRole("button", { name: "Approve" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Reject" })).not.toBeInTheDocument();
  });
});
