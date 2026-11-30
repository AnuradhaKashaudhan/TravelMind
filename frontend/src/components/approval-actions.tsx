"use client";

export function ApprovalActions({
  role,
  consequence,
  onDecision,
}: {
  role: "owner" | "editor" | "viewer";
  consequence: string;
  onDecision: (decision: "approve" | "reject") => void;
}) {
  if (role === "viewer") return null;
  return (
    <div className="mt-4 flex gap-2">
      <button
        className="button-primary"
        onClick={() => {
          if (window.confirm(`Approve this ${consequence}? This authorizes the requested booking or payment action.`)) {
            onDecision("approve");
          }
        }}
        type="button"
      >
        Approve
      </button>
      <button
        className="button-secondary"
        onClick={() => {
          if (window.confirm(`Reject this ${consequence}? This declines the requested action.`)) {
            onDecision("reject");
          }
        }}
        type="button"
      >
        Reject
      </button>
    </div>
  );
}
