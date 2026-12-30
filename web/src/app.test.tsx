/** The app from its address bar down, with only the network replaced. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryHistory, RouterProvider } from "@tanstack/react-router";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type {
  BudgetOverview,
  NoDataOverview,
  SpendingOverview,
  ThreadView,
  TransactionRow,
  Transactions,
} from "./api/client";
import { makeRouter } from "./router";

const dates = {
  start: "2026-11-20",
  end: "2026-12-04",
  status: "current" as const,
  today: "2026-11-27",
  as_of: "2026-11-25",
  newest: "2026-11-24",
  through: "2026-11-25",
  previous: "2026-11-06",
  next: null,
  basis: null,
  data_from: null,
  gaps: [],
};

const line = {
  categories: ["Groceries"],
  since: "2026-11-20",
  missing: 0,
  changed: 0,
  extra: 0,
  gaps: [],
};

const budget: BudgetOverview = {
  ...dates,
  kind: "budget",
  lines: [
    {
      ...line,
      slug: "groceries",
      name: "Groceries",
      kind: "flexible",
      budget: 25000,
      actual: 31050,
      difference: -6050,
    },
    {
      ...line,
      slug: "rent_or_mortgage",
      name: "Rent or mortgage",
      kind: "fixed",
      budget: 78000,
      actual: 0,
      difference: 78000,
      missing: 1,
    },
    {
      ...line,
      slug: "other",
      name: "Everything else",
      kind: "flexible",
      budget: 0,
      actual: 0,
      difference: 0,
    },
  ],
  income: 200000,
  saved: 5000,
  target: 20000,
  next_payday: "2026-12-04",
  safe_to_spend: {
    remaining: 21240,
    available: 200000,
    carry: -1500,
    target: 20000,
    fixed: 78000,
    reserve: 0,
    spent: 31050,
    extra_pay: 0,
  },
  cash: {
    closing: 30000,
    charges: 0,
    saving: 0,
    flexible: 26000,
    balance: 4000,
    buffer: 10000,
    gap: 6000,
    cuts: [],
    uncovered: 6000,
  },
  withheld: [],
};

const cafe: TransactionRow = {
  id: 7,
  date: "2026-11-24",
  name: "Sample Cafe",
  memo: null,
  location: "Eastport",
  amount: -550,
  category: "shopping",
  merchant_id: 3,
  single: false,
};

const transactions: Transactions = {
  ...dates,
  rows: [cafe],
  review: [],
  categories: [
    { slug: "eating_out", name: "Eating out", group: "Food" },
    { slug: "shopping", name: "Shopping", group: "Lifestyle" },
  ],
};

const thread: ThreadView = {
  key: "2026-11-20",
  cycle: { start: "2026-11-20", end: "2026-12-04", status: "current" },
  items: [
    { id: "ti_1", as_of: null, content: { kind: "question", text: "What did I spend on tea?" } },
    {
      id: "ti_2",
      as_of: "2026-11-25",
      content: { kind: "answer", text: "$41.20 so far.", outcome: "answered", steps: [] },
    },
  ],
};

let replies: Record<string, unknown>;
let sent: { method: string; path: string; body: unknown }[];
let refusal: { status: number; detail: string } | null;

beforeEach(() => {
  sent = [];
  refusal = null;
  replies = {
    "/api/threads": {
      as_of: "2026-11-25",
      cycles: [{ key: "2026-11-20", start: "2026-11-20", end: "2026-12-04", status: "current" }],
    },
    "/api/threads/current": thread,
    "/api/threads/2026-11-20": thread,
    "/api/panel/overview/2026-11-20": budget,
    "/api/panel/transactions/2026-11-20": transactions,
  };
  vi.stubGlobal("fetch", async (request: Request) => {
    const path = new URL(request.url).pathname;
    if (request.method !== "GET") {
      sent.push({ method: request.method, path, body: await request.json() });
      if (refusal) return Response.json({ detail: refusal.detail }, { status: refusal.status });
      return new Response(null, { status: 204 });
    }
    return path in replies
      ? Response.json(replies[path])
      : Response.json({ detail: "There is no thread for that date." }, { status: 404 });
  });
});

function open(address: string) {
  const history = createMemoryHistory({ initialEntries: [address] });
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={queries}>
      <RouterProvider router={makeRouter(history)} />
    </QueryClientProvider>,
  );
  return history;
}

describe("the thread page", () => {
  it("opens this cycle from the bare address and names it in the link", async () => {
    const history = open("/");
    expect(await screen.findByText("What did I spend on tea?")).toBeVisible();
    expect(history.location.pathname).toBe("/t/2026-11-20");
  });

  it("marks the linked item and shows the linked page", async () => {
    open("/t/2026-11-20?item=ti_2&panel=transactions");
    const answer = await screen.findByText("$41.20 so far.");
    expect(answer.closest("li")).toHaveAttribute("aria-current", "true");
    expect(await screen.findByText("Sample Cafe")).toBeVisible();
  });

  it("has no chat box and no attach button yet", async () => {
    open("/t/2026-11-20");
    await screen.findByText("What did I spend on tea?");
    expect(screen.queryByRole("textbox")).toBeNull();
    expect(screen.queryByRole("button", { name: /attach|send/i })).toBeNull();
  });

  it("says when a link names no thread", async () => {
    open("/t/2020-01-01");
    expect(await screen.findByText("There is no thread for that date.")).toBeVisible();
  });
});

describe("the Overview", () => {
  it("shows every figure with its dates", async () => {
    open("/t/2026-11-20");
    expect((await screen.findAllByText("$212.40"))[0]).toBeVisible();
    expect(screen.getByText(/As of 25 Nov 2026\. Newest transaction 24 Nov\./)).toBeVisible();
    // Days left count from today, and the marks stop at the last day with data.
    expect(screen.getByRole("img", { name: "6 of 14 days left in this cycle" })).toBeVisible();
    const row = screen.getByRole("row", { name: /Groceries/ });
    expect(
      within(row)
        .getAllByRole("cell")
        .map((cell) => cell.textContent),
    ).toEqual(["$250.00", "$310.50", "−$60.50over"]);
    expect(screen.getByRole("row", { name: /Rent.*1 charge not seen/ })).toBeVisible();
    expect(screen.queryByText("Everything else")).toBeNull();
    expect(screen.getByText("$50.00 of $200.00")).toBeVisible();
    expect(screen.getByText("You may run low before payday")).toBeVisible();
  });

  it("explains a withheld figure instead of showing zero", async () => {
    replies["/api/panel/overview/2026-11-20"] = {
      ...budget,
      safe_to_spend: null,
      cash: null,
      withheld: ["gap"],
      gaps: [{ after: "2026-11-21", before: "2026-11-24" }],
    } satisfies BudgetOverview;
    open("/t/2026-11-20");
    expect(await screen.findByText("Safe to spend is hidden")).toBeVisible();
    expect(screen.getByText(/no rows between 21 Nov and 24 Nov/)).toBeVisible();
    expect(screen.queryByText("Until payday on 4 Dec")).toBeNull();
  });

  it("steps back to spending only, and says why", async () => {
    replies["/api/panel/overview/2026-11-06"] = {
      ...dates,
      start: "2026-11-06",
      end: "2026-11-20",
      status: "finished",
      previous: null,
      next: "2026-11-20",
      kind: "spending",
      basis: "budget",
      lines: [{ slug: "groceries", name: "Groceries", spent: 9900 }],
      total: 9900,
    } satisfies SpendingOverview;
    const history = open("/t/2026-11-20");
    await userEvent.click(await screen.findByRole("button", { name: "Earlier cycle" }));
    expect(await screen.findByText("Before your first budget")).toBeVisible();
    expect(history.location.search).toContain("2026-11-06");
    expect(screen.getByRole("button", { name: "Earlier cycle" })).toBeDisabled();
    expect(screen.queryByText("Savings")).toBeNull();
  });

  it("keeps figures on screen when a refresh fails, and says so", async () => {
    open("/t/2026-11-20");
    expect(await screen.findByText("Until payday on 4 Dec")).toBeVisible();
    delete replies["/api/panel/overview/2026-11-20"];
    window.dispatchEvent(new Event("visibilitychange"));
    expect(await screen.findByRole("alert")).toBeVisible();
    expect(screen.getByText("Until payday on 4 Dec")).toBeVisible();
  });

  it("names missing dates on a line that adds up over several cycles", async () => {
    replies["/api/panel/overview/2026-11-20"] = {
      ...budget,
      lines: [
        {
          ...line,
          slug: "insurance",
          name: "Insurance",
          kind: "reserve",
          since: "2026-10-09",
          budget: 9000,
          actual: 0,
          difference: 9000,
          gaps: [{ after: "2026-11-02", before: "2026-11-05" }],
        },
      ],
    } satisfies BudgetOverview;
    open("/t/2026-11-20");
    expect(await screen.findByText(/missing between 2 Nov and 5 Nov/)).toBeVisible();
  });

  it("says there is no data for a cycle newer than the last upload", async () => {
    replies["/api/panel/overview/2026-11-20"] = {
      ...dates,
      as_of: "2026-11-17",
      through: null,
      kind: "no_data",
    } satisfies NoDataOverview;
    open("/t/2026-11-20");
    expect(await screen.findByText("No data for these dates yet")).toBeVisible();
    expect(screen.queryByText("$0.00")).toBeNull();
  });
});

describe("changing a category", () => {
  const chip = { name: /Change category, now Shopping, for Sample Cafe/ };

  it("changes the merchant unless told otherwise, then refetches the panel", async () => {
    open("/t/2026-11-20?panel=transactions");
    await userEvent.click(await screen.findByRole("button", chip));
    replies["/api/panel/transactions/2026-11-20"] = {
      ...transactions,
      rows: [{ ...cafe, category: "eating_out" }],
    };
    await userEvent.click(screen.getByRole("button", { name: "Eating out" }));
    expect(await screen.findByRole("button", { name: /now Eating out/ })).toBeVisible();
    expect(sent).toEqual([
      { method: "PATCH", path: "/api/merchants/3/category", body: { category: "eating_out" } },
    ]);
  });

  it("can change one purchase alone", async () => {
    open("/t/2026-11-20?panel=transactions");
    await userEvent.click(await screen.findByRole("button", chip));
    await userEvent.click(screen.getByRole("radio", { name: "Just this one" }));
    await userEvent.click(screen.getByRole("button", { name: "Eating out" }));
    expect(sent[0]?.path).toBe("/api/transactions/7/category");
  });

  it("keeps the choice open and says why when the server refuses", async () => {
    refusal = { status: 409, detail: "This is confirmed as your pay." };
    open("/t/2026-11-20?panel=transactions");
    await userEvent.click(await screen.findByRole("button", chip));
    await userEvent.click(screen.getByRole("button", { name: "Eating out" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This is confirmed as your pay.");
    expect(screen.getByRole("dialog")).toBeVisible();
  });

  it("accepts an unsure category in one tap", async () => {
    replies["/api/panel/transactions/2026-11-20"] = {
      ...transactions,
      review: [{ transaction: cafe, reason: "low" }],
    };
    open("/t/2026-11-20?panel=transactions");
    await userEvent.click(await screen.findByRole("button", { name: "Yes, Shopping" }));
    expect(sent).toEqual([
      { method: "PATCH", path: "/api/merchants/3/category", body: { category: "shopping" } },
    ]);
  });
});
