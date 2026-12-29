import { Link } from "@tanstack/react-router";
import { Tooltip, TooltipContent, TooltipTrigger } from "@ui-sdk/react/tooltip";
import { Menu, MenuContent, MenuItem, MenuSeparator, MenuTrigger } from "@ui-sdk/react/menu";
import { ChevronDown, ChevronLeft, ChevronRight, PanelLeft, PanelRight } from "lucide-react";
import { useRef, type ReactNode } from "react";
import type { PanelPeriod, Sidebar } from "@/api/client";
import type { Side } from "@/lib/columns";
import { period } from "@/lib/format";
import { writePanel, type PanelView } from "@/lib/panel";
import { useGlide } from "@/lib/glide";
import { cn, useWide } from "@/lib/utils";
import { Button } from "./ui/button";

/**
 * Shows or hides a side column. It is one button, fixed to the column's edge: just inside the column
 * when that is open, and just outside when it is hidden. So the column pushes it along as it slides.
 */
export function ColumnToggle({
  side,
  open,
  onToggle,
}: {
  side: Side;
  open: boolean;
  onToggle: () => void;
}) {
  const label = `${open ? "Hide" : "Show"} ${side}`;
  const threads = side === "threads";
  const Icon = threads ? PanelLeft : PanelRight;
  return (
    <Tooltip>
      <TooltipTrigger
        render={
          <Button
            id={`${side}-toggle`}
            className={cn(
              "toggle absolute",
              threads ? "left-3" : "right-3",
              // Its own width, then the gap on each side of the edge.
              open &&
                (threads
                  ? "-translate-x-[calc(100%+1.25rem)]"
                  : "translate-x-[calc(100%+1.25rem)]"),
            )}
            variant="quiet"
            size="icon"
            aria-label={label}
            onClick={onToggle}
          />
        }
      >
        <Icon className="size-5" aria-hidden />
      </TooltipTrigger>
      <TooltipContent
        side="bottom"
        sideOffset={6}
        className="rounded-xs border border-edge bg-card px-2.5 py-1.5 text-sm text-ink"
      >
        {label}
      </TooltipContent>
    </Tooltip>
  );
}

export function Brand({ className }: { className?: string }) {
  return (
    <Link
      to="/t/$key"
      params={{ key: "current" }}
      search={{}}
      className={cn(
        "arrive flex min-h-11 items-center gap-2 text-lg font-bold tracking-tight",
        className,
      )}
    >
      <img src="/budgie.svg" alt="" className="size-7" />
      <span className="max-[24rem]:sr-only">Budgie</span>
    </Link>
  );
}

export function TopBar({ children }: { children?: ReactNode }) {
  return (
    <header className="relative flex h-16 shrink-0 items-center gap-1 border-b border-line pr-1 pl-4 lg:px-3">
      {children}
    </header>
  );
}

const tab =
  "flex min-h-10 items-center justify-center rounded-xs px-3 pointer-coarse:min-h-11 hover:bg-pick aria-[current=page]:font-semibold";

/** The pages. A wide screen has them in the top bar, a phone below the answer. */
export function Tabs({ thread, view }: { thread: string; view: PanelView | null }) {
  const wide = useWide();
  // Setup has no cycle of its own, so its links lead back to this one.
  const key = view ? thread : "current";
  const nav = useRef<HTMLElement>(null);
  useGlide(nav);
  const page = (name: string, value: PanelView["page"]) => (
    <Link
      to="/t/$key"
      params={{ key }}
      search={{ panel: writePanel({ page: value, cycle: view?.cycle ?? null }) }}
      activeProps={{}}
      aria-current={view?.page === value ? "page" : undefined}
      className={`${tab} ${wide ? "aria-[current=page]:bg-pick" : "flex-1 aria-[current=page]:bg-raised"}`}
    >
      {name}
    </Link>
  );
  return (
    <nav
      ref={nav}
      aria-label="Pages"
      className={wide ? "mr-auto flex gap-1" : "flex gap-1 rounded-xs bg-pick p-1"}
    >
      {page("Overview", "overview")}
      {page("Transactions", "transactions")}
    </nav>
  );
}

const item =
  "flex min-h-10 items-center justify-between gap-6 rounded-xs px-3 outline-none data-highlighted:bg-bubble aria-[current=page]:font-semibold pointer-coarse:min-h-11";

/**
 * A phone has no room for the threads, so the dates open a list of them. The arrows go to the cycles
 * beside this one.
 */
export function CyclePicker({
  data,
  cycles,
  page,
  onStep,
}: {
  /** The dates on screen, or undefined while they load and on Setup. */
  data: PanelPeriod | undefined;
  cycles: Sidebar["cycles"];
  page: PanelView["page"] | null;
  onStep: (cycle: string) => void;
}) {
  const { previous, next } = data ?? {};
  return (
    <div className="flex items-center">
      {data && (
        <Button
          variant="quiet"
          size="icon"
          aria-label="Earlier cycle"
          disabled={!previous}
          focusableWhenDisabled
          onClick={() => previous && onStep(previous)}
        >
          <ChevronLeft className="size-5" aria-hidden />
        </Button>
      )}
      <Menu>
        <MenuTrigger className="flex min-h-10 items-center gap-1.5 rounded-xs px-2 font-semibold whitespace-nowrap hover:bg-pick data-open:bg-pick pointer-coarse:min-h-11">
          {data ? period(data.start, data.end) : page ? "Choose a cycle" : "Setup"}
          <ChevronDown className="size-4" aria-hidden />
        </MenuTrigger>
        <MenuContent
          align="end"
          sideOffset={6}
          className="max-h-(--available-height) min-w-60 overflow-y-auto rounded-xs border border-edge bg-card p-1 text-ink shadow-2xl transition-opacity duration-100 data-ending-style:opacity-0 data-starting-style:opacity-0"
        >
          {cycles.map((cycle) => (
            <MenuItem
              key={cycle.key}
              className={item}
              label={period(cycle.start, cycle.end)}
              render={
                <Link
                  to="/t/$key"
                  params={{ key: cycle.key }}
                  search={page === "transactions" ? { panel: page } : {}}
                  activeProps={{}}
                  aria-current={cycle.start === data?.start ? "page" : undefined}
                />
              }
            >
              {period(cycle.start, cycle.end)}
              {cycle.status === "current" && (
                <span className="text-sm font-normal text-soft">This cycle</span>
              )}
            </MenuItem>
          ))}
          {cycles.length > 0 && <MenuSeparator className="my-1 h-px bg-line" />}
          <MenuItem
            className={item}
            render={
              <Link
                to="/t/$key"
                params={{ key: "setup" }}
                search={{}}
                activeProps={{}}
                aria-current={page ? undefined : "page"}
              />
            }
          >
            Setup
          </MenuItem>
        </MenuContent>
      </Menu>
      {data && next && (
        <Button variant="quiet" size="icon" aria-label="Later cycle" onClick={() => onStep(next)}>
          <ChevronRight className="size-5" aria-hidden />
        </Button>
      )}
    </div>
  );
}

/**
 * The way to cycles that have no thread, which are those before the first budget. The threads lead
 * to the rest, so this shows only where they stop.
 */
export function OlderCycles({
  data,
  cycles,
  onStep,
}: {
  data: PanelPeriod;
  cycles: Sidebar["cycles"];
  onStep: (cycle: string) => void;
}) {
  const { previous, next } = data;
  const listed = (start: string | null) => cycles.some((cycle) => cycle.start === start);
  const older = !listed(data.start);
  if (!older && (!previous || listed(previous))) return null;
  return (
    <div className="mt-8 flex justify-between gap-3">
      <Button
        disabled={!previous}
        focusableWhenDisabled
        onClick={() => previous && onStep(previous)}
      >
        <ChevronLeft className="size-4" aria-hidden />
        Earlier cycle
      </Button>
      {older && next && (
        <Button onClick={() => onStep(next)}>
          Later cycle
          <ChevronRight className="size-4" aria-hidden />
        </Button>
      )}
    </div>
  );
}
