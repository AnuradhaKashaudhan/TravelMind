import Link from "next/link";

export default function NotFound() {
  return (
    <main className="mx-auto max-w-xl px-6 py-24 text-center">
      <p className="text-sm font-semibold uppercase tracking-[0.2em] text-coral">404</p>
      <h1 className="mt-3 text-3xl font-semibold text-ink">That page wandered off</h1>
      <p className="mt-3 text-slate-600">The page may have moved or the shared link may have expired.</p>
      <Link className="button-primary mt-8 inline-flex" href="/trips">Back to trips</Link>
    </main>
  );
}
