import { X } from "lucide-react";
import { Dialog } from "radix-ui";
import type { ReactNode } from "react";
import { cn } from "@/lib/utils";
import { Button } from "./button";

const SIDES = {
  left: "bg-perch inset-y-0 left-0 w-72 max-w-[85vw] data-[state=open]:slide-in-from-left data-[state=closed]:slide-out-to-left",
  bottom:
    "inset-x-0 bottom-0 max-h-[92dvh] rounded-t-2xl data-[state=open]:slide-in-from-bottom data-[state=closed]:slide-out-to-bottom",
  // A sheet on a phone, and a box in the middle of a wide screen.
  center:
    "inset-x-0 bottom-0 max-h-[85dvh] rounded-t-2xl data-[state=open]:slide-in-from-bottom data-[state=closed]:slide-out-to-bottom sm:inset-auto sm:top-1/2 sm:left-1/2 sm:w-[28rem] sm:-translate-1/2 sm:rounded-xl sm:data-[state=open]:slide-in-from-bottom-4",
};

/** A drawer, a slide-up sheet or a dialog: one component, three places to appear from. */
export function Sheet({
  open,
  onClose,
  side,
  title,
  description,
  hideTitle = false,
  children,
}: {
  open: boolean;
  onClose: () => void;
  side: keyof typeof SIDES;
  title: string;
  description?: ReactNode;
  hideTitle?: boolean;
  children: ReactNode;
}) {
  return (
    <Dialog.Root open={open} onOpenChange={(next) => !next && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-ink/40 data-[state=closed]:animate-out data-[state=closed]:fade-out data-[state=open]:animate-in data-[state=open]:fade-in" />
        <Dialog.Content
          {...(description ? {} : { "aria-describedby": undefined })}
          className={cn(
            "fixed z-50 flex flex-col bg-white pb-[env(safe-area-inset-bottom)] shadow-2xl duration-200 outline-none data-[state=closed]:animate-out data-[state=open]:animate-in",
            SIDES[side],
          )}
        >
          <div
            className={cn("flex items-start gap-3 px-4 pt-3", hideTitle ? "z-10 -mb-9" : "pb-2")}
          >
            <div className="min-w-0 flex-1 pt-1.5">
              <Dialog.Title className={hideTitle ? "sr-only" : "text-lg font-semibold break-words"}>
                {title}
              </Dialog.Title>
              {description && (
                <Dialog.Description className="text-sm text-soft">{description}</Dialog.Description>
              )}
            </div>
            <Dialog.Close asChild>
              <Button variant="quiet" size="icon" aria-label="Close" className="-mr-2">
                <X className="size-5" aria-hidden />
              </Button>
            </Dialog.Close>
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain">{children}</div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
