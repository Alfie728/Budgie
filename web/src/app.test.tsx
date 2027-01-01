/** The app from its address bar down, with only the network replaced. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryHistory, RouterProvider } from "@tanstack/react-router";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type {
  BudgetOverview,
  NoDataOverview,
  SpendingOverview,
  Step,
  StreamEvent,
  ThreadView,
  TransactionRow,
  Transactions,
} from "./api/client";
import { makeRouter } from "./router";
import { screenSize } from "./test-setup";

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
  can_ask: true,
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
/** The answer to a question, sent an event at a time by the test. */
let incoming: ReturnType<typeof stream>;

function stream() {
  const bytes = new TextEncoder();
  let to: ReadableStreamDefaultController<Uint8Array>;
  const body = new ReadableStream<Uint8Array>({ start: (controller) => void (to = controller) });
  return {
    body,
    send: (event: StreamEvent) => to.enqueue(bytes.encode(`data: ${JSON.stringify(event)}\n\n`)),
    end: () => to.close(),
    cut: () => to.error(new TypeError("network error")),
  };
}

beforeEach(() => {
  sent = [];
  refusal = null;
  incoming = stream();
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
      if (path.endsWith("/messages")) return new Response(incoming.body);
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

  it("says when a link names no thread", async () => {
    open("/t/2020-01-01");
    expect(await screen.findByRole("heading", { name: "This page can't be opened" })).toBeVisible();
    expect(screen.getByText("There is no thread for that date.")).toBeVisible();
  });
});

describe("moving around", () => {
  it("moves the chat with the money when that cycle has a thread", async () => {
    const past = { start: "2026-11-06", end: "2026-11-20", status: "finished" as const };
    replies["/api/threads"] = {
      as_of: "2026-11-25",
      cycles: [
        { key: "2026-11-20", start: "2026-11-20", end: "2026-12-04", status: "current" },
        { key: "2026-11-06", ...past },
      ],
    };
    replies["/api/threads/2026-11-06"] = {
      key: "2026-11-06",
      cycle: past,
      items: [],
      can_ask: true,
    };
    replies["/api/panel/transactions/2026-11-06"] = { ...transactions, ...past, rows: [] };
    const history = open("/t/2026-11-20?panel=transactions");
    await userEvent.click(await screen.findByRole("link", { name: "6 Nov – 19 Nov" }));
    // The threads lead to every cycle here, so nothing else has to.
    expect(screen.queryByRole("button", { name: /cycle/ })).toBeNull();
    expect(await screen.findByText("Nothing has been said about this cycle yet.")).toBeVisible();
    expect(history.location.href).toBe("/t/2026-11-06?panel=transactions");
    await userEvent.click(screen.getByRole("link", { name: /20 Nov – 3 Dec/ }));
    expect(await screen.findByText("Sample Cafe")).toBeVisible();
    expect(history.location.pathname).toBe("/t/2026-11-20");
  });

  it("marks the page that is open", async () => {
    open("/t/2026-11-20");
    const link = await screen.findByRole("link", { name: "Transactions" });
    expect(screen.getByRole("link", { name: "Overview" })).toHaveAttribute("aria-current", "page");
    expect(link).not.toHaveAttribute("aria-current");
    await userEvent.click(link);
    expect(await screen.findByRole("heading", { name: "Transactions" })).toBeVisible();
    expect(link).toHaveAttribute("aria-current", "page");
  });

  it("does not claim a budget can be set on Setup yet", async () => {
    replies["/api/threads/setup"] = { key: "setup", cycle: null, items: [], can_ask: true };
    open("/t/setup");
    expect(await screen.findByText("You can't set your budget here yet")).toBeVisible();
    expect(screen.queryByText("Safe to spend")).toBeNull();
  });

  it("opens the money, not Setup, when there is no budget", async () => {
    replies["/api/threads"] = { as_of: null, cycles: [] };
    replies["/api/threads/current"] = { key: "setup", cycle: null, items: [], can_ask: true };
    replies["/api/threads/setup"] = { key: "setup", cycle: null, items: [], can_ask: true };
    replies["/api/panel/overview/current"] = {
      ...dates,
      as_of: null,
      newest: null,
      through: null,
      previous: null,
      basis: "calendar",
      kind: "no_data",
    } satisfies NoDataOverview;
    const history = open("/");
    expect(await screen.findByText("No transactions yet")).toBeVisible();
    expect(history.location.href).toBe("/t/setup?panel=overview");
  });

  it("slides a linked chat item over the money on a phone", async () => {
    screenSize.wide = false;
    const history = open("/t/2026-11-20?item=ti_2");
    const chat = await screen.findByRole("dialog", { name: "Chat" });
    expect(await within(chat).findByText("$41.20 so far.")).toBeVisible();
    await userEvent.click(within(chat).getByRole("button", { name: "Close" }));
    expect(history.location.href).toBe("/t/2026-11-20");
  });

  it("shows the page first on a phone when a link names one, with the item a tap away", async () => {
    screenSize.wide = false;
    open("/t/2026-11-20?item=ti_2&panel=transactions");
    expect(await screen.findByText("Sample Cafe")).toBeVisible();
    expect(screen.queryByRole("dialog")).toBeNull();
    await userEvent.click(await screen.findByRole("button", { name: "Open the chat" }));
    const chat = await screen.findByRole("dialog", { name: "Chat" });
    const answer = await within(chat).findByText("$41.20 so far.");
    expect(answer.closest("li")).toHaveAttribute("aria-current", "true");
  });
});

describe("the side columns", () => {
  it("hide and come back, and stay as they were left", async () => {
    open("/t/2026-11-20");
    const threads = await screen.findByRole("navigation", { name: "Threads" });
    expect(await within(threads).findByRole("link", { name: /20 Nov – 3 Dec/ })).toHaveAttribute(
      "aria-current",
      "page",
    );
    await userEvent.click(screen.getByRole("button", { name: "Hide threads" }));
    // The same button brings it back, so it keeps the focus.
    expect(screen.getByRole("button", { name: "Show threads" })).toHaveFocus();
    await userEvent.click(screen.getByRole("button", { name: "Hide chat" }));
    expect(screen.getByRole("button", { name: "Show chat" })).toHaveFocus();
    await vi.waitFor(() => {
      expect(screen.queryByRole("navigation", { name: "Threads" })).toBeNull();
      expect(screen.queryByRole("complementary", { name: "Chat" })).toBeNull();
    });

    cleanup();
    open("/t/2026-11-20");
    expect(
      await screen.findByRole("heading", { name: "Left in your day-to-day budget" }),
    ).toBeVisible();
    expect(screen.queryByRole("navigation", { name: "Threads" })).toBeNull();
    expect(screen.queryByRole("complementary", { name: "Chat" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Show threads" }));
    expect(screen.getByRole("button", { name: "Hide threads" })).toHaveFocus();
    expect(await screen.findByRole("navigation", { name: "Threads" })).toBeVisible();
  });

  it("shows a hidden chat for a link to something in it", async () => {
    localStorage.setItem("budgie:chat", "closed");
    const history = open("/t/2026-11-20?item=ti_2&panel=transactions");
    expect(await screen.findByText("$41.20 so far.")).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: "Hide chat" }));
    await vi.waitFor(() => expect(screen.queryByText("$41.20 so far.")).toBeNull());
    expect(history.location.href).toBe("/t/2026-11-20?panel=transactions");
  });
});

describe("a failed refresh", () => {
  it("says when the list of cycles cannot load, and still shows the money", async () => {
    delete replies["/api/threads"];
    open("/t/2026-11-20");
    expect(await screen.findByText("Your cycles could not be loaded.")).toBeVisible();
    expect(
      await screen.findByRole("heading", { name: "Left in your day-to-day budget" }),
    ).toBeVisible();
  });

  it("keeps the chat and the dates on screen", async () => {
    open("/t/2026-11-20");
    expect(await screen.findByText("$41.20 so far.")).toBeVisible();
    delete replies["/api/threads/2026-11-20"];
    window.dispatchEvent(new Event("visibilitychange"));
    await vi.waitFor(() => expect(screen.queryByText(/^Opening/)).toBeNull());
    await new Promise((done) => setTimeout(done, 50));
    expect(screen.getByText("$41.20 so far.")).toBeVisible();
    expect(screen.getByText(/Until payday, Friday 4 December/)).toBeVisible();
  });
});

describe("the Overview", () => {
  const lineOf = (name: string) => screen.getByText(name).closest("li");

  it("shows every figure with its dates", async () => {
    open("/t/2026-11-20");
    expect((await screen.findAllByText("$212.40"))[0]).toBeVisible();
    expect(screen.getByRole("heading", { name: "Left in your day-to-day budget" })).toBeVisible();
    expect(screen.getByText(/As of 25 Nov 2026\. Newest transaction 24 Nov\./)).toBeVisible();
    // Days left count from today, not from the last day with data.
    expect(screen.getByText("Until payday, Friday 4 December. 6 days left.")).toBeVisible();
    expect(lineOf("Groceries")).toHaveTextContent("$60.50 over$310.50 of $250.00");
    expect(lineOf("Rent or mortgage")).toHaveTextContent("$780.00$0.00 of $780.00");
    expect(lineOf("Rent or mortgage")).toHaveTextContent("1 charge not seen");
    expect(screen.queryByText("Everything else")).toBeNull();
    expect(lineOf("Saved this cycle")).toHaveTextContent("$50.00Target $200.00");
    expect(screen.getByText("$150.00 to go")).toBeVisible();
    expect(screen.getByRole("progressbar", { name: "Savings this cycle" })).toHaveAttribute(
      "aria-valuenow",
      "25",
    );
  });

  it("shows how safe to spend is worked out", async () => {
    open("/t/2026-11-20");
    const how = await screen.findByRole("button", { name: "How this is worked out" });
    expect(screen.queryByText("Overspent last cycle")).toBeNull();
    await userEvent.click(how);
    expect(screen.getByText("Overspent last cycle").closest("div")).toHaveTextContent("−$15.00");
  });

  describe("the highlight", () => {
    const showWith = (more: Partial<BudgetOverview>) => {
      replies["/api/panel/overview/2026-11-20"] = { ...budget, cash: null, ...more };
      open("/t/2026-11-20");
    };
    const safe = budget.safe_to_spend;
    if (!safe) throw new Error("The sample has a figure");
    const figure = async (text: string) =>
      (await screen.findAllByText(text)).find((found) => found.hasAttribute("data-mood"));

    it("is absent on a good day", async () => {
      showWith({});
      expect(await figure("$212.40")).toHaveAttribute("data-mood", "fine");
      expect(screen.getByRole("heading", { name: "Safe to spend" })).toBeVisible();
      expect(screen.queryByText(/Running low/)).toBeNull();
    });

    it("is yellow when little is left, and says so in words", async () => {
      showWith({ safe_to_spend: { ...safe, remaining: 4000, spent: 48290 } });
      expect(await figure("$40.00")).toHaveAttribute("data-mood", "low");
      expect(screen.getByText("Running low, with 6 days still to go.")).toBeVisible();
    });

    it("is red below zero", async () => {
      showWith({ safe_to_spend: { ...safe, remaining: -6420, spent: 58710 } });
      expect(await figure("$64.20")).toHaveAttribute("data-mood", "over");
      expect(screen.getByRole("heading", { name: "Over what you can spend" })).toBeVisible();
      expect(screen.getByText(/Payday is Friday 4 December/)).toBeVisible();
    });
  });

  describe("the cash warning", () => {
    const cash = budget.cash;
    if (!cash) throw new Error("The sample has a projection");
    const cut = { slug: "groceries", speed: "now" as const, effective: "2026-11-26" };

    it("does not call the figure safe when the account may not cover it", async () => {
      open("/t/2026-11-20");
      expect(
        await screen.findByRole("heading", { name: "Left in your day-to-day budget" }),
      ).toBeVisible();
      expect(screen.getByText("It may not all be safe to spend.")).toBeVisible();
      await userEvent.click(screen.getByRole("button", { name: "How this is worked out" }));
      expect(screen.queryByText("Safe to spend")).toBeNull();
      expect(screen.getAllByText("Left in your day-to-day budget")).toHaveLength(2);
    });

    it("does not say the account falls short when it only dips under the buffer", async () => {
      open("/t/2026-11-20");
      expect(await screen.findByText("You may run low before payday")).toBeVisible();
      expect(
        screen.getByText(
          "After you spend the rest of your budget, your account would have $40.00 left just before Fri 4 Dec. That is $60.00 under your $100.00 minimum balance.",
        ),
      ).toBeVisible();
      expect(screen.queryByText(/less on/)).toBeNull();
    });

    it("says what to hold back, and what that leaves short", async () => {
      replies["/api/panel/overview/2026-11-20"] = {
        ...budget,
        cash: {
          ...cash,
          charges: 1000,
          balance: -10000,
          gap: 20000,
          cuts: [
            { ...cut, cents: 5000 },
            { ...cut, cents: 2210 },
            { slug: "rent_or_mortgage", speed: "next_bill", effective: "2026-12-01", cents: 1495 },
          ],
          uncovered: 11295,
        },
      } satisfies BudgetOverview;
      open("/t/2026-11-20");
      expect(await screen.findByText("You may run out of money before payday")).toBeVisible();
      expect(
        screen.getByText(
          /^After you pay your bills and spend the rest of your budget, your account would be \$100\.00 overdrawn/,
        ),
      ).toBeVisible();
      expect(
        screen.getByText(
          "To get closer, spend $72.10 less on Groceries, and stop the $14.95 Rent or mortgage payment due 1 Dec. You would still be $112.95 short.",
        ),
      ).toBeVisible();
    });
  });

  describe("how long the figure lasts", () => {
    const showWith = (more: Partial<BudgetOverview>) => {
      replies["/api/panel/overview/2026-11-20"] = { ...budget, ...more };
      open("/t/2026-11-20");
    };

    it("is this cycle when the budget is shorter than the pay", async () => {
      showWith({ next_payday: "2026-12-11" });
      expect(
        await screen.findByText(
          "Until this cycle ends on Thursday 3 December. Payday is Friday 11 December.",
        ),
      ).toBeVisible();
    });

    it("does not count down to a payday that has passed since the last data", async () => {
      showWith({ next_payday: "2026-11-26" });
      expect(await screen.findByText(/^Payday was due on Thursday 26 November\./)).toBeVisible();
      expect(screen.queryByText(/Until payday/)).toBeNull();
    });
  });

  it("leaves out bills it is too late to stop, and names cuts that wait for the next cycle", async () => {
    const cash = budget.cash;
    if (!cash) throw new Error("The sample has a projection");
    const cut = { slug: "groceries", speed: "now" as const, effective: "2026-11-26", cents: 3000 };
    replies["/api/panel/overview/2026-11-20"] = {
      ...budget,
      cash: {
        ...cash,
        gap: 9000,
        cuts: [
          cut,
          // Today is 27 November, two days after the last data.
          { slug: "rent_or_mortgage", speed: "next_bill", effective: "2026-11-26", cents: 1000 },
          { ...cut, effective: "2026-12-04", cents: 5000 },
        ],
        uncovered: 0,
      },
    } satisfies BudgetOverview;
    open("/t/2026-11-20");
    expect(
      await screen.findByText(
        "To get closer, spend $30.00 less on Groceries and $50.00 less on Groceries after 3 Dec. You would still be $10.00 short.",
      ),
    ).toBeVisible();
  });

  describe("the daily line", () => {
    const groceries = { slug: "groceries", name: "Groceries", group: "Food" };
    const chart = { name: /^Money for day-to-day spending: \$522\.90/ };

    it("runs from the money after bills to safe to spend", async () => {
      replies["/api/panel/transactions/2026-11-20"] = {
        ...transactions,
        rows: [{ ...cafe, category: "groceries", amount: -31050 }],
        categories: [groceries],
      };
      open("/t/2026-11-20");
      const found = await screen.findByRole("img", chart);
      expect(found).toHaveAccessibleName(/\$212\.40 at the end of 25 Nov/);
      // The data stops before today, so the end of the line is not called today.
      expect(within(found).getByText("Data to 25 Nov")).toBeInTheDocument();
    });

    it("stays hidden when the rows do not add up to safe to spend", async () => {
      open("/t/2026-11-20");
      expect(
        await screen.findByRole("heading", { name: "Left in your day-to-day budget" }),
      ).toBeVisible();
      await screen.findByRole("button", { name: "How this is worked out" });
      expect(screen.queryByRole("img", chart)).toBeNull();
    });
  });

  describe("a finished cycle", () => {
    const finished: BudgetOverview = {
      ...budget,
      start: "2026-11-06",
      end: "2026-11-20",
      status: "finished",
      through: "2026-11-19",
      previous: null,
      next: "2026-11-20",
      next_payday: null,
      safe_to_spend: null,
      cash: null,
    };

    it("shows how it ended, and nothing to spend", async () => {
      replies["/api/panel/overview/2026-11-20"] = finished;
      open("/t/2026-11-20");
      expect(await screen.findByText("Over your day-to-day budget")).toBeVisible();
      expect(screen.getByText("$60.50")).toHaveAttribute("data-mood", "fine");
      expect(screen.getByText("Finished cycle, 6 Nov – 19 Nov")).toBeVisible();
      expect(screen.queryByText("Safe to spend")).toBeNull();
    });

    it("gives no result when its first days are missing", async () => {
      replies["/api/panel/overview/2026-11-20"] = { ...finished, data_from: "2026-11-09" };
      open("/t/2026-11-20");
      expect(await screen.findByText("This cycle is incomplete")).toBeVisible();
      expect(screen.getByText(/Your history starts on 9 Nov/)).toBeVisible();
      expect(screen.queryByText(/your day-to-day budget/)).toBeNull();
    });

    it("gives no result when its last days are missing", async () => {
      replies["/api/panel/overview/2026-11-20"] = { ...finished, as_of: "2026-11-17" };
      open("/t/2026-11-20");
      expect(await screen.findByText("This cycle is incomplete")).toBeVisible();
      expect(screen.queryByText(/your day-to-day budget/)).toBeNull();
    });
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
    expect(screen.queryByText(/Until payday/)).toBeNull();
    expect(screen.queryByText("$0.00")).toBeNull();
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
    expect(screen.getByRole("button", { name: "Earlier cycle" })).toHaveAttribute(
      "aria-disabled",
      "true",
    );
    expect(screen.queryByText("Savings")).toBeNull();
  });

  it("keeps figures on screen when a refresh fails, and says so", async () => {
    open("/t/2026-11-20");
    expect(await screen.findByText(/Until payday, Friday 4 December/)).toBeVisible();
    delete replies["/api/panel/overview/2026-11-20"];
    window.dispatchEvent(new Event("visibilitychange"));
    expect(await screen.findByRole("alert")).toBeVisible();
    expect(screen.getByText(/Until payday, Friday 4 December/)).toBeVisible();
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

describe("asking a question", () => {
  const question = (id: string, text: string) => ({
    id,
    as_of: null,
    content: { kind: "question" as const, text },
  });
  const reply = (id: string, text: string, outcome: "answered" | "failed" | "withheld") => ({
    id,
    as_of: null,
    content: { kind: "answer" as const, text, outcome, steps: [] as Step[] },
  });
  const looked: Step = {
    tool: "get_spending",
    inputs: {},
    result: null,
    ended: "ok",
    words: "Your spending on Eating out, 20 – 25 November 2026: $84.73",
  };
  const done = (text: string, steps: Step[] = [looked]): StreamEvent => ({
    type: "done",
    id: "ti_9",
    text,
    outcome: "answered",
    steps,
    specialists: [],
  });
  const box = () => screen.findByRole("textbox", { name: "Ask about your money" });
  const saved = (...items: ThreadView["items"]) => {
    replies["/api/threads/2026-11-20"] = { ...thread, items };
  };

  it("streams the answer, then shows how it was worked out", async () => {
    open("/t/2026-11-20");
    await userEvent.type(await box(), "What about eating out?{Enter}");
    expect(await screen.findByText("What about eating out?")).toBeVisible();
    expect(await box()).toHaveValue("");
    expect(sent).toEqual([
      {
        method: "POST",
        path: "/api/threads/2026-11-20/messages",
        body: { text: "What about eating out?" },
      },
    ]);
    incoming.send({ type: "status", text: "Adding up your spending" });
    expect(await screen.findByText("Adding up your spending")).toHaveRole("status");
    // One question at a time, and the next one can be typed meanwhile.
    await userEvent.type(await box(), "And groceries?{Enter}");
    expect(sent).toHaveLength(1);
    expect(screen.getByRole("button", { name: "Send" })).toHaveAttribute("data-disabled");
    incoming.send({ type: "token", text: "You spent ", attempt: 1 });
    incoming.send({ type: "token", text: "**$84.73** ", attempt: 1 });
    expect(await screen.findByText("$84.73")).toBeVisible();
    const whole = reply("ti_9", "You spent **$84.73**.", "answered");
    whole.content.steps = [looked];
    saved(...thread.items, question("ti_8", "What about eating out?"), whole);
    incoming.send(done("You spent **$84.73**."));
    incoming.end();
    await userEvent.click(await screen.findByRole("button", { name: "How I worked this out" }));
    expect(screen.getByText(looked.words)).toBeVisible();
    expect(screen.getAllByText("What about eating out?")).toHaveLength(1);
    expect(await box()).toHaveValue("And groceries?");
    expect(screen.getByText("The answer is ready.")).toHaveRole("status");
  });

  it("shows each question once when the next is asked before the thread has reloaded", async () => {
    open("/t/2026-11-20");
    await userEvent.type(await box(), "And now?{Enter}");
    delete replies["/api/threads/2026-11-20"];
    incoming.send(done("First."));
    incoming.end();
    expect(await screen.findByText("First.")).toBeVisible();
    incoming = stream();
    await userEvent.type(await box(), "And then?{Enter}");
    incoming.send({ ...done("Second."), id: "ti_11" } as StreamEvent);
    incoming.end();
    expect(await screen.findByText("Second.")).toBeVisible();
    saved(
      ...thread.items,
      question("ti_8", "And now?"),
      reply("ti_9", "First.", "answered"),
      question("ti_10", "And then?"),
      reply("ti_11", "Second, reloaded.", "answered"),
    );
    // Coming back to the page loads the thread again.
    window.dispatchEvent(new Event("visibilitychange"));
    expect(await screen.findByText("Second, reloaded.")).toBeVisible();
    expect(screen.getAllByText("And now?")).toHaveLength(1);
    expect(screen.getAllByText("And then?")).toHaveLength(1);
  });

  it("replaces the first try with the second", async () => {
    open("/t/2026-11-20");
    await userEvent.type(await box(), "And now?{Enter}");
    incoming.send({ type: "token", text: "First try ", attempt: 1 });
    expect(await screen.findByText("First try")).toBeVisible();
    incoming.send({ type: "token", text: "", attempt: 2 });
    incoming.send({ type: "status", text: "Checking the figures again" });
    await vi.waitFor(() => expect(screen.queryByText("First try")).toBeNull());
    incoming.send({ type: "token", text: "Second try ", attempt: 2 });
    expect(await screen.findByText("Second try")).toBeVisible();
  });

  it("refetches the money once the answer is saved", async () => {
    open("/t/2026-11-20");
    await userEvent.type(await box(), "And now?{Enter}");
    replies["/api/panel/overview/2026-11-20"] = {
      ...budget,
      safe_to_spend: { ...budget.safe_to_spend, remaining: 11111 },
    };
    incoming.send(done("Done."));
    incoming.end();
    expect(await screen.findAllByText("$111.11")).not.toHaveLength(0);
  });

  it.each([
    ["the connection breaks", () => incoming.cut(), /connection was lost/],
    ["the stream just stops", () => incoming.end(), /connection was lost/],
    [
      "the server says so",
      () =>
        incoming.send({ type: "error", message: "Something went wrong. Your question is saved." }),
      /Something went wrong/,
    ],
  ])("keeps the question when %s, and tries it again", async (_, fail, message) => {
    open("/t/2026-11-20");
    await userEvent.type(await box(), "And now?{Enter}");
    incoming.send({ type: "token", text: "Part of ", attempt: 1 });
    expect(await screen.findByText("Part of")).toBeVisible();
    saved(...thread.items, question("ti_8", "And now?"));
    fail();
    expect(await screen.findByRole("alert")).toHaveTextContent(message);
    expect(screen.queryByText("Part of")).toBeNull();
    expect(screen.getAllByText("And now?")).toHaveLength(1);
    incoming = stream();
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(sent.at(-1)?.body).toEqual({ text: null });
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
    saved(...thread.items, question("ti_8", "And now?"), reply("ti_9", "Yes.", "answered"));
    incoming.send(done("Yes."));
    incoming.end();
    expect(await screen.findByText("Yes.")).toBeVisible();
    expect(screen.getAllByText("And now?")).toHaveLength(1);
  });

  it("puts a refused question back in the box", async () => {
    refusal = {
      status: 409,
      detail: "Still working on your last question. Try again in a moment.",
    };
    open("/t/2026-11-20");
    await userEvent.type(await box(), "And now?{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent("Still working on your last");
    expect(await box()).toHaveValue("And now?");
  });

  it("offers a failed answer again, and drops it once it is answered", async () => {
    const failed = reply("ti_8", "I could not finish an answer.", "failed");
    saved(question("ti_7", "And now?"), failed);
    open("/t/2026-11-20");
    expect(await screen.findByText("I could not finish an answer.")).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    await vi.waitFor(() => expect(screen.queryByText("I could not finish an answer.")).toBeNull());
    saved(question("ti_7", "And now?"), failed, reply("ti_9", "Yes.", "answered"));
    incoming.send(done("Yes."));
    incoming.end();
    expect(await screen.findByText("Yes.")).toBeVisible();
    expect(screen.queryByText("I could not finish an answer.")).toBeNull();
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  });

  it("opens what was looked up when there is no answer to show", async () => {
    const withheld = reply("ti_8", "I could not confirm the figures.", "withheld");
    withheld.content.steps = [looked];
    saved(question("ti_7", "And now?"), withheld);
    open("/t/2026-11-20");
    expect(await screen.findByText(looked.words)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  });

  it("says what an answer could not check without being opened", async () => {
    const partial = reply("ti_8", "You spent $84.73.", "answered");
    const missed = { ...looked, inputs: { category: "Pets" }, ended: "failed" as const };
    const later = { ...looked, inputs: { category: "Groceries" } };
    partial.content.steps = [
      { ...missed, words: "Could not check your spending for Pets." },
      { ...later, ended: "failed", words: "Could not check your spending for Groceries." },
      later,
    ];
    saved(question("ti_7", "And now?"), partial);
    open("/t/2026-11-20");
    expect(await screen.findByText("Could not check your spending for Pets.")).toBeVisible();
    // The same lookup worked the second time.
    expect(screen.queryByText("Could not check your spending for Groceries.")).toBeNull();
    expect(screen.queryByText(looked.words)).toBeNull();
  });

  it("links only inside the app, and loads no pictures", async () => {
    const text =
      "Go to [Setup](/t/setup). [Click me](https://example.com/?q=1) ![x](https://example.com/x.png)";
    saved(question("ti_7", "And now?"), reply("ti_8", text, "answered"));
    replies["/api/threads/setup"] = { key: "setup", cycle: null, items: [], can_ask: true };
    const history = open("/t/2026-11-20");
    const said = (await screen.findByText(/Click me/)).closest("li") as HTMLElement;
    expect(within(said).getAllByRole("link")).toHaveLength(1);
    expect(within(said).queryByRole("img")).toBeNull();
    await userEvent.click(within(said).getByRole("link", { name: "Setup" }));
    expect(history.location.pathname).toBe("/t/setup");
  });

  it("offers examples in an empty chat", async () => {
    saved();
    open("/t/2026-11-20");
    await userEvent.click(
      await screen.findByRole("button", { name: "How much is safe to spend?" }),
    );
    expect(sent.at(-1)?.body).toEqual({ text: "How much is safe to spend?" });
  });

  it("can be opened on a phone before anything was said, and closing it loses nothing", async () => {
    screenSize.wide = false;
    saved();
    open("/t/2026-11-20");
    await userEvent.click(await screen.findByRole("button", { name: "Open the chat" }));
    await userEvent.type(await box(), "And now?{Enter}");
    await userEvent.type(await box(), "Half");
    await userEvent.click(screen.getByRole("button", { name: "Close" }));
    await vi.waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    incoming.send({ type: "token", text: "Still here ", attempt: 1 });
    await userEvent.click(screen.getByRole("button", { name: "Open the chat" }));
    expect(await screen.findByText("Still here")).toBeVisible();
    expect(await box()).toHaveValue("Half");
  });

  it("says why there is no box without a key", async () => {
    replies["/api/threads/2026-11-20"] = { ...thread, can_ask: false, items: [] };
    open("/t/2026-11-20");
    expect(await screen.findByText(/add an Anthropic key to .env/)).toBeVisible();
    expect(screen.queryByRole("textbox")).toBeNull();
    expect(screen.queryByRole("button", { name: "How much is safe to spend?" })).toBeNull();
  });

  it("points a finished cycle's chat at the current one", async () => {
    replies["/api/threads/2026-11-06"] = {
      key: "2026-11-06",
      cycle: { start: "2026-11-06", end: "2026-11-20", status: "finished" },
      items: [],
      can_ask: true,
    };
    replies["/api/panel/overview/2026-11-06"] = budget;
    const history = open("/t/2026-11-06");
    await userEvent.click(await screen.findByRole("link", { name: "Go to the current one" }));
    await vi.waitFor(() => expect(history.location.pathname).toBe("/t/2026-11-20"));
  });
});
