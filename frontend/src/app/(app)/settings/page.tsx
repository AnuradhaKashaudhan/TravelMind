"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import { ErrorState, LoadingState } from "@/components/page-state";
import { apiRequest, errorMessage, type Schemas } from "@/lib/api";
import { z } from "zod";

const memoriesSchema = z.array(z.object({
  id: z.string(),
  memory_type: z.string(),
  content: z.string(),
  importance: z.number(),
  source: z.string(),
}));
const preferencesSchema = z.object({
  travel_style: z.string().nullable(),
  food_preferences: z.record(z.string(), z.unknown()),
  accommodation_preferences: z.record(z.string(), z.unknown()),
  accessibility_needs: z.record(z.string(), z.unknown()),
  preferred_activities: z.array(z.string()),
});

export default function SettingsPage() {
  const preferences = useQuery({
    queryKey: ["preferences"],
    queryFn: () => apiRequest<unknown>("/me/preferences"),
  });
  const [memoryType, setMemoryType] = useState("");
  const [search, setSearch] = useState("");
  const [results, setResults] = useState<unknown>(null);
  const memories = useQuery({
    queryKey: ["memories", memoryType],
    queryFn: () => apiRequest<unknown>(`/me/memories?limit=100${memoryType ? `&type=${memoryType}` : ""}`),
  });

  async function savePreferences(event: React.FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    const formData = new FormData(event.currentTarget);
    const activities = String(formData.get("preferred_activities") ?? "")
      .split(",")
      .map((item) => item.trim())
      .filter(Boolean);
    const payload: Schemas["UserPreferenceUpdate"] = {
      travel_style: String(formData.get("travel_style") ?? ""),
      preferred_activities: activities,
    };
    try {
      await apiRequest("/me/preferences", { method: "PUT", body: JSON.stringify(payload) });
      toast.success("Preferences saved.");
      await preferences.refetch();
    } catch (error) {
      toast.error(errorMessage(error));
    }
  }

  async function deleteMemory(id: string): Promise<void> {
    if (!window.confirm("Delete this saved memory?")) return;
    try {
      await apiRequest(`/me/memories/${id}`, { method: "DELETE" });
      toast.success("Memory deleted.");
      await memories.refetch();
    } catch (error) {
      toast.error(errorMessage(error));
    }
  }

  async function searchMemories(event: React.FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    try {
      const found = await apiRequest<unknown>("/me/memories/search", {
        method: "POST",
        body: JSON.stringify({ query: search, limit: 10 }),
      });
      setResults(found);
    } catch (error) {
      toast.error(errorMessage(error));
    }
  }

  const preferenceData = preferences.data ? preferencesSchema.safeParse(preferences.data) : null;
  const memoryData = memories.data ? memoriesSchema.safeParse(memories.data) : null;
  return (
    <div className="mx-auto max-w-6xl px-5 py-10">
      <p className="text-sm font-semibold uppercase tracking-[0.18em] text-coral">Your profile</p>
      <h1 className="mt-2 text-3xl font-semibold text-ink">Travel settings</h1>
      <div className="mt-7 grid gap-5 lg:grid-cols-2">
        <section className="panel">
          <h2 className="text-lg font-semibold text-ink">Preferences</h2>
          {preferences.isLoading && <LoadingState />}
          {preferences.error && <ErrorState message={errorMessage(preferences.error)} />}
          {preferenceData && !preferenceData.success && <ErrorState message="Preference data could not be validated." />}
          {preferenceData?.success && <form className="mt-4 space-y-3" onSubmit={(event) => void savePreferences(event)}>
            <label className="field-label" htmlFor="travel-style">Travel style</label>
            <input className="field-input" defaultValue={preferenceData.data.travel_style ?? ""} id="travel-style" name="travel_style" />
            <label className="field-label" htmlFor="preferred-activities">Preferred activities</label>
            <input className="field-input" defaultValue={preferenceData.data.preferred_activities.join(", ")} id="preferred-activities" name="preferred_activities" />
            <button className="button-primary" type="submit">Save preferences</button>
          </form>}
        </section>
        <section className="panel">
          <h2 className="text-lg font-semibold text-ink">Saved memories</h2>
          <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
            <label className="text-sm text-slate-600" htmlFor="memory-type">Filter
              <select className="ml-2 rounded-lg border border-ink/15 bg-white px-2 py-1.5" id="memory-type" onChange={(event) => setMemoryType(event.target.value)} value={memoryType}>
                <option value="">All types</option><option value="preference">Preference</option><option value="trip">Trip</option><option value="execution">Execution</option>
              </select>
            </label>
          </div>
          <form className="mt-4 flex gap-2" onSubmit={(event) => void searchMemories(event)}>
            <label className="sr-only" htmlFor="memory-search">Semantic memory search</label>
            <input className="field-input mt-0" id="memory-search" placeholder="Search memories…" value={search} onChange={(event) => setSearch(event.target.value)} />
            <button className="button-secondary" disabled={!search.trim()} type="submit">Search</button>
          </form>
          {results !== null && <pre className="mt-3 max-h-40 overflow-auto rounded-lg bg-sand p-3 text-xs">{JSON.stringify(results, null, 2)}</pre>}
          {memories.isLoading && <LoadingState />}
          {memories.error && <ErrorState message={errorMessage(memories.error)} />}
          {memoryData && !memoryData.success && <ErrorState message="Memory data could not be validated." />}
          {memoryData?.success && <ul className="mt-4 space-y-3">
            {memoryData.data.map((memory) => <li className="rounded-xl bg-sand p-3" key={memory.id}>
              <div className="flex items-start justify-between gap-3">
                <div><p className="text-xs font-semibold uppercase text-coral">{memory.memory_type} · importance {memory.importance}</p><p className="mt-1 text-sm text-ink">{memory.content}</p><p className="mt-1 text-xs text-slate-500">Source: {memory.source}</p></div>
                <button aria-label={`Delete ${memory.memory_type} memory`} className="text-xs font-semibold text-red-700 underline" onClick={() => void deleteMemory(memory.id)} type="button">Delete</button>
              </div>
            </li>)}
            {memoryData.data.length === 0 && <li className="text-sm text-slate-500">No memories saved yet.</li>}
          </ul>}
        </section>
      </div>
    </div>
  );
}
