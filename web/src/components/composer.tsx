import { Textarea } from "@ui-sdk/react/textarea";
import { ArrowUp } from "lucide-react";
import type { ReactNode } from "react";
import { useTouch } from "@/lib/utils";
import { Button } from "./ui/button";

/** The most the server takes in one question. */
const LONGEST = 2000;

/** The box to type a question in. It stays at the foot of the chat. */
export function Composer({
  draft,
  onWrite,
  onSend,
  busy,
  children,
}: {
  draft: string;
  onWrite: (draft: string) => void;
  onSend: (text: string) => void;
  busy: boolean;
  children?: ReactNode;
}) {
  const touch = useTouch();
  const ready = !busy && draft.trim() !== "";
  const send = () => {
    if (ready) onSend(draft.trim());
  };
  return (
    <form
      className="space-y-2"
      onSubmit={(event) => {
        event.preventDefault();
        send();
      }}
    >
      {children}
      <div className="flex items-end gap-2 rounded-xs border border-edge bg-card p-1 focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-ink">
        <Textarea
          id="question"
          aria-label="Ask about your money"
          placeholder="Ask about your money"
          value={draft}
          onValueChange={onWrite}
          onSubmit={send}
          // A phone's keyboard has no Shift+Enter, so there Enter starts a new line.
          {...(touch ? {} : { submitShortcut: "enter" as const })}
          autoResize
          rows={1}
          maxLength={LONGEST}
          className="max-h-40 min-h-10 min-w-0 flex-1 resize-none bg-transparent px-2.5 py-2 text-base outline-none placeholder:text-soft pointer-coarse:min-h-11"
        />
        <Button type="submit" variant="quiet" size="icon" aria-label="Send" disabled={!ready}>
          <ArrowUp className="size-5" aria-hidden />
        </Button>
      </div>
      {draft.length >= LONGEST && (
        <p className="text-sm text-soft">That is the longest question Budgie can take.</p>
      )}
    </form>
  );
}
