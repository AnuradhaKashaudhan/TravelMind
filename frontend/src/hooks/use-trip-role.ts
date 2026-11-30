"use client";

import { useQuery } from "@tanstack/react-query";
import { useAuth } from "@/components/providers";
import { api } from "@/lib/api";

export function useTripRole(tripId: string): {
  role: "owner" | "viewer" | "loading";
  isOwner: boolean;
} {
  const { user } = useAuth();
  const trip = useQuery({
    queryKey: ["trip", tripId],
    queryFn: () => api.getTrip(tripId),
    enabled: Boolean(tripId),
  });
  const role =
    trip.isLoading || !user ? "loading" : trip.data?.user_id === user.id ? "owner" : "viewer";
  return { role, isOwner: role === "owner" };
}
