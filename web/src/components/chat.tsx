import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useEffect, useEffectEvent, useRef } from "react";
import type { useAsking } from "@/api/ask";
import type { ThreadView } from "@/api/client";
import { threadQuery } from "@/api/queries";
import { shown, waiting } from "@/lib/thread";
import { Composer } from "./composer";
import { Failed, Loading } from "./notice";
import { ThreadItems } from "./thread-items";
import { Button } from "./ui/button";

/** One thread: what has been said, and the box to ask in. It fills whatever scrolls around it. */
export function Chat({
  thread,
  linked,
  asking,
}: {
  thread: string;
  linked: string | undefined;
  asking: ReturnType<typeof useAsking>;
}) {
  const { data, error, refetch } = useQuery(threadQuery(thread));
  const { draft, live, problem, answered } = asking.talk(thread);
  const root = useRef<HTMLDivElement>(null);
  const end = useRef<HTMLDivElement>(null);
  const atEnd = useRef(true);

  // A chat opens at its newest words, unless a link names an older item.
  const opened = data ? thread : null;
  const openAt = useEffectEvent(() => {
    const item = linked && document.getElementById(linked);
    if (item) item.scrollIntoView({ block: "center" });
    else end.current?.scrollIntoView({ block: "end" });
  });
  useEffect(() => {
    const chat = root.current;
    if (!opened || !chat) return;
    // A phone's sheet has no size until it is on screen, and cannot be scrolled before then.
    const watch = new ResizeObserver(() => {
      if (chat.offsetHeight === 0) return;
      watch.disconnect();
      openAt();
    });
    watch.observe(chat);
    return () => watch.disconnect();
  }, [opened]);

  // It follows an answer as it grows, until the reader scrolls up.
  useEffect(() => {
    if (!opened || !end.current) return;
    const watch = new IntersectionObserver(([seen]) => {
      if (seen) atEnd.current = seen.isIntersecting;
    });
    watch.observe(end.current);
    return () => watch.disconnect();
  }, [opened]);
  useEffect(() => {
    if (live && atEnd.current) end.current?.scrollIntoView({ block: "end" });
  }, [live]);

  if (!data) {
    return (
      <div className="px-5 py-6">
        {error ? (
          <Failed error={error} retry={() => void refetch()} />
        ) : (
          <Loading label="Opening the chat" />
        )}
      </div>
    );
  }

  const ask = (text: string | null) => {
    atEnd.current = true;
    asking.ask(thread, text);
    // The button that asked may be gone. A phone's keyboard stays down.
    if (!window.matchMedia("(pointer: coarse)").matches) {
      document.getElementById("question")?.focus({ preventScroll: true });
    }
  };
  const before = live && live.question !== null ? data.items.slice(0, live.before) : data.items;
  const items = shown(before, live !== null);
  const again = data.can_ask && !live && waiting(data.items);
  return (
    <div ref={root} className="flex min-h-full flex-col">
      <div className="flex-1 space-y-5 px-5 py-6">
        {items.length > 0 || live ? (
          <ThreadItems items={items} linked={linked} live={live} />
        ) : (
          <Empty data={data} ask={ask} />
        )}
        {again && (
          <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
            {items.at(-1)?.content.kind === "question" && (
              <p className="text-soft">This question has no answer yet.</p>
            )}
            <Button className="scroll-mb-44" onClick={() => ask(null)}>
              Try again
            </Button>
          </div>
        )}
      </div>
      <p role="status" className="sr-only">
        {live ? live.status || "Writing the answer" : answered ? "The answer is ready." : ""}
      </p>
      <div className="sticky bottom-0 space-y-2 border-t border-line bg-side px-5 py-3">
        {data.cycle?.status === "finished" && (
          <p className="text-sm text-soft">
            This cycle has finished.{" "}
            <Link
              to="/t/$key"
              params={{ key: "current" }}
              search={({ chat }) => (chat ? { chat } : {})}
              className="text-ink underline underline-offset-4"
            >
              Go to the current one
            </Link>
          </p>
        )}
        {problem && (
          <p role="alert" className="text-sm">
            {problem}
          </p>
        )}
        {data.can_ask ? (
          <Composer
            draft={draft}
            onWrite={(text) => asking.write(thread, text)}
            onSend={(text) => {
              asking.write(thread, "");
              ask(text);
            }}
            busy={live !== null}
          />
        ) : (
          <p className="text-sm text-soft">
            To ask questions here, add an Anthropic key to .env and start Budgie again. Everything
            else works without one.
          </p>
        )}
      </div>
      <div ref={end} />
    </div>
  );
}

function examples(cycle: ThreadView["cycle"]): string[] {
  const both = ["What did I spend on eating out?", "What were my largest purchases?"];
  if (!cycle) return ["What did I spend this month?", ...both];
  if (cycle.status === "finished") return ["How did my budget go?", ...both];
  return [
    "How much is safe to spend?",
    "Can I afford a $180 jacket?",
    "How is my budget going?",
    ...both,
  ];
}

function Empty({ data, ask }: { data: ThreadView; ask: (text: string) => void }) {
  return (
    <>
      <p className="text-soft">
        {data.cycle
          ? "Nothing has been said about this cycle yet."
          : "Nothing has been said here yet."}
      </p>
      {data.can_ask && (
        <ul aria-label="Example questions" className="flex flex-col items-start gap-2">
          {examples(data.cycle).map((question) => (
            <li key={question}>
              <Button className="py-2 text-left" onClick={() => ask(question)}>
                {question}
              </Button>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
