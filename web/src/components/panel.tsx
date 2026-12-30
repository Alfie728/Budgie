import type { PanelView } from "@/lib/panel";
import { cn } from "@/lib/utils";
import { Overview } from "./overview";
import { Transactions } from "./transactions";

const PAGES = [
  { page: "overview", name: "Overview" },
  { page: "transactions", name: "Transactions" },
] as const;

/** The live view of the money, beside the thread or in a sheet over it. */
export function Panel({
  view,
  home,
  onChange,
}: {
  view: PanelView;
  /** The thread's own cycle, or `current` for Setup. */
  home: string;
  onChange: (view: PanelView) => void;
}) {
  const cycle = view.cycle ?? home;
  const step = (to: string) => onChange({ page: view.page, cycle: to === home ? null : to });
  const Page = view.page === "overview" ? Overview : Transactions;
  return (
    <div>
      <div role="group" aria-label="Panel page" className="mb-4 flex gap-1 border-b border-line">
        {PAGES.map(({ page, name }) => (
          <button
            key={page}
            type="button"
            aria-pressed={view.page === page}
            onClick={() => onChange({ page, cycle: view.cycle })}
            className={cn(
              "-mb-px min-h-10 border-b-2 px-3 text-sm",
              view.page === page
                ? "border-ink font-semibold"
                : "border-transparent text-soft hover:text-ink",
            )}
          >
            {name}
          </button>
        ))}
      </div>
      <Page cycle={cycle} onStep={step} />
    </div>
  );
}
