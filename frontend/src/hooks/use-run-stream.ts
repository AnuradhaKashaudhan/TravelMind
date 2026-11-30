"use client";

import { useEffect, useRef, useState } from "react";
import { API_URL, apiRequest, getAccessToken, type Run } from "@/lib/api";

export type RunEvent = {
  sequence: number;
  event_type: string;
  task_key?: string | null;
  payload?: Record<string, unknown>;
};

export type StreamState = "connecting" | "connected" | "reconnecting" | "polling" | "closed";

function isRunEvent(value: unknown): value is RunEvent {
  if (typeof value !== "object" || value === null) return false;
  return (
    "sequence" in value &&
    typeof value.sequence === "number" &&
    "event_type" in value &&
    typeof value.event_type === "string"
  );
}

function isTerminal(event: RunEvent): boolean {
  return ["run_completed", "run_failed", "replan_completed"].includes(event.event_type);
}

export function useRunStream(
  tripId: string,
  runId: string | null,
): {
  events: RunEvent[];
  status: string | null;
  connectionState: StreamState;
} {
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [status, setStatus] = useState<string | null>(null);
  const [connectionState, setConnectionState] = useState<StreamState>("connecting");
  const lastSequence = useRef(0);
  const terminal = useRef(false);

  useEffect(() => {
    if (!runId) return;
    let active = true;
    let socket: WebSocket | null = null;
    let retryTimer: ReturnType<typeof setTimeout> | null = null;
    let pollTimer: ReturnType<typeof setInterval> | null = null;
    let attempts = 0;
    let fallback = false;
    const seenSequences = new Set<number>();
    lastSequence.current = 0;
    terminal.current = false;
    setEvents([]);
    setStatus(null);

    const append = (event: RunEvent): void => {
      if (seenSequences.has(event.sequence)) return;
      seenSequences.add(event.sequence);
      lastSequence.current = Math.max(lastSequence.current, event.sequence);
      terminal.current ||= isTerminal(event);
      setEvents((current) =>
        [...current, event].sort((left, right) => left.sequence - right.sequence),
      );
    };

    const poll = async (): Promise<void> => {
      try {
        const run = await apiRequest<Run>(`/runs/${runId}`);
        if (!active) return;
        setStatus(run.status);
        const terminalStatus = ["completed", "completed_with_issues", "failed", "cancelled"].includes(run.status);
        if (terminalStatus) terminal.current = true;
      } catch {
        if (active) setConnectionState("polling");
      }
    };

    const startPolling = (): void => {
      if (fallback || !active) return;
      fallback = true;
      setConnectionState("polling");
      void poll();
      pollTimer = setInterval(() => void poll(), 2500);
    };

    const connect = (): void => {
      if (!active || terminal.current) return;
      const token = getAccessToken();
      if (!token) {
        startPolling();
        return;
      }
      const base = API_URL.replace(/^http/, "ws");
      const query = new URLSearchParams({
        access_token: token,
        last_seq: String(lastSequence.current),
      });
      socket = new WebSocket(
        `${base}/api/v1/ws/trips/${tripId}/runs/${runId}?${query.toString()}`,
      );
      socket.onopen = () => {
        attempts = 0;
        setConnectionState("connected");
      };
      socket.onmessage = (message) => {
        try {
          const parsed: unknown = JSON.parse(String(message.data));
          if (isRunEvent(parsed)) append(parsed);
        } catch {
          setConnectionState("reconnecting");
        }
      };
      socket.onerror = () => {
        startPolling();
      };
      socket.onclose = (event) => {
        if (!active) return;
        if (event.code === 1000 && terminal.current) {
          setConnectionState("closed");
          return;
        }
        attempts += 1;
        if (attempts >= 2) startPolling();
        setConnectionState(fallback ? "polling" : "reconnecting");
        const delay = Math.min(1000 * 2 ** (attempts - 1), 30_000);
        retryTimer = setTimeout(connect, delay);
      };
    };

    setConnectionState("connecting");
    connect();
    return () => {
      active = false;
      if (retryTimer) clearTimeout(retryTimer);
      if (pollTimer) clearInterval(pollTimer);
      socket?.close(1000);
    };
  }, [tripId, runId]);

  return { events, status, connectionState };
}
