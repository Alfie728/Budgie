import { Check } from "lucide-react";
import { useState } from "react";
import type { CategoryChoice, TransactionRow } from "@/api/client";
import { useChangeCategory, type CategoryEdit } from "@/api/queries";
import { fullDate, money } from "@/lib/format";
import { cn } from "@/lib/utils";
import { Sheet } from "./ui/sheet";

// The order to show them in. A group not named here goes last.
const GROUPS = [
  "Food",
  "Housing",
  "Transport",
  "Health",
  "Lifestyle",
  "Family",
  "Financial",
  "Other",
  "Outside",
];

type Scope = CategoryEdit["scope"];

/** Tap a category to save it, for this purchase or for everything like it. */
export function CategoryPicker({
  row,
  categories,
  onClose,
}: {
  row: TransactionRow;
  categories: readonly CategoryChoice[];
  onClose: () => void;
}) {
  // A purchase already changed by itself ignores its merchant, so start from that choice.
  const [scope, setScope] = useState<Scope>(
    row.merchant_id === null || row.single ? "transaction" : "merchant",
  );
  const change = useChangeCategory();
  const everything = row.memo
    ? `Every “${row.memo}” transfer with ${row.name}`
    : row.memo === ""
      ? `Every transfer with ${row.name} that has no note`
      : `Everything from ${row.name}`;
  const pick = (category: string) => {
    const id = scope === "merchant" && row.merchant_id !== null ? row.merchant_id : row.id;
    change.mutate({ scope, id, category }, { onSuccess: onClose });
  };
  return (
    <Sheet
      open
      onClose={onClose}
      side="center"
      title={row.name}
      description={`${money(row.amount)} on ${fullDate(row.date)}`}
    >
      <div className="space-y-4 px-4 pb-6">
        <fieldset className="space-y-1 text-sm">
          <legend className="mb-1 font-semibold">Change</legend>
          {row.merchant_id !== null && (
            <ScopeChoice
              name={everything}
              note="Past and future ones, apart from any you changed one by one."
              checked={scope === "merchant"}
              onChoose={() => setScope("merchant")}
            />
          )}
          <ScopeChoice
            name="Just this one"
            {...(row.merchant_id === null
              ? { note: "Budgie can't tell who was paid, so only this one can change." }
              : {})}
            checked={scope === "transaction"}
            onChoose={() => setScope("transaction")}
          />
        </fieldset>
        {change.error && (
          <p role="alert" className="rounded-lg bg-warn px-3 py-2 text-sm">
            {change.error.message}
          </p>
        )}
        {[...new Set([...GROUPS, ...categories.map((c) => c.group)])].map((group) => {
          const found = categories.filter((c) => c.group === group);
          if (found.length === 0) return null;
          return (
            <section key={group}>
              <h3 className="mb-1.5 text-sm font-semibold">
                {group === "Outside" ? "Not spending" : group}
              </h3>
              <div className="flex flex-wrap gap-1.5">
                {found.map((category) => {
                  const current = category.slug === row.category;
                  return (
                    <button
                      key={category.slug}
                      type="button"
                      disabled={change.isPending}
                      aria-pressed={current}
                      onClick={() => pick(category.slug)}
                      className={cn(
                        "inline-flex min-h-9 items-center gap-1 rounded-full border px-3 text-sm disabled:opacity-50",
                        current ? "border-wing bg-wing text-white" : "border-line hover:bg-perch",
                      )}
                    >
                      {current && <Check className="size-4" aria-hidden />}
                      {category.name}
                    </button>
                  );
                })}
              </div>
            </section>
          );
        })}
      </div>
    </Sheet>
  );
}

function ScopeChoice({
  name,
  note,
  checked,
  onChoose,
}: {
  name: string;
  note?: string;
  checked: boolean;
  onChoose: () => void;
}) {
  return (
    <label className="flex min-h-9 cursor-pointer gap-2.5 py-1">
      <input
        type="radio"
        name="scope"
        checked={checked}
        onChange={onChoose}
        className="mt-1 size-4 shrink-0 accent-wing"
      />
      <span>
        {name}
        {note && <span className="block text-soft">{note}</span>}
      </span>
    </label>
  );
}
