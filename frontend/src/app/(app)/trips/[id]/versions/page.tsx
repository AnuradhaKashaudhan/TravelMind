"use client";

import { useState } from "react";
import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import { TripWorkspace } from "@/components/trip-workspace";
import { ErrorState, LoadingState } from "@/components/page-state";
import { VersionDiffView } from "@/components/version-diff-view";
import { useTripRole } from "@/hooks/use-trip-role";
import { api, apiRequest, errorMessage, type VersionDiff } from "@/lib/api";

export default function VersionsPage() {
  const params = useParams<{ id: string }>();
  const tripId = params.id;
  const [fromVersion, setFromVersion] = useState("");
  const [toVersion, setToVersion] = useState("");
  const [diff, setDiff] = useState<VersionDiff | null>(null);
  const [label, setLabel] = useState("");
  const [note, setNote] = useState("");
  const [editing, setEditing] = useState<number | null>(null);
  const versions = useQuery({ queryKey: ["versions", tripId], queryFn: () => api.getVersions(tripId) });
  const { isOwner } = useTripRole(tripId);

  async function loadDiff(): Promise<void> {
    if (!fromVersion || !toVersion) return;
    try {
      setDiff(await api.getDiff(tripId, Number(fromVersion), Number(toVersion)));
    } catch (error) {
      toast.error(errorMessage(error));
    }
  }

  async function restore(version: number): Promise<void> {
    if (!window.confirm(`Restore version ${version}? This creates a new version and never changes history.`)) return;
    try {
      await apiRequest(`/trips/${tripId}/versions/${version}/restore`, { method: "POST" });
      toast.success(`Version ${version} restored as a new version.`);
      await versions.refetch();
    } catch (error) {
      toast.error(errorMessage(error));
    }
  }

  async function saveMetadata(version: number): Promise<void> {
    try {
      await apiRequest(`/trips/${tripId}/versions/${version}`, {
        method: "PATCH",
        body: JSON.stringify({ label: label || null, note: note || null }),
      });
      setEditing(null);
      toast.success("Version notes saved.");
      await versions.refetch();
    } catch (error) {
      toast.error(errorMessage(error));
    }
  }

  return (
    <TripWorkspace active="/versions">
      {versions.isLoading && <LoadingState label="Loading version history…" />}
      {versions.error && <ErrorState message={errorMessage(versions.error)} />}
      {versions.data && versions.data.length === 0 && <p className="panel text-sm text-slate-600">Versions appear after the first plan is completed.</p>}
      {versions.data && versions.data.length > 0 && (
        <div className="grid gap-5 lg:grid-cols-[0.8fr_1.2fr]">
          <section className="panel">
            <h2 className="text-lg font-semibold text-ink">Version history</h2>
            <ul className="mt-4 space-y-3">
              {versions.data.map((version) => (
                <li className="rounded-xl bg-sand p-4" key={version.id}>
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <h3 className="font-semibold text-ink">Version {version.version_number}{version.label ? ` · ${version.label}` : ""}</h3>
                      <p className="mt-1 text-xs text-slate-500">{version.change_reason ?? "Plan created"}</p>
                      {version.note && <p className="mt-2 text-sm text-slate-600">{version.note}</p>}
                    </div>
                  </div>
                  {isOwner && (
                    <div className="mt-3 flex flex-wrap gap-2">
                      <button className="button-secondary px-3 py-1.5" onClick={() => void restore(version.version_number)} type="button">Restore</button>
                      <button className="button-secondary px-3 py-1.5" onClick={() => {
                        setEditing(version.version_number);
                        setLabel(version.label ?? "");
                        setNote(version.note ?? "");
                      }} type="button">Edit label/note</button>
                    </div>
                  )}
                  {editing === version.version_number && (
                    <div className="mt-3 space-y-2">
                      <label className="field-label" htmlFor={`label-${version.version_number}`}>Label</label>
                      <input className="field-input" id={`label-${version.version_number}`} value={label} onChange={(event) => setLabel(event.target.value)} />
                      <label className="field-label" htmlFor={`note-${version.version_number}`}>Note</label>
                      <textarea className="field-input" id={`note-${version.version_number}`} value={note} onChange={(event) => setNote(event.target.value)} />
                      <button className="button-primary" onClick={() => void saveMetadata(version.version_number)} type="button">Save metadata</button>
                    </div>
                  )}
                </li>
              ))}
            </ul>
          </section>
          <section className="panel">
            <h2 className="text-lg font-semibold text-ink">Compare versions</h2>
            <div className="mt-4 grid gap-3 sm:grid-cols-2">
              <label className="field-label" htmlFor="from-version">From
                <select className="field-input" id="from-version" onChange={(event) => setFromVersion(event.target.value)} value={fromVersion}>
                  <option value="">Choose version</option>
                  {versions.data.map((version) => <option key={version.id} value={version.version_number}>v{version.version_number}</option>)}
                </select>
              </label>
              <label className="field-label" htmlFor="to-version">To
                <select className="field-input" id="to-version" onChange={(event) => setToVersion(event.target.value)} value={toVersion}>
                  <option value="">Choose version</option>
                  {versions.data.map((version) => <option key={version.id} value={version.version_number}>v{version.version_number}</option>)}
                </select>
              </label>
            </div>
            <button className="button-primary mt-4" disabled={!fromVersion || !toVersion} onClick={() => void loadDiff()} type="button">Compare</button>
            {diff && <VersionDiffView diff={diff} />}
          </section>
        </div>
      )}
    </TripWorkspace>
  );
}
