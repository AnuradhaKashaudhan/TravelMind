import { describe, expect, it } from "vitest";
import { taskMetrics } from "@/lib/run-metrics";

describe("task run metrics", () => {
  it("formats metrics from the persisted run task-state payload", () => {
    const run = {
      run_id: "run-123",
      status: "completed",
      task_states: {
        destination: {
          status: "succeeded",
          attempts: 2,
          duration_ms: 1240,
          token_usage: {
            prompt_tokens: 1000,
            completion_tokens: 240,
            total_tokens: 1240,
            estimated_cost_usd: 0.00001234,
            calls: 1,
          },
        },
      },
    };

    expect(taskMetrics(run.task_states.destination)).toEqual({
      duration: "1.2 s",
      tokens: "1,240 tokens (1,000 prompt · 240 completion)",
      cost: "$0.00001234",
      attempts: "2",
    });
  });
});
