/** The widths of the side columns, in rem, so they grow with the reader's text. */
export type Widths = { threads: number; chat: number };
export type Side = keyof Widths;

const LIMITS = { threads: { min: 11, max: 20 }, chat: { min: 18, max: 40 } };
const USUAL: Widths = { threads: 12.5, chat: 24 };
const KEY = "budgie:widths";

/** The widths last chosen by dragging. The browser remembers them. */
export function readWidths(): Widths {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) ?? "{}") as Partial<Widths> | null;
    const read = (side: Side) =>
      Number.isFinite(saved?.[side]) ? Number(saved?.[side]) : USUAL[side];
    return { threads: read("threads"), chat: read("chat") };
  } catch {
    return USUAL;
  }
}

export function saveWidths(widths: Widths): void {
  localStorage.setItem(KEY, JSON.stringify(widths));
}

/**
 * How wide each open column is, and how far it can go. The money always keeps enough room for its
 * own header, so in a narrow window the chat gives way first, then the threads.
 */
export function fitColumns(chosen: Widths, open: Record<Side, boolean>, room: number) {
  // With the threads hidden, the money's header also has their button.
  const money = open.threads ? 30 : 36;
  const wanted = (side: Side) =>
    open[side] ? Math.min(Math.max(chosen[side], LIMITS[side].min), LIMITS[side].max) : 0;
  const give = (side: Side, taken: number) =>
    open[side] ? Math.max(LIMITS[side].min, Math.min(wanted(side), room - money - taken)) : 0;
  const chat = give("chat", wanted("threads"));
  const threads = give("threads", chat);
  const limits = (side: Side, taken: number) => ({
    min: LIMITS[side].min,
    max: Math.max(LIMITS[side].min, Math.min(LIMITS[side].max, room - money - taken)),
  });
  return {
    money,
    widths: { threads, chat },
    limits: { threads: limits("threads", chat), chat: limits("chat", threads) },
  };
}
