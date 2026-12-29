import { useQuery } from "@tanstack/react-query";
import type { BudgetOverview, Overview as Data, SpendingOverview } from "@/api/client";
import { overviewQuery } from "@/api/queries";
import { fullDate, money, shortDate } from "@/lib/format";
import { cn } from "@/lib/utils";
import { DayStrip } from "./day-strip";
import { Failed, Loading, Notice } from "./notice";
import { gapText, PeriodHeader } from "./period-header";

export function Overview({ cycle, onStep }: { cycle: string; onStep: (cycle: string) => void }) {
  const { data, error, refetch, isPlaceholderData } = useQuery(overviewQuery(cycle));
  if (error) return <Failed error={error} retry={() => void refetch()} />;
  if (!data) return <Loading label="Loading your overview" />;
  return (
    <div className={cn("space-y-5 transition-opacity", isPlaceholderData && "opacity-50")}>
      <PeriodHeader data={data} label={label(data)} onStep={onStep} />
      {data.gaps.length > 0 && (
        <Notice tone="warn" title="Some transactions are missing">
          Budgie has no rows {gapText(data.gaps)}, so these totals may be too low. Import an export
          that covers those dates to fill them in.
        </Notice>
      )}
      {data.kind === "budget" && <Budget data={data} />}
      {data.kind === "spending" && <Spending data={data} />}
      {data.kind === "no_data" && (
        <Notice title={data.as_of ? "No data for these dates yet" : "No transactions yet"}>
          {data.as_of
            ? `Budgie last got your data on ${fullDate(data.as_of)}, before this cycle started. Add a newer export to see it.`
            : "Import a NetBank export with `make import` and your spending appears here."}
        </Notice>
      )}
    </div>
  );
}

function label(data: Data): string {
  if (data.kind === "spending" && data.budget_exists) return "Before your first budget";
  if (data.kind === "spending") return "No budget yet";
  return data.status === "current" ? "This cycle" : "Finished cycle";
}

const WITHHELD = {
  gap: "Rows are missing, so Budgie can't say what is left.",
  payday:
    "Budgie can't tell when your next pay arrives, so it can't say what has to last until then.",
  closing_balance:
    "The last day's rows don't settle on one closing balance, so the cash check before payday is hidden.",
};

function Budget({ data }: { data: BudgetOverview }) {
  const { safe_to_spend: safe, cash } = data;
  const stopped = data.through && data.as_of && data.status === "finished" && data.as_of < data.end;
  return (
    <>
      {safe && <SafeToSpend data={data} safe={safe} />}
      {data.withheld.length > 0 && (
        <Notice title={safe ? "Cash check hidden" : "Safe to spend is hidden"}>
          {data.withheld.map((reason) => (
            <p key={reason}>{WITHHELD[reason]}</p>
          ))}
        </Notice>
      )}
      {cash && cash.gap > 0 && (
        <Notice tone="warn" title="You may run low before payday">
          Your account is heading for {money(cash.balance)}
          {data.next_payday && ` just before ${shortDate(data.next_payday)}`}. That is{" "}
          {money(cash.gap)} under the {money(cash.buffer)} you like to keep.
        </Notice>
      )}
      {stopped && data.as_of && (
        <Notice title="This cycle is incomplete">
          Budgie last got your data on {fullDate(data.as_of)}, before the cycle ended.
        </Notice>
      )}
      <Savings saved={data.saved} target={data.target} />
      <BudgetTable lines={data.lines} />
    </>
  );
}

function SafeToSpend({
  data,
  safe,
}: {
  data: BudgetOverview;
  safe: NonNullable<BudgetOverview["safe_to_spend"]>;
}) {
  const short = safe.remaining < 0;
  const terms: [string, number][] = [
    ["Pay for this cycle", safe.available],
    [safe.carry < 0 ? "Overspent last cycle" : "Left from last cycle", safe.carry],
    ["Savings target", -safe.target],
    ["Fixed bills", -safe.fixed],
    ["Set aside for later bills", -safe.reserve],
    ["Flexible spending so far", -safe.spent],
  ];
  return (
    <section className="rounded-2xl bg-face p-5">
      <h3 className="font-medium">{short ? "Over what you can spend" : "Safe to spend"}</h3>
      <p className="mt-1 text-5xl leading-none font-bold tracking-tight">
        {money(Math.abs(safe.remaining))}
      </p>
      {data.next_payday && (
        <p className="mt-2 text-sm">
          {short ? "Payday is " : "Until payday on "}
          {shortDate(data.next_payday)}
        </p>
      )}
      <div className="mt-5">
        <DayStrip
          start={data.start}
          end={data.end}
          through={data.through ?? data.start}
          today={data.today}
        />
      </div>
      <details className="mt-4 text-sm">
        <summary className="w-fit cursor-pointer font-medium underline underline-offset-2">
          How this is worked out
        </summary>
        <dl className="mt-3 space-y-1">
          {terms
            .filter(([, cents], index) => cents !== 0 || index === 0)
            .map(([name, cents]) => (
              <div key={name} className="flex justify-between gap-4">
                <dt>{name}</dt>
                <dd>{money(cents)}</dd>
              </div>
            ))}
          <div className="flex justify-between gap-4 border-t border-ink pt-1 font-semibold">
            <dt>Safe to spend</dt>
            <dd>{money(safe.remaining)}</dd>
          </div>
        </dl>
        {safe.extra_pay > 0 && (
          <p className="mt-3">
            {money(safe.extra_pay)} of extra pay arrived too. It is left out until you decide what
            it is for.
          </p>
        )}
      </details>
    </section>
  );
}

function Savings({ saved, target }: { saved: number; target: number }) {
  const share = target > 0 ? Math.min(100, Math.max(0, (saved / target) * 100)) : 0;
  return (
    <section>
      <div className="flex items-baseline justify-between gap-3">
        <h3 className="font-semibold">Savings</h3>
        <p className="text-sm">
          {target > 0 ? `${money(saved)} of ${money(target)}` : `${money(saved)}, no target set`}
        </p>
      </div>
      {target > 0 && (
        <div
          role="progressbar"
          aria-label="Savings this cycle"
          aria-valuenow={Math.round(share)}
          aria-valuemin={0}
          aria-valuemax={100}
          className="mt-2 h-2 overflow-hidden rounded-full bg-line"
        >
          <div className="h-full bg-wing" style={{ width: `${share}%` }} />
        </div>
      )}
      <p className="mt-1.5 text-sm text-soft">
        {saved >= target && target > 0
          ? "You reached your target."
          : saved < 0
            ? "More came out of savings than went in."
            : target > 0 && `${money(target - saved)} to go.`}
      </p>
    </section>
  );
}

const KINDS = [
  { kind: "flexible", name: "Day to day" },
  { kind: "fixed", name: "Fixed bills" },
  { kind: "reserve", name: "Set aside for bigger bills" },
] as const;

type Line = BudgetOverview["lines"][number];

function notes(line: Line): string[] {
  const found: string[] = [];
  const count = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;
  if (line.kind === "reserve") found.push(`Since ${shortDate(line.since)}`);
  if (line.missing) found.push(count(line.missing, "charge not seen", "charges not seen"));
  if (line.changed) found.push(count(line.changed, "price changed", "prices changed"));
  if (line.extra) found.push(count(line.extra, "unexpected charge", "unexpected charges"));
  if (line.budget === null) found.push("Budget unknown after the line was split");
  return found;
}

function BudgetTable({ lines }: { lines: BudgetOverview["lines"] }) {
  // The catch-all line only matters once something lands on it.
  const shown = lines.filter((l) => l.slug !== "other" || l.actual !== 0 || l.budget !== 0);
  return (
    <table className="w-full text-sm">
      <caption className="sr-only">Your budget, line by line</caption>
      <thead>
        <tr className="text-right text-xs text-soft [&>th]:pb-1 [&>th]:font-medium">
          <th scope="col" className="text-left">
            Line
          </th>
          <th scope="col">Budget</th>
          <th scope="col">Actual</th>
          <th scope="col">Difference</th>
        </tr>
      </thead>
      {KINDS.map(({ kind, name }) => {
        const rows = shown.filter((line) => line.kind === kind);
        if (rows.length === 0) return null;
        return (
          <tbody key={kind}>
            <tr>
              <th scope="colgroup" colSpan={4} className="pt-3 pb-1 text-left font-semibold">
                {name}
              </th>
            </tr>
            {rows.map((line) => (
              <tr key={line.slug} className="border-t border-line text-right align-top">
                <th scope="row" className="py-2 pr-2 text-left font-normal">
                  {line.name}
                  {notes(line).map((note) => (
                    <span key={note} className="block text-xs text-soft">
                      {note}
                    </span>
                  ))}
                </th>
                <td className="py-2 pl-2">{line.budget === null ? "–" : money(line.budget)}</td>
                <td className="py-2 pl-2">{money(line.actual)}</td>
                <td
                  className={cn(
                    "py-2 pl-2 font-medium",
                    line.difference !== null && line.difference < 0 && "text-over",
                  )}
                >
                  {line.difference === null ? "–" : money(line.difference)}
                  {line.difference !== null && line.difference < 0 && (
                    <span className="block text-xs font-normal">over</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        );
      })}
    </table>
  );
}

function Spending({ data }: { data: SpendingOverview }) {
  const most = Math.max(1, ...data.lines.map((line) => line.spent));
  return (
    <>
      {data.basis === "calendar" && (
        <Notice title="These are calendar months">
          Budgie found no regular payday in your history to count from.
        </Notice>
      )}
      <section>
        <h3 className="text-sm text-soft">Spent</h3>
        <p className="text-4xl leading-tight font-bold tracking-tight">{money(data.total)}</p>
        <p className="text-sm text-soft">
          {data.budget_exists
            ? "There was no budget then, so there is nothing to compare it with."
            : "Confirm a budget to see what is safe to spend."}
        </p>
      </section>
      {data.lines.length === 0 ? (
        <p className="text-sm">No spending in these dates.</p>
      ) : (
        <ul className="text-sm">
          {data.lines.map((line) => (
            <li key={line.slug} className="border-t border-line py-2">
              <div className="flex justify-between gap-3">
                <span>{line.name}</span>
                <span className="font-medium">{money(line.spent)}</span>
              </div>
              <div
                aria-hidden
                className="mt-1.5 h-1 rounded-full bg-wing/60"
                style={{ width: `${Math.max(0, (line.spent / most) * 100)}%` }}
              />
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
