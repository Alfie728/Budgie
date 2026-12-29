import { Link } from "@tanstack/react-router";
import type { Sidebar } from "@/api/client";
import { period } from "@/lib/format";
import type { PanelView } from "@/lib/panel";
import { Brand, ColumnToggle } from "./top-bar";

const link =
  "flex min-h-10 flex-col justify-center rounded-xs px-3 py-1.5 hover:bg-pick aria-[current=page]:bg-pick aria-[current=page]:font-semibold pointer-coarse:min-h-11";

/** Setup, then each cycle since the first budget, newest first. */
export function Threads({
  cycles,
  failed,
  thread,
  page,
  onHide,
}: {
  /** Undefined until they are known. */
  cycles: Sidebar["cycles"] | undefined;
  failed: boolean;
  thread: string;
  /** A thread opens on the page already open. */
  page: PanelView["page"] | null;
  onHide: () => void;
}) {
  const entry = (key: string) => ({
    params: { key },
    activeProps: {},
    "aria-current": key === thread ? ("page" as const) : undefined,
    className: link,
  });
  return (
    <nav aria-label="Threads" className="flex h-full flex-col">
      <div className="flex h-16 shrink-0 items-center justify-between border-b border-line pr-2 pl-4">
        <Brand />
        <ColumnToggle side="threads" open onToggle={onHide} />
      </div>
      <div className="flex min-h-0 flex-1 flex-col gap-1 overflow-y-auto p-3">
        <Link to="/t/$key" search={{}} {...entry("setup")}>
          Setup
        </Link>
        {cycles?.map((cycle) => (
          <Link
            key={cycle.key}
            to="/t/$key"
            search={page === "transactions" ? { panel: page } : {}}
            {...entry(cycle.key)}
          >
            {period(cycle.start, cycle.end)}
            {cycle.status === "current" && (
              <span className="text-sm font-normal text-soft">This cycle</span>
            )}
          </Link>
        ))}
        {cycles?.length === 0 && (
          <p className="px-3 py-2 text-sm text-soft">
            Your cycles appear here once you have a budget.
          </p>
        )}
        {failed && !cycles && (
          <p className="px-3 py-2 text-sm text-soft">Your cycles could not be loaded.</p>
        )}
      </div>
    </nav>
  );
}
