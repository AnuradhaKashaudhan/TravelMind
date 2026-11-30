"use client";

import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import { TripWorkspace } from "@/components/trip-workspace";
import { ApprovalActions } from "@/components/approval-actions";
import { EmptyState, ErrorState, LoadingState } from "@/components/page-state";
import { useTripRole } from "@/hooks/use-trip-role";
import { apiRequest, errorMessage } from "@/lib/api";
import { z } from "zod";

const approvalSchema = z.array(z.object({
  id: z.string(),
  action_type: z.string(),
  payload: z.record(z.string(), z.unknown()),
  status: z.string(),
}));

export default function ApprovalsPage() {
  const params = useParams<{ id: string }>();
  const tripId = params.id;
  const query = useQuery({
    queryKey: ["approvals", tripId],
    queryFn: () => apiRequest<unknown>(`/trips/${tripId}/approvals`),
  });
  const { isOwner } = useTripRole(tripId);

  async function decide(id: string, action: "approve" | "reject"): Promise<void> {
    try {
      await apiRequest(`/approvals/${id}/${action}`, { method: "POST" });
      toast.success(`Request ${action === "approve" ? "approved" : "rejected"}.`);
      await query.refetch();
    } catch (error) {
      toast.error(errorMessage(error));
    }
  }

  return (
    <TripWorkspace active="/approvals">
      {query.isLoading && <LoadingState label="Loading approvals…" />}
      {query.error && <ErrorState message={errorMessage(query.error)} />}
      {query.data !== null && query.data !== undefined && (() => {
        const parsed = approvalSchema.safeParse(query.data);
        if (!parsed.success) return <ErrorState message="Approval data could not be validated." />;
        const pending = parsed.data.filter((approval) => approval.status === "pending");
        return pending.length === 0
          ? <EmptyState title="No pending approvals">Booking and payment actions always require your explicit approval.</EmptyState>
          : <ul className="grid gap-4 md:grid-cols-2">{pending.map((approval) => (
              <li className="panel" key={approval.id}>
                <p className="text-xs font-semibold uppercase text-coral">{approval.action_type} approval</p>
                <h2 className="mt-2 font-semibold text-ink">Review this request</h2>
                <pre className="mt-3 max-h-40 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-sand p-3 text-xs">{JSON.stringify(approval.payload, null, 2)}</pre>
                <ApprovalActions
                  consequence={approval.action_type}
                  onDecision={(decision) => void decide(approval.id, decision)}
                  role={isOwner ? "owner" : "viewer"}
                />
              </li>
            ))}</ul>;
      })()}
    </TripWorkspace>
  );
}
