import { useQuery } from "@tanstack/react-query";
import { threadQuery } from "@/api/queries";
import { Failed, Loading } from "./notice";
import { ThreadItems } from "./thread-items";

/** What has been said in one thread. The box to type in comes with the chat itself. */
export function Chat({ thread, linked }: { thread: string; linked: string | undefined }) {
  const { data, error, refetch } = useQuery(threadQuery(thread));
  if (!data) {
    if (error) return <Failed error={error} retry={() => void refetch()} />;
    return <Loading label="Opening the chat" />;
  }
  if (data.items.length > 0) return <ThreadItems items={data.items} linked={linked} />;
  return (
    <p className="text-soft">
      {data.cycle
        ? "Nothing has been said about this cycle yet."
        : "Nothing has been said here yet."}
    </p>
  );
}
