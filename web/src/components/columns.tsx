import { Resizable, ResizableHandle, ResizablePanel } from "@ui-sdk/react/resizable";
import { useState, type ReactNode } from "react";
import { fitColumns, readWidths, saveWidths, type Side, type Widths } from "@/lib/columns";
import { useRoom } from "@/lib/utils";

/**
 * The money, with the threads and the chat at its sides. Each side has an edge to drag. Its width
 * stays as chosen when the window or the other side changes. A side with no content is hidden.
 */
export function Columns({
  threads,
  chat,
  onHide,
  children,
}: {
  threads: ReactNode;
  chat: ReactNode;
  /** An edge was moved far enough to put its column away. */
  onHide: (side: Side, byKeyboard: boolean) => void;
  children: ReactNode;
}) {
  const room = useRoom();
  const [chosen, setChosen] = useState(readWidths);
  // The widths while an edge is moving. Zero is a column about to be hidden.
  const [moving, setMoving] = useState<Widths | null>(null);
  const open = { threads: !!threads, chat: !!chat };
  const { money, widths, limits } = fitColumns(chosen, open, room);

  const shown = moving ?? widths;
  const layout = [
    ...(threads ? [shown.threads] : []),
    room - shown.threads - shown.chat,
    ...(chat ? [shown.chat] : []),
  ].map((width) => (width / room) * 100);
  const read = (sizes: number[]): Widths => ({
    threads: threads ? ((sizes[0] ?? 0) / 100) * room : 0,
    chat: chat ? ((sizes.at(-1) ?? 0) / 100) * room : 0,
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
    defaultSize: `${widths[side]}rem` as const,
    minSize: `${limits[side].min}rem` as const,
    maxSize: `${limits[side].max}rem` as const,
    collapsible: true,
    className: "overflow-hidden",
  });
  return (
    <Resizable
      className="flex-1 lg:min-h-0"
      layout={layout}
      // One rem for each key press, and five with Shift.
      step={100 / room}
      largeStep={500 / room}
      onLayoutChange={(sizes, { reason }) => {
        if (reason === "resize") return;
        const next = read(sizes);
        // An edge put back where it started, as Escape does, never commits.
        const back = Math.abs(next.threads - widths.threads) + Math.abs(next.chat - widths.chat);
        setMoving(back < 0.01 ? null : next);
      }}
      onLayoutCommit={(sizes, { event }) => settle(sizes, event instanceof KeyboardEvent)}
    >
      {threads && <ResizablePanel {...panel("threads")}>{threads}</ResizablePanel>}
      {threads && <Edge label="Resize threads" />}
      <ResizablePanel
        key="money"
        id="money-column"
        minSize={`${money}rem`}
        className="flex flex-col"
      >
        {children}
      </ResizablePanel>
      {chat && <Edge label="Resize chat" />}
      {chat && <ResizablePanel {...panel("chat")}>{chat}</ResizablePanel>}
    </Resizable>
  );
}

/** A line between two columns. The margin gives back its pixel, so the columns fill the window. */
function Edge({ label }: { label: string }) {
  return (
    <ResizableHandle
      aria-label={label}
      className="relative z-10 -mr-px w-px bg-line outline-none before:absolute before:-inset-x-px before:inset-y-0 before:transition-colors before:duration-150 focus-visible:before:bg-ink data-dragging:before:bg-edge data-hovering:before:bg-edge"
    />
  );
}
