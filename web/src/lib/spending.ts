import type { BudgetOverview, Transactions } from "@/api/client";
import { addDays, daysBetween } from "./format";

/** Safe to spend is running low once it is under this share of an even pace. */
const LOW_SHARE = 0.5;

export type Mood = "fine" | "low" | "over";

/** Days still to come in the cycle, not counting today. */
export function daysLeft({ end, today }: { end: string; today: string }): number {
  return daysBetween(addDays(today, 1), end).length;
}

/**
 * Whether the figure needs attention (decision 165). An even pace is what would be left if the
 * day-to-day money were spent in equal parts, one for each day of the cycle.
 */
export function mood(data: BudgetOverview): Mood {
  const safe = data.safe_to_spend;
  if (!safe) return "fine";
  if (safe.remaining < 0) return "over";
  if (safe.remaining === 0 || (data.cash?.gap ?? 0) > 0) return "low";
  return paceIsLow(data) ? "low" : "fine";
}

/** Whether the budget has money left that the account may not have, once bills and savings go out. */
export function outrunsAccount(data: BudgetOverview): boolean {
  return (data.safe_to_spend?.remaining ?? 0) > 0 && (data.cash?.gap ?? 0) > 0;
}

export function paceIsLow(data: BudgetOverview): boolean {
  const safe = data.safe_to_spend;
  if (!safe) return false;
  const even =
    ((safe.remaining + safe.spent) * daysLeft(data)) / daysBetween(data.start, data.end).length;
  return safe.remaining < even * LOW_SHARE;
}

export interface Day {
  date: string;
  /** Day-to-day spending that day, less refunds. */
  spent: number;
  /** What was left at the end of it. */
  left: number;
}

export interface DailyLine {
  /** The money for day-to-day spending before any of it was spent. */
  pool: number;
  days: Day[];
}

/**
 * What was left after each day, up to the last day with data. It counts the rows the way the
 * server does, and returns null unless it ends on the server's own figure.
 */
export function dailyLine(data: BudgetOverview, rows: Transactions): DailyLine | null {
  const safe = data.safe_to_spend;
  if (!safe || !data.through) return null;
  if (rows.start !== data.start || rows.through !== data.through) return null;
  const names = new Map(rows.categories.map((c) => [c.slug, c.name]));
  const flexible = new Set(
    data.lines.filter((l) => l.kind === "flexible").flatMap((l) => l.categories),
  );
  const spent = new Map<string, number>();
  for (const row of rows.rows) {
    // Money out that is not sorted yet still counts. Money in does not until it is.
    const slug = row.category ?? (row.amount < 0 ? "uncategorised" : "");
    if (flexible.has(names.get(slug) ?? "")) {
      spent.set(row.date, (spent.get(row.date) ?? 0) - row.amount);
    }
  }
  const pool = safe.remaining + safe.spent;
  let left = pool;
  const days = daysBetween(data.start, addDays(data.through, 1)).map((date) => {
    const cents = spent.get(date) ?? 0;
    left -= cents;
    return { date, spent: cents, left };
  });
  return left === safe.remaining ? { pool, days } : null;
}

/** How far a finished cycle's day-to-day spending ended under its budget, or over if negative. */
export function dayToDayResult(lines: BudgetOverview["lines"]): number | null {
  const flexible = lines.filter((line) => line.kind === "flexible");
  if (flexible.length === 0) return null;
  let sum = 0;
  for (const { difference } of flexible) {
    if (difference === null) return null;
    sum += difference;
  }
  return sum;
}
