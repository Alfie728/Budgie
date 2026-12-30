import { useQuery } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import type { TransactionRow, Transactions as Data } from "@/api/client";
import { transactionsQuery, useChangeCategory } from "@/api/queries";
import { fullDate, longDay, money, period, shortDate } from "@/lib/format";
import { cn } from "@/lib/utils";
import { CategoryPicker } from "./category-picker";
import { Failed, Loading, Notice } from "./notice";
import { AsOf, gapText, periodLabel } from "./period-header";
import { Button } from "./ui/button";

export function Transactions({ cycle, tabs }: { cycle: string; tabs: ReactNode }) {
  const { data, error, refetch, isPlaceholderData } = useQuery(transactionsQuery(cycle));
  const [editing, setEditing] = useState<TransactionRow | null>(null);
  const failed = error && <Failed error={error} retry={() => void refetch()} />;
  if (!data) {
    return (
      <div className="space-y-5">
        {tabs}
        {failed ?? <Loading label="Loading your transactions" />}
      </div>
    );
  }
  const names = new Map(data.categories.map((c) => [c.slug, c.name]));
  const days = Map.groupBy(data.rows, (row) => row.date);
  return (
    <>
      <div
        aria-busy={isPlaceholderData}
        className={cn(
          "@container max-w-4xl space-y-6 transition-opacity",
          isPlaceholderData && "opacity-75",
        )}
      >
        {tabs}
        <header className="space-y-2">
          <h1 className="headline">Transactions</h1>
          <p>
            {periodLabel(data)}, {period(data.start, data.end, true)}
          </p>
          <AsOf data={data} />
        </header>
        {failed}
        {data.gaps.length > 0 && (
          <Notice tone="warn" title="Some transactions are missing">
            Budgie has no rows {gapText(data.gaps)}.
          </Notice>
        )}
        {data.review.length > 0 && <Review data={data} names={names} onEdit={setEditing} />}
        {data.rows.length === 0 && (
          <p>
            {data.through
              ? "No transactions in these dates."
              : data.as_of
                ? `Budgie last got your data on ${fullDate(data.as_of)}, before this cycle started.`
                : "No transactions yet. Import a NetBank export with `make import`."}
          </p>
        )}
        {[...days].map(([day, rows]) => (
          <section key={day}>
            <h2 className="pb-1.5 font-semibold">{longDay(day)}</h2>
            <ul>
              {rows.map((row) => (
                <li
                  key={row.id}
                  className="grid grid-cols-[minmax(0,1fr)_auto] items-start gap-x-4 gap-y-1 border-t border-line py-2.5 @xl:grid-cols-[minmax(0,1fr)_auto_7.5rem] @xl:items-center"
                >
                  <div className="min-w-0">
                    <p className="wrap-anywhere">{row.name}</p>
                    {(row.memo || row.location) && (
                      <p className="text-sm wrap-anywhere text-soft">{row.memo || row.location}</p>
                    )}
                  </div>
                  <p
                    className={cn(
                      "text-right font-semibold @xl:order-last",
                      row.amount > 0 && "text-fixed",
                    )}
                  >
                    {row.amount > 0 && "+"}
                    {money(row.amount)}
                  </p>
                  <Button
                    onClick={() => setEditing(row)}
                    aria-label={`Change category, now ${names.get(row.category ?? "") ?? "not sorted"}, for ${row.name}`}
                    className="min-h-8 justify-self-start border-line px-2.5 text-left hover:border-edge"
                  >
                    {names.get(row.category ?? "") ?? "Not sorted yet"}
                  </Button>
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
      {editing && (
        <CategoryPicker
          row={editing}
          categories={data.categories}
          onClose={() => setEditing(null)}
        />
      )}
    </>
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
    <section className="rounded-xs border-2 border-edge px-4 pt-3 pb-1">
      <h2 className="font-semibold">Is this right?</h2>
      <p className="text-soft">Budgie wasn't sure about these. You see up to five a week.</p>
      <ul className="mt-2">
        {data.review.map(({ transaction: row, reason }) => {
          const guess = reason === "low" && row.category ? names.get(row.category) : undefined;
          const merchant = row.merchant_id;
          return (
            <li key={row.id} className="border-t border-line py-3 first:border-0">
              <div className="flex justify-between gap-3">
                <span className="min-w-0 wrap-anywhere">
                  {row.name}
                  {row.memo && `, “${row.memo}”`}
                </span>
                <span className="shrink-0 font-semibold">{money(row.amount)}</span>
              </div>
              <p className="text-sm text-soft">
                {shortDate(row.date)}
                {guess ? `, sorted as ${guess}` : ", not sorted yet"}
              </p>
              <div className="mt-2 flex flex-wrap gap-2">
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
        <p role="alert" className="pb-3 text-over">
          {change.error.message}
        </p>
      )}
    </section>
  );
}
