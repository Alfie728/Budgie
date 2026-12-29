import { Progress, ProgressIndicator, ProgressTrack } from "@ui-sdk/react/progress";
import type { ReactNode } from "react";
import type { BudgetOverview, SpendingOverview } from "@/api/client";
import { count, money, shortDate } from "@/lib/format";
import { cn } from "@/lib/utils";
import { gapText } from "./period-header";

type Line = BudgetOverview["lines"][number];

const KINDS = {
  flexible: { name: "Day to day", bar: "bg-flexible" },
  fixed: { name: "Fixed bills", bar: "bg-fixed" },
  reserve: { name: "Set aside for bigger bills", bar: "bg-reserve" },
};

function notes(line: Line): string[] {
  const found: string[] = [];
  if (line.kind === "reserve") found.push(`Since ${shortDate(line.since)}`);
  if (line.actual < 0) found.push("Refunds came to more than spending");
  if (line.missing) found.push(count(line.missing, "charge not seen", "charges not seen"));
  if (line.changed) found.push(count(line.changed, "price changed", "prices changed"));
  if (line.extra) found.push(count(line.extra, "unexpected charge", "unexpected charges"));
  if (line.kind === "reserve" && line.gaps.length > 0) {
    found.push(`Rows are missing ${gapText(line.gaps)}, so this may be too low`);
  }
  if (line.budget === null) found.push("Budget unknown after the line was split");
  return found;
}

/** Every budget line and the savings goal: what is left, then what it is made of. */
export function BudgetLines({ data }: { data: BudgetOverview }) {
  // The catch-all line only matters once something lands on it.
  const shown = data.lines.filter((l) => l.slug !== "other" || l.actual !== 0 || l.budget !== 0);
  const group = (kind: keyof typeof KINDS) => {
    const lines = shown.filter((line) => line.kind === kind);
    if (lines.length === 0) return null;
    return (
      <Group title={KINDS[kind].name} aside="Left">
        {lines.map((line) => (
          <BudgetLine key={line.slug} line={line} />
        ))}
      </Group>
    );
  };
  return (
    <div className="grid max-w-4xl gap-x-10 gap-y-7 @xl:grid-cols-2">
      <div>{group("flexible")}</div>
      <div className="space-y-7">
        {group("fixed")}
        {group("reserve")}
        <Savings saved={data.saved} target={data.target} />
      </div>
    </div>
  );
}

function Group({
  title,
  aside,
  children,
}: {
  title: string;
  aside: string | undefined;
  children: ReactNode;
}) {
  return (
    <section aria-label={title}>
      <div className="flex items-baseline justify-between gap-3 pb-1.5">
        <h2 className="font-semibold">{title}</h2>
        {aside && <span className="text-sm text-soft">{aside}</span>}
      </div>
      <ul>{children}</ul>
    </section>
  );
}

function BudgetLine({ line }: { line: Line }) {
  const { budget, actual, difference } = line;
  const over = difference !== null && difference < 0;
  const share = budget ? (actual / budget) * 100 : over ? 100 : 0;
  return (
    <Row
      name={line.name}
      notes={notes(line)}
      amount={difference === null ? "–" : over ? `${money(-difference)} over` : money(difference)}
      over={over}
      bar={
        budget === null ? null : (
          <Bar share={share} color={over ? "bg-over" : KINDS[line.kind].bar} />
        )
      }
      made={budget === null ? `${money(actual)} spent` : `${money(actual)} of ${money(budget)}`}
    />
  );
}

function Savings({ saved, target }: { saved: number; target: number }) {
  const share = target > 0 ? Math.min(100, Math.max(0, (saved / target) * 100)) : 0;
  const progress =
    saved < 0
      ? "More came out than went in"
      : target <= 0
        ? "No target set"
        : saved >= target
          ? "Target reached"
          : `${money(target - saved)} to go`;
  return (
    <Group title="Savings" aside={progress}>
      <Row
        name="Saved this cycle"
        amount={money(saved)}
        bar={
          target > 0 && (
            <Progress
              aria-label="Savings this cycle"
              value={share}
              getValueLabel={() => `${money(saved)} of ${money(target)}`}
            >
              <ProgressTrack className="block h-[7px] bg-line">
                <ProgressIndicator
                  className="block h-full bg-savings"
                  style={{ width: `${share}%` }}
                />
              </ProgressTrack>
            </Progress>
          )
        }
        made={target > 0 ? `Target ${money(target)}` : ""}
      />
    </Group>
  );
}

/** Spending by category, for dates with no budget to compare it with. */
export function SpendingLines({ lines }: { lines: SpendingOverview["lines"] }) {
  const most = Math.max(1, ...lines.map((line) => line.spent));
  if (lines.length === 0) return <p>No spending in these dates.</p>;
  return (
    <section aria-label="Spending by category" className="max-w-4xl">
      <h2 className="pb-1.5 font-semibold">By category</h2>
      <ul className="grid gap-x-10 @xl:grid-cols-2">
        {lines.map((line) => (
          <Row
            key={line.slug}
            name={line.name}
            amount={money(line.spent)}
            bar={<Bar share={(line.spent / most) * 100} color="bg-flexible" />}
          />
        ))}
      </ul>
    </section>
  );
}

function Row({
  name,
  notes: found = [],
  amount,
  over = false,
  bar,
  made,
}: {
  name: string;
  notes?: string[];
  amount: string;
  over?: boolean;
  bar: ReactNode;
  made?: string;
}) {
  return (
    <li className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-1 border-t border-line py-2.5">
      <div className="wrap-anywhere">{name}</div>
      <b className={cn("self-start text-right font-semibold", over && "text-over")}>{amount}</b>
      <div className={made === undefined ? "col-span-2" : ""}>{bar}</div>
      {made !== undefined && <div className="text-right text-sm text-soft">{made}</div>}
      {found.length > 0 && (
        <div className="col-span-2 text-sm text-soft">
          {found.map((note) => (
            <p key={note}>{note}</p>
          ))}
        </div>
      )}
    </li>
  );
}

function Bar({ share, color }: { share: number; color: string }) {
  return (
    <div aria-hidden className="h-[7px] bg-line">
      <div
        className={cn("h-full", color)}
        style={{ width: `${Math.min(100, Math.max(0, share))}%` }}
      />
    </div>
  );
}
