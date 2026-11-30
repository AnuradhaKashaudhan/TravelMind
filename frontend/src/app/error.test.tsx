import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import GlobalError from "@/app/error";

describe("global error recovery", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
  });

  it("shows development diagnostics and refetches queries before resetting", async () => {
    vi.stubEnv("NODE_ENV", "development");
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    const queryFn = vi.fn().mockResolvedValue("fresh data");
    await queryClient.fetchQuery({ queryKey: ["workspace"], queryFn });
    const reset = vi.fn();
    const error = Object.assign(new Error("Null item ID"), {
      requestId: "request-123",
    });

    render(
      <QueryClientProvider client={queryClient}>
        <GlobalError error={error} reset={reset} />
      </QueryClientProvider>,
    );

    expect(screen.getByText("Null item ID")).toBeInTheDocument();
    expect(screen.getByText("request_id: request-123")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));

    await waitFor(() => {
      expect(queryFn).toHaveBeenCalledTimes(2);
      expect(reset).toHaveBeenCalledOnce();
    });
    queryClient.clear();
  });
});
