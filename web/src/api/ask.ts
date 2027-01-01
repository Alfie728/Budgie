import { useQueryClient } from "@tanstack/react-query";
import { EventSourceParserStream } from "eventsource-parser/stream";
import { useRef, useState } from "react";
import { reveal } from "@/lib/reveal";
import { waiting } from "@/lib/thread";
import { ApiError, client, unwrap, type StreamEvent, type ThreadItem } from "./client";
import { threadQuery } from "./queries";

/** An answer on its way. */
export interface Live {
  /** The question just sent, or null when the thread's last one is being tried again. */
  question: string | null;
  /** How many items the thread had before it. The server may already list the question too. */
  before: number;
  text: string;
  /** What is happening, until there are words to read. */
  status: string;
}

export interface Talk {
  draft: string;
  live: Live | null;
  problem: string | null;
  /** The last question asked here has its answer. */
  answered: boolean;
}

const QUIET: Talk = { draft: "", live: null, problem: null, answered: false };

/** The server said the answer broke, in words written for the reader. */
class Broken extends Error {}

/** Each event of one answer. The body is null to try the last question again. */
async function* answer(
  thread: string,
  text: string | null,
  taken: () => void,
): AsyncGenerator<StreamEvent> {
  const body = unwrap(
    await client.POST("/api/threads/{key}/messages", {
      params: { path: { key: thread } },
      body: { text },
      parseAs: "stream",
    }),
  );
  taken();
  if (!body) return;
  const reader = body
    .pipeThrough(new TextDecoderStream() as ReadableWritablePair<string, Uint8Array<ArrayBuffer>>)
    .pipeThrough(new EventSourceParserStream())
    .getReader();
  // Safari cannot loop over a stream with `for await`.
  for (let next = await reader.read(); !next.done; next = await reader.read()) {
    yield JSON.parse(next.value.data) as StreamEvent;
  }
}

/**
 * Asking in each thread. It is kept above the chat, so closing the sheet on a phone or opening
 * another thread loses neither a half-typed question nor an answer on its way.
 */
export function useAsking() {
  const queries = useQueryClient();
  const [talks, setTalks] = useState<Record<string, Talk>>({});
  const busy = useRef(new Set<string>());

  const change = (thread: string, next: (talk: Talk) => Partial<Talk>) =>
    setTalks((all) => {
      const talk = all[thread] ?? QUIET;
      return { ...all, [thread]: { ...talk, ...next(talk) } };
    });
  const live = (thread: string, next: (live: Live) => Partial<Live>) =>
    change(thread, (talk) => (talk.live ? { live: { ...talk.live, ...next(talk.live) } } : {}));

  async function ask(thread: string, text: string | null) {
    if (busy.current.has(thread)) return;
    busy.current.add(thread);
    const { queryKey } = threadQuery(thread);
    const before = queries.getQueryData(queryKey)?.items ?? [];
    // The next question can be asked before the thread has reloaded with this one's real id.
    const asking = `asked-${before.length}`;
    const asked: ThreadItem[] =
      text === null
        ? before
        : [...before, { id: asking, as_of: null, content: { kind: "question", text } }];
    const keep = (items: ThreadItem[]) =>
      queries.setQueryData(queryKey, (now) => now && { ...now, items });
    change(thread, () => ({
      live: {
        question: text,
        before: before.length,
        text: "",
        status: "Reading your question",
      },
      problem: null,
      answered: false,
    }));

    let attempt = 1;
    const words = reveal((next) => live(thread, (now) => ({ text: now.text + next, status: "" })));
    let accepted = false;
    let answered = false;
    try {
      for await (const event of answer(thread, text, () => (accepted = true))) {
        if (event.type === "status") live(thread, () => ({ status: event.text }));
        else if (event.type === "token") {
          if (event.attempt > attempt) {
            // A later attempt replaces what an earlier one had written.
            attempt = event.attempt;
            words.clear();
            live(thread, () => ({ text: "" }));
          }
          words.add(event.text);
        } else if (event.type === "done") {
          answered = true;
          await words.done();
          const { id, text: whole, outcome, steps } = event;
          keep([
            ...asked,
            { id, as_of: null, content: { kind: "answer", text: whole, outcome, steps } },
          ]);
        } else if (event.type === "error") throw new Broken(event.message);
      }
      if (!answered) throw new TypeError("The answer stopped part-way");
      change(thread, () => ({ live: null, answered: true }));
      for (const stale of [queryKey, ["panel"], ["threads"]]) {
        void queries.invalidateQueries({ queryKey: stale });
      }
    } catch (error) {
      words.clear();
      if (answered) {
        // The answer is whole and saved. Only the end of the connection was lost.
        change(thread, () => ({ live: null, answered: true }));
        return;
      }
      if (accepted) keep(asked);
      const fresh = await queries.fetchQuery(threadQuery(thread)).catch(() => null);
      const saved =
        accepted ||
        (!(error instanceof ApiError) && fresh !== null && fresh.items.length > before.length);
      // The answer can be saved even though its last words never arrived.
      const finished = saved && fresh !== null && !waiting(fresh.items);
      change(thread, ({ draft }) => ({
        live: null,
        answered: finished,
        problem: finished ? null : reason(error, saved),
        draft: saved ? draft : draft || (text ?? ""),
      }));
    } finally {
      busy.current.delete(thread);
    }
  }

  return {
    talk: (thread: string) => talks[thread] ?? QUIET,
    ask: (thread: string, text: string | null) => void ask(thread, text),
    write: (thread: string, draft: string) => change(thread, () => ({ draft })),
  };
}

function reason(error: unknown, saved: boolean): string {
  if (error instanceof ApiError || error instanceof Broken) return error.message;
  return saved
    ? "The connection was lost before the answer was finished. Your question is saved."
    : "Budgie's server did not answer. Check that it is running.";
}
