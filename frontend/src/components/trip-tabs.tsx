import Link from "next/link";

const tabs = [
  ["Overview", ""],
  ["Live run", "/live"],
  ["Itinerary", "/itinerary"],
  ["Map", "/map"],
  ["Budget", "/budget"],
  ["Versions", "/versions"],
  ["Approvals", "/approvals"],
  ["Share", "/share"],
] as const;

export function TripTabs({ tripId, active }: { tripId: string; active: string }) {
  return (
    <nav aria-label="Trip workspace" className="mt-7 flex gap-2 overflow-x-auto border-b border-ink/10 pb-2">
      {tabs.map(([label, suffix]) => {
        const selected = active === suffix;
        return (
          <Link
            aria-current={selected ? "page" : undefined}
            className={`whitespace-nowrap rounded-lg px-3 py-2 text-sm font-medium ${selected ? "bg-ink text-white" : "text-slate-600 hover:bg-white hover:text-ink"}`}
            href={`/trips/${tripId}${suffix}`}
            key={label}
          >
            {label}
          </Link>
        );
      })}
    </nav>
  );
}
