import { useId } from "react";
import type { BudgetOverview } from "@/api/client";
import { addDays, daysBetween, money, shortDate, weekdayDate } from "@/lib/format";
import type { DailyLine } from "@/lib/spending";
import { cn } from "@/lib/utils";

/** The money for day-to-day spending, falling as it is spent, with the days to payday ahead. */
export function Chart({ data, line }: { data: BudgetOverview; line: DailyLine }) {
  const id = useId();
  const total = daysBetween(data.start, data.end).length;
  const { pool, days } = line;
  const last = days.at(-1);
  const top = Math.max(0, pool, ...days.map((d) => d.left));
  const bottom = Math.min(0, pool, ...days.map((d) => d.left));
  if (!last || top === bottom) return null;

  // Both axes run from 0 to 100, and the drawing is stretched to its box.
  const x = (day: number) => (day / total) * 100;
  const y = (cents: number) => ((top - cents) / (top - bottom)) * 100;
  const zero = y(0);
  const now = x(days.length);
  const path =
    `M0 ${y(pool)}` + days.map((d, i) => `H${x(i + 0.5)}V${y(d.left)}`).join("") + `H${now}`;
  const area = `${path}V${zero}H0Z`;
  const over = last.left < 0;

  const upToDate = data.through === data.today;
  const most = days.reduce((a, b) => (b.spent > a.spent ? b : a));
  const drop = x(days.indexOf(most) + 0.5);
  const under = y(most.left);
  // Only a drop with clear space beside it gets a label.
  const labelled = !over && most.spent > (top - bottom) * 0.12 && under < 72 && drop > 26;

  return (
    <figure className="max-w-4xl text-[0.8125rem] font-medium">
      <div
        role="img"
        aria-label={
          `Money for day-to-day spending: ${money(pool)} after savings and bills, ` +
          `${money(last.left)} at the end of ${shortDate(last.date)}. ` +
          (most.spent > 0
            ? `The most spent in a day was ${money(most.spent)}, on ${shortDate(most.date)}.`
            : "Nothing spent yet.")
        }
      >
        <div className="flex flex-wrap justify-between gap-x-4">
          <span>{money(pool)} after savings and bills</span>
          {/* A weekly budget can end between two paydays. */}
          <span>
            {data.next_payday === data.end
              ? `Payday ${weekdayDate(data.end)}`
              : `Cycle ends ${weekdayDate(addDays(data.end, -1))}`}
          </span>
        </div>
        <div className="relative mt-2 h-36 @xl:h-44">
          <div
            className="ahead absolute top-0 right-0"
            style={{ left: `${now}%`, height: `${zero}%` }}
          />
          <svg
            viewBox="0 0 100 100"
            preserveAspectRatio="none"
            className="absolute inset-0 size-full overflow-visible"
          >
            <clipPath id={`${id}above`}>
              <rect x="0" y="0" width="100" height={zero} />
            </clipPath>
            <clipPath id={`${id}below`}>
              <rect x="0" y={zero} width="100" height={100 - zero} />
            </clipPath>
            <path d={area} clipPath={`url(#${id}above)`} className="fill-trend/20" />
            <path d={area} clipPath={`url(#${id}below)`} className="fill-over/30" />
            <path
              d={`M0 ${zero}H100`}
              vectorEffect="non-scaling-stroke"
              strokeWidth="1.5"
              className="stroke-edge"
            />
            <path
              d={path}
              fill="none"
              vectorEffect="non-scaling-stroke"
              strokeWidth="3.5"
              className="stroke-trend"
            />
          </svg>
          <div className="absolute top-0 right-0 w-0.5 bg-ink" style={{ height: `${zero}%` }} />
          <div
            className={cn(
              "absolute size-3 -translate-1/2 outline-[2.5px] outline-page",
              over ? "bg-over" : "bg-trend",
            )}
            style={{ left: `${now}%`, top: `${y(last.left)}%` }}
          />
          {labelled && (
            <span
              className="absolute hidden -translate-x-full pt-1.5 pr-2.5 whitespace-nowrap @xl:block"
              style={{ left: `${drop}%`, top: `${under}%` }}
            >
              {shortDate(most.date)}, {money(most.spent)} spent
            </span>
          )}
        </div>
        <div className="relative mt-2 h-5">
          {now > 22 && <span className="absolute left-0 text-soft">{shortDate(data.start)}</span>}
          <span
            className="absolute whitespace-nowrap"
            style={
              now > 88
                ? { right: `${100 - now}%` }
                : now < 10
                  ? { left: 0 }
                  : { left: `${now}%`, translate: "-50%" }
            }
          >
            {upToDate ? "Today" : `Data to ${shortDate(last.date)}`}
          </span>
        </div>
      </div>
    </figure>
  );
}
