"use client";

import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";

export default function GlobalError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  const queryClient = useQueryClient();
  const [retrying, setRetrying] = useState(false);
  const requestId =
    "requestId" in error && typeof error.requestId === "string"
      ? error.requestId
      : "request_id" in error && typeof error.request_id === "string"
        ? error.request_id
        : null;

  async function retry(): Promise<void> {
    setRetrying(true);
    try {
      await queryClient.invalidateQueries({ refetchType: "all" });
      reset();
    } finally {
      setRetrying(false);
    }
  }

  return (
    <main className="mx-auto max-w-xl px-6 py-24 text-center" role="alert">
      <h1 className="text-2xl font-semibold text-ink">We couldn’t load this page</h1>
      <p className="mt-3 text-slate-600">Your work is safe. Try loading the page again.</p>
      {process.env.NODE_ENV === "development" && (
        <div className="mt-4 break-words rounded-lg bg-sand p-4 text-left text-sm text-slate-700">
          <p>{error.message}</p>
          <p className="mt-2">request_id: {requestId ?? "unavailable"}</p>
        </div>
      )}
      <button className="button-primary mt-6" disabled={retrying} onClick={() => void retry()} type="button">
        {retrying ? "Retrying…" : "Try again"}
      </button>
    </main>
  );
}
