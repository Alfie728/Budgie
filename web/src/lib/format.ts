const dollars = new Intl.NumberFormat("en-AU", { style: "currency", currency: "AUD" });

/** Whole cents as dollars, with a true minus sign: -1234 is −$12.34. */
export function money(cents: number): string {
  return dollars.format(cents / 100).replace("-", "−");
}

/** A calendar date with no time zone. `new Date("2026-11-20")` would be UTC. */
function local(day: string): Date {
  const [year = 0, month = 1, date = 1] = day.split("-").map(Number);
  return new Date(year, month - 1, date);
}

const short = new Intl.DateTimeFormat("en-AU", { day: "numeric", month: "short" });
const full = new Intl.DateTimeFormat("en-AU", { day: "numeric", month: "short", year: "numeric" });
const weekday = new Intl.DateTimeFormat("en-AU", {
  weekday: "long",
  day: "numeric",
  month: "short",
});

const payday = new Intl.DateTimeFormat("en-AU", {
  weekday: "short",
  day: "numeric",
  month: "short",
});
const spoken = new Intl.DateTimeFormat("en-AU", { weekday: "long", day: "numeric", month: "long" });

export const shortDate = (day: string) => short.format(local(day));
export const fullDate = (day: string) => full.format(local(day));
export const longDay = (day: string) => weekday.format(local(day));
/** Fri 4 Dec */
export const weekdayDate = (day: string) => payday.format(local(day)).replace(",", "");
/** Friday 4 December */
export const spokenDate = (day: string) => spoken.format(local(day)).replace(",", "");

/** A few names or phrases as one list: a, b and c. */
export const listed = (parts: string[]) =>
  new Intl.ListFormat("en-AU", { type: "conjunction" }).format(parts);

export const count = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

function iso(day: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${day.getFullYear()}-${pad(day.getMonth() + 1)}-${pad(day.getDate())}`;
}

export function addDays(day: string, days: number): string {
  const date = local(day);
  date.setDate(date.getDate() + days);
  return iso(date);
}

/** Every day from `start` up to, but not including, `end`. */
export function daysBetween(start: string, end: string): string[] {
  const days: string[] = [];
  for (let day = start; day < end; day = addDays(day, 1)) days.push(day);
  return days;
}

/** A period's dates as a person says them. The API's `end` is the day after the last. */
export function period(start: string, end: string, withYear = false): string {
  const last = addDays(end, -1);
  if (start === last) return withYear ? fullDate(start) : shortDate(start);
  return `${shortDate(start)} – ${withYear ? fullDate(last) : shortDate(last)}`;
}
