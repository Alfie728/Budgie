import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams, useSearch } from "@tanstack/react-router";
import { MessageSquareText, PanelLeft, PanelRight } from "lucide-react";
import { useEffect, useRef } from "react";
import { overviewQuery, threadQuery, threadsQuery, transactionsQuery } from "@/api/queries";
import { period } from "@/lib/format";
import { readPanel, writePanel, type PanelView } from "@/lib/panel";
import { cn, useColumn, useWide } from "@/lib/utils";
import { Chat } from "./chat";
import { Failed, Loading } from "./notice";
import { Overview } from "./overview";
import { Setup } from "./setup";
import { Threads } from "./threads";
import { ColumnToggle, CyclePicker, Tabs, TopBar } from "./top-bar";
import { Transactions } from "./transactions";
import { Button } from "./ui/button";
import { Sheet } from "./ui/sheet";

const OVERVIEW: PanelView = { page: "overview", cycle: null };

/** One cycle: its money, and the chat about it. */
export function ThreadPage() {
  const { key } = useParams({ from: "/t/$key" });
  const search = useSearch({ from: "/t/$key" });
  const navigate = useNavigate({ from: "/t/$key" });
  const wide = useWide();
  // Below 80rem three columns squeeze the money, so the threads start hidden there.
  const [threadsOpen, setThreadsOpen] = useColumn("threads", "(min-width: 80rem)");
  const [chatChosen, setChatChosen] = useColumn("chat", "(min-width: 64rem)");
  const queries = useQueryClient();
  const main = useRef<HTMLElement>(null);
  const { data: thread, error, refetch } = useQuery(threadQuery(key));
  const threads = useQuery(threadsQuery);
  const known = threads.data?.cycles;
  const cycles = known ?? [];

  // `current` is only a way in. The address then names the thread itself, so it can be kept.
  useEffect(() => {
    if (thread && thread.key !== key) {
      queries.setQueryData(threadQuery(thread.key).queryKey, thread);
      void navigate({
        params: { key: thread.key },
        // With no budget there is only the Setup thread, and the way in is still the money.
        search: (now) => (thread.cycle ? now : { panel: "overview", ...now }),
        replace: true,
      });
    }
  }, [thread, key, navigate, queries]);

  const view = readPanel(search.panel) ?? (key === "setup" ? null : OVERVIEW);
  // A thread's key is its cycle's first day, so its money need not wait for the thread.
  const cycle = view?.cycle ?? (key === "setup" ? "current" : key);
  const missing = error !== null && !thread;
  const ready = key !== "current" && !missing;
  const overview = useQuery({
    ...overviewQuery(cycle),
    enabled: ready && view?.page === "overview",
  });
  const transactions = useQuery({
    ...transactionsQuery(cycle),
    enabled: ready && view?.page === "transactions",
  });
  const data =
    !ready || !view ? undefined : (view.page === "overview" ? overview : transactions).data;

  // New content starts at its top.
  const shown = `${view?.page} ${cycle}`;
  const last = useRef(shown);
  useEffect(() => {
    if (last.current === shown) return;
    last.current = shown;
    if (main.current) main.current.scrollTop = 0;
  }, [shown]);

  // The whole page moves together, unless those dates are older than any thread.
  const step = (to: string) => {
    if (!view) return;
    const { page } = view;
    if (cycles.some((c) => c.start === to)) {
      void navigate({
        params: { key: to },
        search: page === "transactions" ? { panel: page } : {},
      });
    } else {
      void navigate({ search: { panel: writePanel({ page, cycle: to }) } });
    }
  };

  const tabs = <Tabs thread={key} view={view} />;
  const phoneTabs = wide ? null : tabs;
  const items = thread?.items.length ?? 0;
  // On a phone, a link to an item opens the chat. One that names a page too shows the page.
  const chatOpen = search.chat === "open" || (search.item !== undefined && !search.panel);
  // On a wide screen, a link to an item shows the chat even if it was hidden.
  const chatShown = wide && (chatChosen || search.item !== undefined);
  const threadsShown = wide && threadsOpen;
  const toggleChat = () => {
    setChatChosen(!chatShown);
    if (chatShown && search.item !== undefined) {
      void navigate({ search: ({ panel }) => (panel ? { panel } : {}), replace: true });
    }
  };
  return (
    <>
      <TopBar
        start={
          wide && (
            <ColumnToggle
              name="Threads"
              open={threadsShown}
              onToggle={() => setThreadsOpen(!threadsShown)}
            >
              <PanelLeft className="size-5" aria-hidden />
            </ColumnToggle>
          )
        }
      >
        {wide && tabs}
        <CyclePicker
          data={data}
          cycles={cycles}
          page={view?.page ?? null}
          listed={!threadsShown}
          onStep={step}
        />
        {wide && (
          <ColumnToggle name="Chat" open={chatShown} onToggle={toggleChat}>
            <PanelRight className="size-5" aria-hidden />
          </ColumnToggle>
        )}
      </TopBar>
      <div
        className={cn(
          "flex-1 lg:grid lg:min-h-0",
          threadsShown && chatShown && "lg:grid-cols-[12.5rem_minmax(0,1fr)_24rem]",
          threadsShown && !chatShown && "lg:grid-cols-[12.5rem_minmax(0,1fr)]",
          !threadsShown && chatShown && "lg:grid-cols-[minmax(0,1fr)_24rem]",
        )}
      >
        {threadsShown && (
          <Threads cycles={known} failed={threads.isError} thread={key} page={view?.page ?? null} />
        )}
        <main
          ref={main}
          className="px-4 pt-5 pb-10 lg:min-h-0 lg:overflow-y-auto lg:px-10 lg:pt-7 [&>*]:mx-auto [&>*]:max-w-4xl"
        >
          {missing ? (
            <div className="@container space-y-4">
              <h1 className="headline">This page can't be opened</h1>
              <Failed error={error} retry={() => void refetch()} />
            </div>
          ) : key === "current" ? (
            <Loading label="Opening this cycle" />
          ) : !view ? (
            <Setup budgeted={known && known.length > 0} tabs={phoneTabs} />
          ) : view.page === "overview" ? (
            <Overview cycle={cycle} tabs={phoneTabs} />
          ) : (
            <Transactions cycle={cycle} tabs={phoneTabs} />
          )}
        </main>
        {chatShown && (
          <aside id="chat" aria-label="Chat" className="min-h-0 overflow-y-auto bg-side px-6 py-7">
            {ready && (
              <>
                <ChatHeading cycle={thread?.cycle} />
                <Chat thread={key} linked={search.item} />
              </>
            )}
          </aside>
        )}
      </div>
      {!wide && ready && items > 0 && (
        <div className="sticky bottom-0 border-t border-line bg-side px-4 pt-2.5 pb-[max(0.625rem,env(safe-area-inset-bottom))]">
          <Button
            className="w-full"
            onClick={() =>
              void navigate({ search: (now) => ({ ...now, chat: "open" }), resetScroll: false })
            }
          >
            <MessageSquareText className="size-4" aria-hidden />
            Open the chat
          </Button>
        </div>
      )}
      {!wide && (
        <Sheet
          open={ready && items > 0 && chatOpen}
          // Closing adds no step, so Back does not open it again.
          onClose={() =>
            void navigate({
              search: ({ panel }) => (panel ? { panel } : {}),
              replace: true,
              resetScroll: false,
            })
          }
          title="Chat"
          description={thread?.cycle && period(thread.cycle.start, thread.cycle.end, true)}
        >
          <div className="px-5 pb-8">
            <Chat thread={key} linked={search.item} />
          </div>
        </Sheet>
      )}
    </>
  );
}

function ChatHeading({ cycle }: { cycle: { start: string; end: string } | null | undefined }) {
  return (
    <header className="mb-6">
      <h2 className="font-semibold">Chat</h2>
      <p className="text-sm text-soft">
        {cycle === undefined ? " " : cycle ? period(cycle.start, cycle.end, true) : "Setup"}
      </p>
    </header>
  );
}
