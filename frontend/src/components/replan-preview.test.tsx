import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { ReplanPreviewActions } from "@/components/replan-preview-actions";

describe("replan preview then confirm", () => {
  it("requires a preview and displays rerun/reuse and affected days before confirmation", () => {
    const preview = vi.fn();
    const confirm = vi.fn();
    const { rerender } = render(
      <ReplanPreviewActions onConfirm={confirm} onPreview={preview} preview={null} />,
    );
    expect(screen.queryByRole("button", { name: "Confirm replan" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Preview changes" }));
    expect(preview).toHaveBeenCalledOnce();
    rerender(
      <ReplanPreviewActions
        onConfirm={confirm}
        onPreview={preview}
        preview={{ rerun: ["budget", "itinerary", "validation"], reused: ["activity"], affected_days: [2] }}
      />,
    );
    expect(screen.getByText("2")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Confirm replan" }));
    expect(confirm).toHaveBeenCalledOnce();
  });
});
