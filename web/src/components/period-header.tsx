import type { PanelPeriod } from "@/api/client";
import { fullDate, shortDate } from "@/lib/format";

export function periodLabel({ basis, status }: PanelPeriod): string {
  if (basis) return basis === "budget" ? "Before your first budget" : "No budget yet";
  return status === "current" ? "This cycle" : "Finished cycle";
}

/** How fresh the figures are. It sits right under the figure it dates. */
export function AsOf({ data }: { data: PanelPeriod }) {
  if (!data.as_of) return null;
  return (
    <p className="text-sm text-soft">
      As of {fullDate(data.as_of)}.{data.newest && ` Newest transaction ${shortDate(data.newest)}.`}
      {data.data_from &&
        ` Your history starts on ${shortDate(data.data_from)}, so earlier days are not counted.`}
    </p>
  );
}

/** Dates with no rows. A gap must never look like a quiet week. */
export function gapText(gaps: PanelPeriod["gaps"]): string {
  return gaps
    .map((gap) =>
      gap.after === gap.before
        ? `on ${shortDate(gap.before)}`
        : `between ${shortDate(gap.after)} and ${shortDate(gap.before)}`,
    )
    .join(", and ");
}
