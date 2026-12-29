import { FieldLegend, FieldSet } from "@ui-sdk/react/field";
import { Radio, RadioGroup, RadioIndicator } from "@ui-sdk/react/radio";
import { Check } from "lucide-react";
import { useId, useState } from "react";
import type { CategoryChoice, TransactionRow } from "@/api/client";
import { useChangeCategory, type CategoryEdit } from "@/api/queries";
import { fullDate, money } from "@/lib/format";
import { cn } from "@/lib/utils";
import { Button } from "./ui/button";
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
  const legend = useId();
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
      title={row.name}
      description={`${money(row.amount)} on ${fullDate(row.date)}`}
    >
      <div className="space-y-5 px-5 pb-6">
        <FieldSet>
          <FieldLegend id={legend} className="mb-1 font-semibold">
            Change
          </FieldLegend>
          <RadioGroup
            aria-labelledby={legend}
            value={scope}
            onValueChange={(value) => setScope(value === "merchant" ? "merchant" : "transaction")}
          >
            {row.merchant_id !== null && (
              <ScopeChoice
                value="merchant"
                name={everything}
                note="Past and future ones, apart from any you changed one by one."
              />
            )}
            <ScopeChoice
              value="transaction"
              name="Just this one"
              {...(row.merchant_id === null
                ? { note: "Budgie can't tell who was paid, so only this one can change." }
                : {})}
            />
          </RadioGroup>
        </FieldSet>
        {change.error && (
          <p role="alert" className="rounded-xs border-2 border-over px-3 py-2">
            {change.error.message}
          </p>
        )}
        {[...new Set([...GROUPS, ...categories.map((c) => c.group)])].map((group) => {
          const found = categories.filter((c) => c.group === group);
          if (found.length === 0) return null;
          return (
            <section key={group}>
              <h3 className="mb-1.5 font-semibold">
                {group === "Outside" ? "Not spending" : group}
              </h3>
              <div className="flex flex-wrap gap-1.5">
                {found.map((category) => {
                  const current = category.slug === row.category;
                  return (
                    <Button
                      key={category.slug}
                      disabled={change.isPending}
                      aria-pressed={current}
                      onClick={() => pick(category.slug)}
                      className={cn(
                        current && "border-ink bg-ink text-page hover:bg-ink active:bg-ink",
                      )}
                    >
                      {current && <Check className="size-4" aria-hidden />}
                      {category.name}
                    </Button>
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

function ScopeChoice({ value, name, note }: { value: Scope; name: string; note?: string }) {
  const id = useId();
  return (
    <label className="flex min-h-10 cursor-pointer gap-3 py-2 pointer-coarse:min-h-11">
      <Radio
        value={value}
        aria-labelledby={`${id}name`}
        aria-describedby={note && `${id}note`}
        className="mt-0.5 grid size-5 shrink-0 place-items-center rounded-full border-2 border-edge data-checked:border-ink"
      >
        <RadioIndicator className="size-2.5 rounded-full bg-ink" />
      </Radio>
      <span className="min-w-0 wrap-anywhere">
        <span id={`${id}name`}>{name}</span>
        {note && (
          <span id={`${id}note`} className="block text-sm text-soft">
            {note}
          </span>
        )}
      </span>
    </label>
  );
}
