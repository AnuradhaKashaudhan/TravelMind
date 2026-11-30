import { act, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { setAccessToken } from "@/lib/api";
import { useRunStream } from "@/hooks/use-run-stream";

class MockWebSocket {
  static instances: MockWebSocket[] = [];
  onopen: ((event: Event) => void) | null = null;
  onmessage: ((event: MessageEvent) => void) | null = null;
  onerror: ((event: Event) => void) | null = null;
  onclose: ((event: CloseEvent) => void) | null = null;
  readyState = 0;

  constructor(readonly url: string) {
    MockWebSocket.instances.push(this);
  }

  open(): void {
    this.readyState = 1;
    this.onopen?.(new Event("open"));
  }

  sendEvent(event: unknown): void {
    this.onmessage?.({ data: JSON.stringify(event) } as MessageEvent);
  }

  close(code = 1000): void {
    this.readyState = 3;
    this.onclose?.({ code } as CloseEvent);
  }
}

describe("useRunStream", () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
    MockWebSocket.instances = [];
    setAccessToken(null);
  });

  it("orders and de-duplicates events by sequence", () => {
    vi.stubGlobal("WebSocket", MockWebSocket);
    setAccessToken("secret-token");
    const { result, unmount } = renderHook(() => useRunStream("trip-1", "run-1"));
    const socket = MockWebSocket.instances[0];
    act(() => {
      socket.open();
      socket.sendEvent({ sequence: 2, event_type: "task_succeeded" });
      socket.sendEvent({ sequence: 1, event_type: "task_started" });
      socket.sendEvent({ sequence: 2, event_type: "task_succeeded" });
    });
    expect(result.current.events.map((event) => event.sequence)).toEqual([1, 2]);
    unmount();
  });

  it("reconnects with the last sequence and treats terminal normal close as complete", async () => {
    vi.useFakeTimers();
    vi.stubGlobal("WebSocket", MockWebSocket);
    setAccessToken("secret-token");
    const { result, unmount } = renderHook(() => useRunStream("trip-1", "run-1"));
    const first = MockWebSocket.instances[0];
    act(() => {
      first.open();
      first.sendEvent({ sequence: 2, event_type: "task_succeeded" });
      first.close(1006);
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000);
    });
    const second = MockWebSocket.instances[1];
    expect(new URL(second.url).searchParams.get("last_seq")).toBe("2");
    act(() => {
      second.open();
      second.sendEvent({ sequence: 3, event_type: "run_completed" });
      second.close(1000);
    });
    expect(result.current.connectionState).toBe("closed");
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5000);
    });
    expect(MockWebSocket.instances).toHaveLength(2);
    unmount();
  });
});
