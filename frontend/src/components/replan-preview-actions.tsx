"use client";

type Preview = {
  rerun: string[];
  reused: string[];
  affected_days: number[];
};

export function ReplanPreviewActions({
  preview,
  onPreview,
  onConfirm,
  busy = false,
}: {
  preview: Preview | null;
  onPreview: () => void;
  onConfirm: () => void;
  busy?: boolean;
}) {
  return (
    <>
      <button className="button-secondary mt-4 w-full" disabled={busy} onClick={onPreview} type="button">
        Preview changes
      </button>
      {preview && (
        <div className="mt-4 rounded-xl bg-sand p-4" aria-live="polite">
          <h3 className="font-semibold text-ink">Impact preview</h3>
          <p className="mt-2 text-sm"><strong>Rerun:</strong> {preview.rerun.join(", ") || "none"}</p>
          <p className="mt-1 text-sm"><strong>Reuse:</strong> {preview.reused.join(", ") || "none"}</p>
          <p className="mt-1 text-sm"><strong>Affected days:</strong> {preview.affected_days.join(", ") || "not specified"}</p>
          <button className="button-primary mt-4 w-full" disabled={busy} onClick={onConfirm} type="button">
            Confirm replan
          </button>
        </div>
      )}
    </>
  );
}
