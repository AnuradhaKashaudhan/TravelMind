"use client";

import { useParams } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";
import { TripWorkspace } from "@/components/trip-workspace";
import { useTripRole } from "@/hooks/use-trip-role";
import { apiRequest, errorMessage } from "@/lib/api";

export default function SharePage() {
  const params = useParams<{ id: string }>();
  const tripId = params.id;
  const { isOwner } = useTripRole(tripId);
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<"editor" | "viewer">("viewer");
  const [expiry, setExpiry] = useState("7");
  const [shareUrl, setShareUrl] = useState("");
  const [busy, setBusy] = useState(false);

  async function addCollaborator(event: React.FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    setBusy(true);
    try {
      await apiRequest(`/trips/${tripId}/collaborators`, {
        method: "POST",
        body: JSON.stringify({ email, role }),
      });
      setEmail("");
      toast.success("Collaborator added.");
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }

  async function removeCollaborator(): Promise<void> {
    if (!email || !window.confirm(`Remove ${email} from this trip?`)) return;
    try {
      await apiRequest(`/trips/${tripId}/collaborators?email=${encodeURIComponent(email)}`, { method: "DELETE" });
      toast.success("Collaborator removed.");
    } catch (error) {
      toast.error(errorMessage(error));
    }
  }

  async function createLink(): Promise<void> {
    setBusy(true);
    try {
      const expiresAt = new Date(Date.now() + Number(expiry) * 86_400_000).toISOString();
      const result = await apiRequest<{ token: string }>(`/trips/${tripId}/share-links`, {
        method: "POST",
        body: JSON.stringify({ expires_at: expiresAt, permission: "viewer" }),
      });
      setShareUrl(`${window.location.origin}/shared/${result.token}`);
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }

  async function copyLink(): Promise<void> {
    try {
      await navigator.clipboard.writeText(shareUrl);
      toast.success("Read-only link copied.");
    } catch {
      toast.error("Clipboard access is unavailable. Select and copy the link.");
    }
  }

  return (
    <TripWorkspace active="/share">
      {!isOwner ? (
        <p className="panel text-sm text-slate-600">Share and collaborator controls are available to the trip owner only.</p>
      ) : (
        <div className="grid gap-5 lg:grid-cols-2">
          <section className="panel">
            <h2 className="text-lg font-semibold text-ink">Collaborators</h2>
            <form className="mt-4 space-y-3" onSubmit={(event) => void addCollaborator(event)}>
              <div>
                <label className="field-label" htmlFor="collaborator-email">Account email</label>
                <input className="field-input" id="collaborator-email" type="email" value={email} onChange={(event) => setEmail(event.target.value)} />
              </div>
              <div>
                <label className="field-label" htmlFor="collaborator-role">Role</label>
                <select className="field-input" id="collaborator-role" value={role} onChange={(event) => setRole(event.target.value as "editor" | "viewer")}>
                  <option value="viewer">Viewer — read only</option>
                  <option value="editor">Editor</option>
                </select>
              </div>
              <div className="flex flex-wrap gap-2">
                <button className="button-primary" disabled={busy || !email} type="submit">Add collaborator</button>
                <button className="button-secondary" disabled={!email} onClick={() => void removeCollaborator()} type="button">Remove by email</button>
              </div>
            </form>
          </section>
          <section className="panel">
            <h2 className="text-lg font-semibold text-ink">Read-only share link</h2>
            <p className="mt-2 text-sm text-slate-600">Anyone with the link can view the current itinerary and budget until it expires.</p>
            <label className="field-label mt-4" htmlFor="link-expiry">Expires in days</label>
            <input className="field-input" id="link-expiry" min={1} max={90} type="number" value={expiry} onChange={(event) => setExpiry(event.target.value)} />
            <button className="button-primary mt-4" disabled={busy} onClick={() => void createLink()} type="button">Create link</button>
            {shareUrl && <div className="mt-4">
              <label className="field-label" htmlFor="share-url">Share URL</label>
              <div className="mt-1 flex gap-2">
                <input className="field-input mt-0" id="share-url" readOnly value={shareUrl} />
                <button className="button-secondary" onClick={() => void copyLink()} type="button">Copy</button>
              </div>
            </div>}
          </section>
        </div>
      )}
    </TripWorkspace>
  );
}
