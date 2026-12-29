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
 * Hides a side column from inside it, or brings it back from the money's header. Only one of the
 * two is on screen, at the edge the column opens from.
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
  const Icon = side === "threads" ? PanelLeft : PanelRight;
  return (
    <Tooltip>
      <TooltipTrigger
        render={
          <Button
            id={toggleId(side, open)}
            className={open ? undefined : "arrive"}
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

export function toggleId(side: Side, open: boolean): string {
  return `${open ? "hide" : "show"}-${side}`;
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
      <span className="max-[24rem]:sr-only lg:@max-[47rem]:sr-only">Budgie</span>
    </Link>
  );
}

export function TopBar({ children }: { children?: ReactNode }) {
  return (
    <header className="@container relative flex h-16 shrink-0 items-center gap-1 border-b border-line pr-1 pl-4 lg:px-3">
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
  useGlide(nav, "left");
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
 * The dates on screen, and the arrows to the ones beside them. With the threads out of sight, the
 * dates open a list of them.
 */
export function CyclePicker({
  data,
  cycles,
  page,
  listed,
  onStep,
}: {
  /** The dates on screen, or undefined while they load and on Setup. */
  data: PanelPeriod | undefined;
  cycles: Sidebar["cycles"];
  page: PanelView["page"] | null;
  listed: boolean;
  onStep: (cycle: string) => void;
}) {
  const wide = useWide();
  const picker = useRef<HTMLDivElement>(null);
  useGlide(picker, "right");
  const { previous, next } = data ?? {};
  const dates = data && period(data.start, data.end, wide);
  // The year goes when the other columns leave the money little room.
  const label = !dates ? (
    page ? (
      "Choose a cycle"
    ) : (
      "Setup"
    )
  ) : wide ? (
    <span>
      {dates.slice(0, -4)}
      <span className="@max-[47rem]:hidden">{dates.slice(-4)}</span>
    </span>
  ) : (
    dates
  );
  return (
    <div ref={picker} className="flex items-center">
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
      {listed ? (
        <Menu>
          <MenuTrigger className="flex min-h-10 items-center gap-1.5 rounded-xs px-2 font-semibold whitespace-nowrap hover:bg-pick data-open:bg-pick pointer-coarse:min-h-11">
            {label}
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
      ) : (
        data && <span className="px-2 font-semibold whitespace-nowrap">{label}</span>
      )}
      {data && (wide || next) && (
        <Button
          variant="quiet"
          size="icon"
          aria-label="Later cycle"
          disabled={!next}
          focusableWhenDisabled
          onClick={() => next && onStep(next)}
        >
          <ChevronRight className="size-5" aria-hidden />
        </Button>
      )}
    </div>
  );
}
