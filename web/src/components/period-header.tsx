import { ChevronLeft, ChevronRight } from "lucide-react";
import type { PanelPeriod } from "@/api/client";
import { fullDate, period, shortDate } from "@/lib/format";
import { Button } from "./ui/button";

function label({ basis, status }: PanelPeriod): string {
  if (basis) return basis === "budget" ? "Before your first budget" : "No budget yet";
  return status === "current" ? "This cycle" : "Finished cycle";
}

/** Which dates the page covers, how fresh they are, and the arrows to step between them. */
export function PeriodHeader({
  data,
  onStep,
}: {
  data: PanelPeriod;
  onStep: (cycle: string) => void;
}) {
  const { previous, next } = data;
  return (
    <header>
      <div className="flex items-center gap-1">
        <Button
          variant="quiet"
          size="icon"
          aria-label="Earlier cycle"
          disabled={!previous}
          onClick={() => previous && onStep(previous)}
          className="-ml-2"
        >
          <ChevronLeft className="size-5" aria-hidden />
        </Button>
        <div className="min-w-0 flex-1 text-center">
          <h2 className="text-lg leading-tight font-semibold">
            {period(data.start, data.end, true)}
          </h2>
          <p className="text-sm text-soft">{label(data)}</p>
        </div>
        <Button
          variant="quiet"
          size="icon"
          aria-label="Later cycle"
          disabled={!next}
          onClick={() => next && onStep(next)}
          className="-mr-2"
        >
          <ChevronRight className="size-5" aria-hidden />
        </Button>
      </div>
      {data.as_of && (
        <p className="mt-2 text-center text-xs text-soft">
          As of {fullDate(data.as_of)}.
          {data.newest && ` Newest transaction ${shortDate(data.newest)}.`}
        </p>
      )}
      {data.data_from && (
        <p className="mt-1 text-center text-xs text-soft">
          Your history starts on {shortDate(data.data_from)}, so earlier days are not counted.
        </p>
      )}
    </header>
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
