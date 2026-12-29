import { useQuery } from "@tanstack/react-query";
import { Collapsible, CollapsiblePanel, CollapsibleTrigger } from "@ui-sdk/react/collapsible";
import { ChevronDown } from "lucide-react";
import type { CSSProperties, ReactNode } from "react";
import type { BudgetOverview, SpendingOverview } from "@/api/client";
import { overviewQuery, transactionsQuery } from "@/api/queries";
import {
  addDays,
  count,
  fullDate,
  listed,
  money,
  period,
  shortDate,
  spokenDate,
  weekdayDate,
} from "@/lib/format";
import {
  dailyLine,
  daysLeft,
  dayToDayResult,
  mood,
  outrunsAccount,
  paceIsLow,
  type Mood,
} from "@/lib/spending";
import { cn } from "@/lib/utils";
import { BudgetLines, SpendingLines } from "./budget-lines";
import { Chart } from "./chart";
import { Failed, Loading, Notice } from "./notice";
import { AsOf, gapText, periodLabel } from "./period-header";

/** The answer first, then how it got there, then every line. `tabs` go below the answer. */
export function Overview({ cycle, tabs }: { cycle: string; tabs: ReactNode }) {
  const { data, error, refetch, isPlaceholderData } = useQuery(overviewQuery(cycle));
  const failed = error && <Failed error={error} retry={() => void refetch()} />;
  if (!data) {
    return (
      <div className="space-y-5">
        {failed ?? <Loading label="Loading your overview" />}
        {tabs}
      </div>
    );
  }
  return (
    <div
      aria-busy={isPlaceholderData}
      className={cn("@container space-y-5 transition-opacity", isPlaceholderData && "opacity-75")}
    >
      <h1 className="sr-only">Overview, {period(data.start, data.end, true)}</h1>
      {failed}
      {data.kind === "budget" && <Budget data={data} tabs={tabs} />}
      {data.kind === "spending" && <Spending data={data} tabs={tabs} />}
      {data.kind === "no_data" && (
        <>
          <Headline title={data.as_of ? "No data for these dates yet" : "No transactions yet"}>
            <AsOf data={data} />
          </Headline>
          <Notice title={data.as_of ? "Add a newer export" : "Bring in a NetBank export to start"}>
            {data.as_of ? (
              `Budgie last got your data on ${fullDate(data.as_of)}, before this cycle started.`
            ) : (
              <p>
                For now this is done in a terminal, with{" "}
                <code className="text-ink">make import</code>. Your spending then appears here.
              </p>
            )}
          </Notice>
          {tabs}
        </>
      )}
    </div>
  );
}

function Headline({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <header className="space-y-2">
      <h2 className="headline">{title}</h2>
      {children}
    </header>
  );
}

/** One big figure, with what it is beside it. */
function Answer({
  cents,
  title,
  state = "fine",
  children,
}: {
  cents: number;
  title: string;
  state?: Mood;
  children: ReactNode;
}) {
  const text = money(cents);
  return (
    <div className="flex flex-wrap items-end gap-x-6 gap-y-3">
      <p
        className="figure"
        data-mood={state}
        style={{ "--characters": text.length } as CSSProperties}
      >
        {text}
      </p>
      <div className="min-w-60 flex-1 text-base leading-snug text-balance @xl:text-lg">
        <h2 className="font-bold">{title}</h2>
        {children}
      </div>
    </div>
  );
}

const WITHHELD = {
  gap: "Rows are missing, so Budgie can't say what is left.",
  payday:
    "Budgie can't tell when your next pay arrives, so it can't say what has to last until then.",
  closing_balance:
    "The last day's rows don't settle on one closing balance, so the cash check before payday is hidden.",
};

function Budget({ data, tabs }: { data: BudgetOverview; tabs: ReactNode }) {
  const { safe_to_spend: safe, cash } = data;
  const missing = data.gaps.length > 0;
  // The notice about missing rows already gives that reason.
  const reasons = data.withheld.filter((reason) => reason !== "gap" || !missing);
  return (
    <>
      {data.status === "finished" ? (
        <Finished data={data} />
      ) : safe ? (
        <SafeToSpend data={data} safe={safe} />
      ) : (
        <Headline title="Safe to spend is hidden">
          <AsOf data={data} />
        </Headline>
      )}
      {missing && (
        <Notice tone="warn" title="Some transactions are missing">
          Budgie has no rows {gapText(data.gaps)}, so{" "}
          {data.withheld.includes("gap") && "it can't say what is left and "}these totals may be too
          low. Import an export that covers those dates to fill them in.
        </Notice>
      )}
      {reasons.length > 0 && (
        <Notice title={safe ? "Cash check hidden" : "Why it is hidden"}>
          {reasons.map((reason) => (
            <p key={reason}>{WITHHELD[reason]}</p>
          ))}
        </Notice>
      )}
      {cash && cash.gap > 0 && <CashWarning data={data} cash={cash} />}
      {safe && <Working data={data} safe={safe} />}
      {tabs}
      <BudgetLines data={data} />
    </>
  );
}

/** How long the figure has to last. A weekly budget inside fortnightly pay lasts its own week. */
function lasts({ end, today, next_payday: payday }: BudgetOverview, over: boolean) {
  const left = daysLeft({ end, today });
  const toGo =
    left === 0 ? "This is the last day of the cycle." : `${count(left, "day", "days")} left`;
  const close = left === 0 ? toGo : `${toGo}${payday === end ? "" : " in this cycle"}.`;
  if (!payday) return close;
  // The pay may have arrived since the last data did.
  if (payday <= today) return `Payday was due on ${spokenDate(payday)}. ${close}`;
  if (over) return `Payday is ${spokenDate(payday)}. ${close}`;
  if (payday <= end) return `Until payday, ${spokenDate(payday)}. ${close}`;
  return `Until this cycle ends on ${spokenDate(addDays(end, -1))}. Payday is ${spokenDate(payday)}.`;
}

/** The figure comes from the budget, so it is only called safe when the account can cover it. */
function figureName(data: BudgetOverview): string {
  return outrunsAccount(data) ? "Left in your day-to-day budget" : "Safe to spend";
}

function SafeToSpend({
  data,
  safe,
}: {
  data: BudgetOverview;
  safe: NonNullable<BudgetOverview["safe_to_spend"]>;
}) {
  const state = mood(data);
  const left = daysLeft(data);
  return (
    <div className="space-y-2">
      <Answer
        cents={Math.abs(safe.remaining)}
        title={state === "over" ? "Over what you can spend" : figureName(data)}
        state={state}
      >
        <p>{lasts(data, state === "over")}</p>
      </Answer>
      <AsOf data={data} />
      {/* Never colour alone. */}
      {outrunsAccount(data) && <p className="font-semibold">It may not all be safe to spend.</p>}
      {state === "low" && (safe.remaining === 0 || paceIsLow(data)) && (
        <p className="font-semibold">
          {safe.remaining === 0 ? "Nothing left" : "Running low"}
          {left > 0 && `, with ${count(left, "day", "days")} still to go`}.
        </p>
      )}
    </div>
  );
}

/** A finished cycle has a result in place of an amount to spend. Missing rows would make it wrong. */
function Finished({ data }: { data: BudgetOverview }) {
  const dates = `Finished cycle, ${period(data.start, data.end)}`;
  const stopped = data.as_of !== null && data.as_of < data.end;
  const result = dayToDayResult(data.lines);
  if (stopped || data.data_from !== null || data.gaps.length > 0 || result === null) {
    return (
      <>
        <Headline title={stopped || data.data_from ? "This cycle is incomplete" : "Finished cycle"}>
          <AsOf data={data} />
        </Headline>
        {stopped && data.as_of && (
          <Notice title="Its last days are not counted">
            Budgie last got your data on {fullDate(data.as_of)}, before the cycle ended.
          </Notice>
        )}
      </>
    );
  }
  return (
    <div className="space-y-2">
      <Answer
        cents={Math.abs(result)}
        title={
          result === 0
            ? "Exactly on your day-to-day budget"
            : `${result > 0 ? "Under" : "Over"} your day-to-day budget`
        }
      >
        <p>{dates}</p>
      </Answer>
      <AsOf data={data} />
    </div>
  );
}

function CashWarning({
  data,
  cash,
}: {
  data: BudgetOverview;
  cash: NonNullable<BudgetOverview["cash"]>;
}) {
  // What the projection takes off today's balance, so the reader knows what it assumes.
  const assumed = [
    cash.charges > 0 && "pay your bills",
    cash.saving > 0 && "reach your savings target",
    cash.flexible > 0 && "spend the rest of your budget",
  ].filter((part) => part !== false);
  const names = new Map(data.lines.map((line) => [line.slug, line.name]));
  const held = new Map<string, number>();
  const skipped: string[] = [];
  let { uncovered } = cash;
  for (const cut of cash.cuts) {
    const name = names.get(cut.slug) ?? cut.slug.replaceAll("_", " ");
    if (cut.speed === "now") {
      // The projection can run into the next cycle, which has a budget of its own.
      const when = cut.effective < data.end ? "" : ` after ${shortDate(addDays(data.end, -1))}`;
      held.set(name + when, (held.get(name + when) ?? 0) + cut.cents);
    } else if (cut.effective < data.today) {
      // It has been due since the last data arrived, so it is too late to stop.
      uncovered += cut.cents;
    } else {
      skipped.push(`the ${money(cut.cents)} ${name} payment due ${shortDate(cut.effective)}`);
    }
  }
  const steps = [
    held.size > 0 &&
      `spend ${listed([...held].map(([name, cents]) => `${money(cents)} less on ${name}`))}`,
    skipped.length > 0 && `stop ${listed(skipped)}`,
  ].filter((step) => step !== false);
  return (
    <Notice
      tone="warn"
      title={
        cash.balance < 0
          ? "You may run out of money before payday"
          : "You may run low before payday"
      }
    >
      <p>
        {assumed.length > 0
          ? `After you ${listed(assumed)}, your account would`
          : "Your account will"}{" "}
        {cash.balance < 0
          ? `be ${money(-cash.balance)} overdrawn`
          : `have ${money(cash.balance)} left`}
        {data.next_payday && ` just before ${weekdayDate(data.next_payday)}`}.
        {cash.buffer > 0 &&
          ` That is ${money(cash.gap)} under your ${money(cash.buffer)} minimum balance.`}
      </p>
      {steps.length > 0 && (
        <p className="font-semibold text-ink">
          {uncovered > 0
            ? "To get closer"
            : cash.buffer > 0
              ? "To keep your minimum balance"
              : "To stay above zero"}
          , {steps.join(", and ")}.
          {uncovered > 0 && ` You would still be ${money(uncovered)} short.`}
        </p>
      )}
    </Notice>
  );
}

/** The path from pay to the figure: day by day, then term by term. */
function Working({
  data,
  safe,
}: {
  data: BudgetOverview;
  safe: NonNullable<BudgetOverview["safe_to_spend"]>;
}) {
  const rows = useQuery(transactionsQuery(data.start));
  const line = rows.data ? dailyLine(data, rows.data) : null;
  const terms: [string, number][] = [
    ["Pay for this cycle", safe.available],
    [safe.carry < 0 ? "Overspent last cycle" : "Left from last cycle", safe.carry],
    ["Savings target", -safe.target],
    ["Fixed bills", -safe.fixed],
    ["Set aside for later bills", -safe.reserve],
    ["Day-to-day spending so far", -safe.spent],
  ];
  return (
    <div className="space-y-2">
      {line ? (
        <Chart data={data} line={line} />
      ) : (
        // Keeps the page still while the rows arrive. With no line to show, there is no gap.
        rows.isFetching && <div className="h-52 @xl:h-60" />
      )}
      <Collapsible className="max-w-lg text-[0.9375rem]">
        <CollapsibleTrigger className="group flex min-h-10 items-center gap-1 font-medium underline underline-offset-4 pointer-coarse:min-h-11">
          How this is worked out
          <ChevronDown
            className="size-4 transition-transform group-aria-expanded:rotate-180"
            aria-hidden
          />
        </CollapsibleTrigger>
        <CollapsiblePanel>
          <dl className="mt-1 space-y-1">
            {terms
              .filter(([, cents], index) => cents !== 0 || index === 0)
              .map(([name, cents]) => (
                <div key={name} className="flex justify-between gap-4">
                  <dt>{name}</dt>
                  <dd>{money(cents)}</dd>
                </div>
              ))}
            <div className="flex justify-between gap-4 border-t border-edge pt-1 font-semibold">
              <dt>{figureName(data)}</dt>
              <dd>{money(safe.remaining)}</dd>
            </div>
          </dl>
          {safe.extra_pay > 0 && (
            <p className="mt-3 text-soft">
              {money(safe.extra_pay)} of extra pay arrived too. It is left out until you decide what
              it is for.
            </p>
          )}
        </CollapsiblePanel>
      </Collapsible>
    </div>
  );
}

function Spending({ data, tabs }: { data: SpendingOverview; tabs: ReactNode }) {
  return (
    <>
      <div className="space-y-2">
        <Answer cents={data.total} title={`Spent, ${period(data.start, data.end)}`}>
          <p>{periodLabel(data)}</p>
        </Answer>
        <AsOf data={data} />
      </div>
      {data.gaps.length > 0 && (
        <Notice tone="warn" title="Some transactions are missing">
          Budgie has no rows {gapText(data.gaps)}, so these totals may be too low. Import an export
          that covers those dates to fill them in.
        </Notice>
      )}
      {data.basis === "calendar" && (
        <Notice title="These are calendar months">
          Budgie found no regular payday in your history to count from.
        </Notice>
      )}
      <p className="text-soft">
        {data.basis === "budget"
          ? "There was no budget then, so there is nothing to compare it with."
          : "Confirm a budget to see what is safe to spend."}
      </p>
      {tabs}
      <SpendingLines lines={data.lines} />
    </>
  );
}
