import { useEffect } from "react";
import type { Live } from "@/api/ask";
import type { ThreadItem } from "@/api/client";
import { fullDate, period, addDays } from "@/lib/format";
import { cn } from "@/lib/utils";
import { Answer, Words } from "./answer";
import { gapText } from "./period-header";

/**
 * Everything the thread has shown, then the answer on its way. A link can name one item, which is
 * scrolled to and marked.
 */
export function ThreadItems({
  items,
  linked,
  live,
}: {
  items: readonly ThreadItem[];
  linked: string | undefined;
  live: Live | null;
}) {
  useEffect(() => {
    if (linked) document.getElementById(linked)?.scrollIntoView({ block: "center" });
  }, [linked]);
  return (
    <ol className="space-y-5">
      {items.map((item) => (
        <li
          key={item.id}
          id={item.id}
          aria-current={item.id === linked ? "true" : undefined}
          className={cn(
            "rounded-xs",
            item.id === linked && "outline-2 outline-offset-6 outline-trend",
          )}
        >
          <Content item={item} />
        </li>
      ))}
      {live && live.question !== null && (
        <li>
          <Question>{live.question}</Question>
        </li>
      )}
      {live && (
        <li className="space-y-3">
          {live.text && <Words>{live.text}</Words>}
          {/* Read out by the chat's own status line. */}
          {live.status && (
            <p aria-hidden className="animate-pulse text-soft">
              {live.status}…
            </p>
          )}
        </li>
      )}
    </ol>
  );
}

function Question({ children }: { children: string }) {
  return (
    <p className="ml-auto w-fit max-w-[85%] rounded-xs bg-bubble px-4 py-2.5 wrap-anywhere whitespace-pre-wrap">
      {children}
    </p>
  );
}

function Content({ item: { content, as_of } }: { item: ThreadItem }) {
  switch (content.kind) {
    case "question":
      return <Question>{content.text}</Question>;
    case "answer":
      return <Answer content={content} />;
    case "import":
      return (
        <section className="rounded-xs border border-edge bg-card p-4 text-sm">
          <h3 className="font-semibold">
            {content.already_imported
              ? "File already added"
              : content.source === "csv"
                ? "Export added"
                : "Statement added"}
          </h3>
          {content.first_date && content.last_date && (
            <p className="text-soft">
              {period(content.first_date, addDays(content.last_date, 1), true)}
            </p>
          )}
          <p className="mt-2">
            {content.source === "csv"
              ? `${content.rows_new} new, ${content.rows_matched} already here.`
              : `${content.rows_enriched} transactions gained their purchase details.`}
          </p>
          {content.gaps.length > 0 && <p>Rows are still missing {gapText(content.gaps)}.</p>}
          {as_of && <p className="mt-2 text-xs text-soft">As of {fullDate(as_of)}.</p>}
        </section>
      );
  }
}
