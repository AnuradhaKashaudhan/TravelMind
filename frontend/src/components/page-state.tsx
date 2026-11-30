import { AlertCircle, LoaderCircle } from "lucide-react";

export function LoadingState({ label = "Loading…" }: { label?: string }) {
  return (
    <div className="flex items-center gap-3 py-12 text-slate-600" aria-live="polite">
      <LoaderCircle className="animate-spin" size={20} aria-hidden="true" />
      <span>{label}</span>
    </div>
  );
}

export function ErrorState({ message }: { message: string }) {
  return (
    <div className="rounded-xl border border-red-200 bg-red-50 p-5 text-red-900" role="alert">
      <div className="flex gap-2 font-medium">
        <AlertCircle size={20} aria-hidden="true" />
        Something went wrong
      </div>
      <p className="mt-2 text-sm">{message}</p>
    </div>
  );
}

export function EmptyState({ title, children }: { title: string; children?: React.ReactNode }) {
  return (
    <div className="rounded-2xl border border-dashed border-ink/20 bg-white p-10 text-center">
      <h2 className="font-semibold text-ink">{title}</h2>
      {children && <div className="mt-2 text-sm text-slate-600">{children}</div>}
    </div>
  );
}
