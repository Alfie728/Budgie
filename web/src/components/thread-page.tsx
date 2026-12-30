import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams, useSearch } from "@tanstack/react-router";
import { useEffect } from "react";
import type { ThreadView } from "@/api/client";
import { threadQuery } from "@/api/queries";
import { period } from "@/lib/format";
import { readPanel, writePanel, type PanelView } from "@/lib/panel";
import { useWide } from "@/lib/utils";
import { Failed, Loading } from "./notice";
import { Panel } from "./panel";
import { ThreadItems } from "./thread-items";
import { Button } from "./ui/button";
import { Sheet } from "./ui/sheet";

const OVERVIEW: PanelView = { page: "overview", cycle: null };

export function ThreadPage() {
  const { key } = useParams({ from: "/t/$key" });
  const search = useSearch({ from: "/t/$key" });
  const navigate = useNavigate({ from: "/t/$key" });
  const wide = useWide();
  const queries = useQueryClient();
  const { data: thread, error, refetch } = useQuery(threadQuery(key));

  // `current` is only a way in. The address then names the thread itself, so it can be kept.
  useEffect(() => {
    if (thread && thread.key !== key) {
      queries.setQueryData(threadQuery(thread.key).queryKey, thread);
      void navigate({ params: { key: thread.key }, search: (now) => now, replace: true });
    }
  }, [thread, key, navigate, queries]);

  if (error && !thread) {
    return (
      <main className="p-6 lg:col-span-2">
        <h1 className="mb-3 text-xl font-semibold">This thread can't be opened</h1>
        <Failed error={error} retry={() => void refetch()} />
      </main>
    );
  }
  if (!thread) {
    return (
      <main className="p-6 lg:col-span-2">
        <Loading label="Opening the thread" />
      </main>
    );
  }

  const view = readPanel(search.panel);
  const show = (next: PanelView | null) =>
    void navigate({
      search: ({ item }) => ({
        ...(item ? { item } : {}),
        ...(next ? { panel: writePanel(next) } : {}),
      }),
      // Closing the sheet adds no step, so Back does not open it again.
      replace: next === null,
    });
  const panel = (shown: PanelView) => (
    <Panel view={shown} home={thread.cycle?.start ?? "current"} onChange={show} />
  );
  return (
    <>
      <main className="flex min-h-0 flex-col overflow-y-auto">
        <div className="mx-auto w-full max-w-2xl flex-1 px-5 py-6">
          <Heading thread={thread} />
          {!wide && (
            <div className="mt-4 flex gap-2">
              <Button onClick={() => show(OVERVIEW)}>Overview</Button>
              <Button onClick={() => show({ page: "transactions", cycle: null })}>
                Transactions
              </Button>
            </div>
          )}
          <div className="mt-6">
            {thread.items.length > 0 ? (
              <ThreadItems items={thread.items} linked={search.item} />
            ) : (
              <p className="max-w-[60ch] text-soft">{emptyText(thread, wide)}</p>
            )}
          </div>
        </div>
      </main>
      {wide ? (
        <aside
          aria-label="Your money"
          className="min-h-0 overflow-y-auto border-l border-line px-5 py-4"
        >
          {panel(view ?? OVERVIEW)}
        </aside>
      ) : (
        <Sheet
          open={view !== null}
          onClose={() => show(null)}
          side="bottom"
          title="Your money"
          hideTitle
        >
          <div className="px-4 pb-8">{view && panel(view)}</div>
        </Sheet>
      )}
    </>
  );
}

function Heading({ thread: { cycle } }: { thread: ThreadView }) {
  return (
    <header>
      <h1 className="text-2xl font-semibold tracking-tight">
        {cycle ? period(cycle.start, cycle.end, true) : "Setup"}
      </h1>
      {cycle && (
        <p className="text-soft">{cycle.status === "current" ? "This cycle" : "Finished cycle"}</p>
      )}
    </header>
  );
}

function emptyText({ cycle }: ThreadView, wide: boolean): string {
  const where = wide ? "beside this" : "under the buttons above";
  if (!cycle) return `Your budget and savings goal are set here. Your money so far is ${where}.`;
  return `Nothing has been said in this thread yet. Your figures for these dates are ${where}.`;
}
