/** What the money side of the page shows, as it is written in a link: `transactions:2026-11-06`. */
export type Page = "overview" | "transactions";

export interface PanelView {
  page: Page;
  /** A period's first day, or null for the thread's own cycle. */
  cycle: string | null;
}

export interface ThreadSearch {
  item?: string;
  panel?: string;
  /** On a phone the chat slides over the money. This opens it. */
  chat?: "open";
}

const PAGES: readonly string[] = ["overview", "transactions"];

export function readPanel(value: string | undefined): PanelView | null {
  if (!value) return null;
  const [page = "", cycle] = value.split(":");
  if (!PAGES.includes(page)) return null;
  return {
    page: page as Page,
    cycle: cycle && /^\d{4}-\d{2}-\d{2}$/.test(cycle) ? cycle : null,
  };
}

export function writePanel({ page, cycle }: PanelView): string {
  return cycle ? `${page}:${cycle}` : page;
}

export function readSearch(search: Record<string, unknown>): ThreadSearch {
  const found: ThreadSearch = {};
  if (typeof search.item === "string") found.item = search.item;
  if (typeof search.panel === "string") found.panel = search.panel;
  if (search.chat === "open") found.chat = "open";
  return found;
}
