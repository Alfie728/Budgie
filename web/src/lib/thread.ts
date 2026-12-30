import type { Step, ThreadItem } from "@/api/client";

/** An answer that leaves its question open, so it can be tried again. */
const open = ({ content }: ThreadItem) =>
  content.kind === "answer" && (content.outcome === "failed" || content.outcome === "refused");

/** Whether the last question still has no real answer. */
export function waiting(items: readonly ThreadItem[]): boolean {
  const last = items.findLast((item) => item.content.kind === "question" || isAnswer(item));
  return last !== undefined && (last.content.kind === "question" || open(last));
}

const isAnswer = ({ content }: ThreadItem) => content.kind === "answer";

/** The items to show: a failed try goes once its question is tried again. */
export function shown(items: readonly ThreadItem[], retrying: boolean): ThreadItem[] {
  return items.filter((item, index) => {
    if (!open(item)) return true;
    const next = items
      .slice(index + 1)
      .find((later) => later.content.kind === "question" || isAnswer(later));
    return next ? !isAnswer(next) : !retrying;
  });
}

const same = (a: Step, b: Step) =>
  a.tool === b.tool && JSON.stringify(a.inputs) === JSON.stringify(b.inputs);

/** What an answer could not check: lookups that failed or never ran, unless the same one later worked. */
export function unchecked(steps: readonly Step[]): string[] {
  const lines = steps
    .filter(
      (step, index) =>
        (step.ended === "failed" || step.ended === "limit") &&
        !steps.slice(index + 1).some((later) => later.ended === "ok" && same(later, step)),
    )
    .map((step) => step.words);
  return [...new Set(lines)].filter(Boolean);
}
