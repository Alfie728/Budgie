import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import type { TransactionRow, Transactions as Data } from "@/api/client";
import { transactionsQuery, useChangeCategory } from "@/api/queries";
import { fullDate, longDay, money, shortDate } from "@/lib/format";
import { cn } from "@/lib/utils";
import { CategoryPicker } from "./category-picker";
import { Failed, Loading, Notice } from "./notice";
import { gapText, PeriodHeader } from "./period-header";
import { Button } from "./ui/button";

export function Transactions({
  cycle,
  onStep,
}: {
  cycle: string;
  onStep: (cycle: string) => void;
}) {
  const { data, error, refetch, isPlaceholderData } = useQuery(transactionsQuery(cycle));
  const [editing, setEditing] = useState<TransactionRow | null>(null);
  if (error) return <Failed error={error} retry={() => void refetch()} />;
  if (!data) return <Loading label="Loading your transactions" />;
  const names = new Map(data.categories.map((c) => [c.slug, c.name]));
  const days = Map.groupBy(data.rows, (row) => row.date);
  return (
    <div className={cn("space-y-5 transition-opacity", isPlaceholderData && "opacity-50")}>
      <PeriodHeader
        data={data}
        label={data.status === "current" ? "This cycle" : "Finished"}
        onStep={onStep}
      />
      {data.gaps.length > 0 && (
        <Notice tone="warn" title="Some transactions are missing">
          Budgie has no rows {gapText(data.gaps)}.
        </Notice>
      )}
      {data.review.length > 0 && <Review data={data} names={names} onEdit={setEditing} />}
      {data.rows.length === 0 && (
        <p className="text-sm">
          {data.through
            ? "No transactions in these dates."
            : data.as_of
              ? `Budgie last got your data on ${fullDate(data.as_of)}, before this cycle started.`
              : "No transactions yet. Import a NetBank export with `make import`."}
        </p>
      )}
      {[...days].map(([day, rows]) => (
        <section key={day}>
          <h3 className="mb-1 text-sm font-semibold">{longDay(day)}</h3>
          <ul>
            {rows.map((row) => (
              <li key={row.id} className="flex gap-3 border-t border-line py-2.5 text-sm">
                <div className="min-w-0 flex-1">
                  <p className="break-words">{row.name}</p>
                  {(row.memo || row.location) && (
                    <p className="text-xs break-words text-soft">{row.memo ?? row.location}</p>
                  )}
                  <button
                    type="button"
                    onClick={() => setEditing(row)}
                    aria-label={`Change category, now ${names.get(row.category ?? "") ?? "not sorted"}, for ${row.name}`}
                    className="mt-1 min-h-7 rounded-full border border-line px-2.5 text-xs hover:bg-perch"
                  >
                    {names.get(row.category ?? "") ?? "Not sorted yet"}
                  </button>
                </div>
                <p className={cn("shrink-0 font-medium", row.amount > 0 && "text-wing")}>
                  {row.amount > 0 && "+"}
                  {money(row.amount)}
                </p>
              </li>
            ))}
          </ul>
        </section>
      ))}
      {editing && (
        <CategoryPicker
          row={editing}
          categories={data.categories}
          onClose={() => setEditing(null)}
        />
      )}
    </div>
  );
}

/** Up to five unsure categories a week, from any cycle. */
function Review({
  data,
  names,
  onEdit,
}: {
  data: Data;
  names: Map<string, string>;
  onEdit: (row: TransactionRow) => void;
}) {
  const change = useChangeCategory();
  return (
    <section className="rounded-lg bg-perch p-4">
      <h3 className="font-semibold">Is this right?</h3>
      <p className="text-sm text-soft">
        Budgie wasn't sure about these. You see up to five a week.
      </p>
      <ul className="mt-2">
        {data.review.map(({ transaction: row, reason }) => {
          const guess = reason === "low" && row.category ? names.get(row.category) : undefined;
          const merchant = row.merchant_id;
          return (
            <li key={row.id} className="border-t border-line py-3 text-sm first:border-0">
              <div className="flex justify-between gap-3">
                <span className="min-w-0 break-words">
                  {row.name}
                  {row.memo && `, “${row.memo}”`}
                </span>
                <span className="shrink-0 font-medium">{money(row.amount)}</span>
              </div>
              <p className="text-xs text-soft">
                {shortDate(row.date)}
                {guess ? `, sorted as ${guess}` : ", not sorted yet"}
              </p>
              <div className="mt-2 flex gap-2">
                {guess && merchant !== null && (
                  <Button
                    disabled={change.isPending}
                    onClick={() =>
                      change.mutate({
                        scope: "merchant",
                        id: merchant,
                        category: row.category ?? "",
                      })
                    }
                  >
                    Yes, {guess}
                  </Button>
                )}
                <Button onClick={() => onEdit(row)}>
                  {guess ? "Change it" : "Choose a category"}
                </Button>
              </div>
            </li>
          );
        })}
      </ul>
      {change.error && (
        <p role="alert" className="mt-2 text-sm text-over">
          {change.error.message}
        </p>
      )}
    </section>
  );
}
