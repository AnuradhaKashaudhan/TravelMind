import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { RoleSensitiveControls } from "@/components/role-sensitive-controls";

describe("role-based edit controls", () => {
  it("does not render replan controls for a viewer", () => {
    render(
      <RoleSensitiveControls role="viewer">
        <button type="button">Preview changes</button>
      </RoleSensitiveControls>,
    );
    expect(screen.queryByRole("button", { name: "Preview changes" })).not.toBeInTheDocument();
  });
});
