import { describe, expect, it } from "vitest";
import type { BudgetOverview, TransactionRow, Transactions } from "@/api/client";
import { dailyLine, dayToDayResult, daysLeft, mood } from "./spending";

const dates = {
  start: "2026-11-20",
  end: "2026-12-04",
  status: "current" as const,
  today: "2026-11-25",
  as_of: "2026-11-25",
  newest: "2026-11-25",
  through: "2026-11-25",
  previous: null,
  next: null,
  basis: null,
  data_from: null,
  gaps: [],
};
const line = {
  slug: "groceries",
  name: "Groceries",
  categories: ["Groceries", "Uncategorised"],
  kind: "flexible" as const,
  since: "2026-11-20",
  budget: 25000,
  actual: 0,
  difference: 25000,
  missing: 0,
  changed: 0,
  extra: 0,
  gaps: [],
};

/** A cycle with `pool` cents for day-to-day spending, of which `spent` has gone. */
function cycle(pool: number, spent: number, more: Partial<BudgetOverview> = {}): BudgetOverview {
  return {
    ...dates,
    kind: "budget",
    lines: [
      line,
      { ...line, slug: "rent", name: "Rent", categories: ["Rent"], kind: "fixed", budget: 1 },
    ],
    income: pool,
    saved: 0,
    target: 0,
    next_payday: "2026-12-04",
    safe_to_spend: {
      remaining: pool - spent,
      available: pool,
      carry: 0,
      target: 0,
      fixed: 0,
      reserve: 0,
      spent,
      extra_pay: 0,
    },
    cash: null,
    withheld: [],
    ...more,
  };
}

const row = (date: string, amount: number, category: string | null): TransactionRow => ({
  id: 1,
  date,
  name: "Sample Shop",
  memo: null,
  location: null,
  amount,
  category,
  merchant_id: null,
  single: false,
});

const list = (...rows: TransactionRow[]): Transactions => ({
  ...dates,
  rows,
  review: [],
  categories: [
    { slug: "groceries", name: "Groceries", group: "Food" },
    { slug: "rent", name: "Rent", group: "Housing" },
    { slug: "uncategorised", name: "Uncategorised", group: "Other" },
  ],
});

describe("the daily line", () => {
  it("falls with day-to-day spending only, and rises with a refund", () => {
    const rows = list(
      row("2026-11-25", 1000, "groceries"),
      row("2026-11-22", -6000, "groceries"),
      row("2026-11-21", -78000, "rent"),
    );
    const found = dailyLine(cycle(60000, 5000), rows);
    expect(found?.pool).toBe(60000);
    expect(found?.days.map((d) => d.left)).toEqual([60000, 60000, 54000, 54000, 54000, 55000]);
  });

  it("counts unsorted money out, and not unsorted money in", () => {
    const rows = list(row("2026-11-21", -700, null), row("2026-11-21", 900, null));
    expect(dailyLine(cycle(60000, 700), rows)?.days.at(-1)?.left).toBe(59300);
  });

  it("can end below zero", () => {
    const rows = list(row("2026-11-21", -70000, "groceries"));
    expect(dailyLine(cycle(60000, 70000), rows)?.days.at(-1)?.left).toBe(-10000);
  });

  it("is left out when it does not end on safe to spend, or covers other dates", () => {
    const rows = list(row("2026-11-21", -700, "groceries"));
    expect(dailyLine(cycle(60000, 701), rows)).toBeNull();
    expect(dailyLine(cycle(60000, 700), { ...rows, through: "2026-11-24" })).toBeNull();
    expect(dailyLine(cycle(60000, 700, { safe_to_spend: null }), rows)).toBeNull();
  });
});

describe("when the figure needs attention", () => {
  it("counts the days after today", () => {
    expect(daysLeft(dates)).toBe(8);
    expect(daysLeft({ ...dates, today: "2026-12-03" })).toBe(0);
  });

  it("is low under half of an even pace", () => {
    // $605.70 for 14 days with 8 to go: an even pace leaves $346.11, and half of it is $173.06.
    expect(mood(cycle(60570, 60570 - 42633))).toBe("fine");
    expect(mood(cycle(60570, 60570 - 17306))).toBe("fine");
    expect(mood(cycle(60570, 60570 - 17305))).toBe("low");
  });

  it("is not low just because little is left on the last day", () => {
    expect(mood(cycle(60570, 60470, { today: "2026-12-03" }))).toBe("fine");
    expect(mood(cycle(60570, 60570, { today: "2026-12-03" }))).toBe("low");
  });

  it("is low when the account falls short, and over below zero", () => {
    const cash = {
      closing: 0,
      charges: 0,
      saving: 0,
      flexible: 0,
      balance: 9999,
      buffer: 10000,
      gap: 1,
      cuts: [],
      uncovered: 1,
    };
    expect(mood(cycle(60570, 0, { cash }))).toBe("low");
    expect(mood(cycle(60570, 60571, { cash }))).toBe("over");
  });
});

describe("a finished cycle's result", () => {
  it("adds up the day-to-day lines alone", () => {
    const lines = [
      { ...line, difference: 5000 },
      { ...line, difference: -7000 },
      { ...line, kind: "fixed" as const, difference: 99 },
    ];
    expect(dayToDayResult(lines)).toBe(-2000);
  });
  it("is unknown when a line's budget is", () => {
    expect(dayToDayResult([{ ...line, budget: null, difference: null }])).toBeNull();
    expect(dayToDayResult([])).toBeNull();
  });
});
