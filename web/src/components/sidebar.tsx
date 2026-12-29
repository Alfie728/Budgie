import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { threadsQuery } from "@/api/queries";
import { period } from "@/lib/format";

const link =
  "flex min-h-10 flex-col justify-center rounded-md px-3 py-1.5 text-sm hover:bg-white aria-[current=page]:bg-white aria-[current=page]:font-semibold";

/** Setup, then each cycle since the first budget, newest first. */
export function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const { data, error } = useQuery(threadsQuery);
  return (
    <nav aria-label="Threads" className="flex h-full flex-col gap-1 overflow-y-auto p-3">
      <Link
        to="/t/$key"
        params={{ key: "setup" }}
        search={{}}
        className={link}
        onClick={onNavigate}
      >
        Setup
      </Link>
      {data?.cycles.map((cycle) => (
        <Link
          key={cycle.key}
          to="/t/$key"
          params={{ key: cycle.key }}
          search={{}}
          className={link}
          onClick={onNavigate}
        >
          {period(cycle.start, cycle.end)}
          {cycle.status === "current" && (
            <span className="text-xs font-normal text-soft">This cycle</span>
          )}
        </Link>
      ))}
      {data?.cycles.length === 0 && (
        <p className="px-3 py-2 text-sm text-soft">
          Your cycles appear here once you confirm a budget.
        </p>
      )}
      {error && <p className="px-3 py-2 text-sm text-soft">Your cycles could not be loaded.</p>}
    </nav>
  );
}
