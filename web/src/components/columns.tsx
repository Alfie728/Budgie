import { Resizable, ResizableHandle, ResizablePanel } from "@ui-sdk/react/resizable";
import { useEffect, useRef, useState, type ReactNode } from "react";
import {
  fitColumns,
  MONEY,
  readWidths,
  saveWidths,
  USUAL,
  type Side,
  type Widths,
} from "@/lib/columns";
import { cn, useRoom } from "@/lib/utils";

/**
 * The money, with the threads and the chat at its sides. Each side has an edge to drag. Its width
 * stays as chosen when the window or the other side changes. A side slides as it opens or hides, and
 * the money takes up the room as it goes.
 */
export function Columns({
  threads,
  chat,
  open,
  onHide,
  children,
}: {
  threads: ReactNode;
  chat: ReactNode;
  open: Record<Side, boolean>;
  /** An edge was moved far enough to put its column away. */
  onHide: (side: Side, byKeyboard: boolean) => void;
  children: ReactNode;
}) {
  const room = useRoom();
  const [chosen, setChosen] = useState(readWidths);
  // The widths while an edge is moving. Zero is a column about to be hidden.
  const [moving, setMoving] = useState<Widths | null>(null);
  const { widths, limits } = fitColumns(chosen, open, room);

  // What was open when the columns last stood still. A hidden column stays until it has slid away.
  const [still, setStill] = useState(open);
  // A width put back to the usual one slides there too.
  const [resetting, setResetting] = useState(false);
  const sliding = resetting || still.threads !== open.threads || still.chat !== open.chat;
  const there = { threads: open.threads || still.threads, chat: open.chat || still.chat };
  // Its content keeps its full width as it goes, so nothing in it wraps again.
  const full = fitColumns(chosen, there, room).widths;
  const group = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!sliding) return;
    let current = true;
    const wait = async () => {
      const running = () =>
        [...(group.current?.children ?? [])].flatMap((column) => column.getAnimations());
      while (running().length) await Promise.allSettled(running().map((a) => a.finished));
      if (!current) return;
      setStill({ threads: open.threads, chat: open.chat });
      setResetting(false);
    };
    void wait();
    return () => {
      current = false;
    };
  }, [sliding, open.threads, open.chat]);

  const slides = sliding && !moving;
  const shown = moving ?? widths;
  const layout = [
    ...(there.threads ? [shown.threads] : []),
    room - shown.threads - shown.chat,
    ...(there.chat ? [shown.chat] : []),
  ].map((width) => (width / room) * 100);
  const read = (sizes: number[]): Widths => ({
    threads: there.threads ? ((sizes[0] ?? 0) / 100) * room : 0,
    chat: there.chat ? ((sizes.at(-1) ?? 0) / 100) * room : 0,
  });

  const settle = (sizes: number[], byKeyboard: boolean) => {
    const next = read(sizes);
    const kept = { ...chosen };
    for (const side of ["threads", "chat"] as const) {
      if (!open[side]) continue;
      if (next[side] < 0.01) onHide(side, byKeyboard);
      // A column that did not move may be narrower than its chosen width, for want of room.
      else if (Math.abs(next[side] - widths[side]) > 0.01) kept[side] = next[side];
    }
    setMoving(null);
    setChosen(kept);
    saveWidths(kept);
  };

  const panel = (side: Side) => ({
    id: `${side}-column`,
    // As a percentage, like the size it is given a moment later. A change of unit stops the slide.
    defaultSize: (widths[side] / room) * 100,
    minSize: `${limits[side].min}rem` as const,
    maxSize: `${limits[side].max}rem` as const,
    collapsible: true,
    // On the column itself, so it is there from the moment the column is added.
    className: cn("column", slides && "slides", side === "threads" && "justify-end"),
    children: (
      <div className="shrink-0" style={{ width: sliding ? `max(100%, ${full[side]}rem)` : "100%" }}>
        {side === "threads" ? threads : chat}
      </div>
    ),
  });
  return (
    <Resizable
      ref={group}
      // Clipped, or the line at the edge of a hidden column gives the window scrollbars.
      className="flex-1 lg:min-h-0 lg:overflow-clip"
      data-sliding={slides ? "" : undefined}
      layout={layout}
      // One rem for each key press, and five with Shift.
      step={100 / room}
      largeStep={500 / room}
      onLayoutChange={(sizes, { reason, event }) => {
        if (reason === "resize") return;
        // The library's name for both Enter and a double-click on an edge.
        if (reason === "collapse") {
          const side = open.threads && (sizes[0] ?? 0) < 0.01 ? "threads" : "chat";
          if (event instanceof KeyboardEvent) return onHide(side, true);
          const reset = { ...chosen, [side]: USUAL[side] };
          setChosen(reset);
          saveWidths(reset);
          return setResetting(true);
        }
        const next = read(sizes);
        // An edge put back where it started, as Escape does, never commits.
        const back = Math.abs(next.threads - widths.threads) + Math.abs(next.chat - widths.chat);
        setMoving(back < 0.01 ? null : next);
      }}
      onLayoutCommit={(sizes, { event }) => settle(sizes, event instanceof KeyboardEvent)}
    >
      {there.threads && <ResizablePanel {...panel("threads")} />}
      {there.threads && <Edge label="Resize threads" disabled={!open.threads} />}
      <ResizablePanel
        key="money"
        id="money-column"
        minSize={`${MONEY}rem`}
        // Above the columns beside it, because their buttons are in its header.
        className="relative flex basis-0! flex-col lg:z-1"
      >
        {children}
      </ResizablePanel>
      {there.chat && <Edge label="Resize chat" disabled={!open.chat} />}
      {there.chat && <ResizablePanel {...panel("chat")} />}
    </Resizable>
  );
}

/** A line between two columns. The margin gives back its pixel, so the columns fill the window. */
function Edge({ label, disabled }: { label: string; disabled: boolean }) {
  return (
    <ResizableHandle
      aria-label={label}
      disabled={disabled}
      className="relative z-10 -mr-px w-px bg-line outline-none before:absolute before:-inset-x-px before:inset-y-0 before:transition-colors before:duration-150 focus-visible:before:bg-ink data-dragging:before:bg-edge data-hovering:before:bg-edge"
    />
  );
}
