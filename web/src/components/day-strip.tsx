import { daysBetween, shortDate } from "@/lib/format";
import { cn } from "@/lib/utils";

/** One mark for each day of the cycle: solid once Budgie has its figures, open until then. */
export function DayStrip({
  start,
  end,
  through,
  today,
}: {
  start: string;
  end: string;
  through: string;
  today: string;
}) {
  const days = daysBetween(start, end);
  const left = days.filter((day) => day > today).length;
  return (
    <div>
      <div
        role="img"
        aria-label={`${left} of ${days.length} days left in this cycle`}
        className="flex gap-1"
      >
        {days.map((day) => (
          <span
            key={day}
            className={cn(
              "h-3 flex-1 rounded-[3px] border-[1.5px] border-ink",
              day <= through && "bg-ink",
            )}
          />
        ))}
      </div>
      <div className="mt-1.5 flex justify-between text-xs">
        <span>{shortDate(start)}</span>
        <span>{left === 1 ? "1 day left" : `${left} days left`}</span>
      </div>
    </div>
  );
}
