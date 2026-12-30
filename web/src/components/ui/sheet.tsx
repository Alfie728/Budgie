import {
  Dialog,
  DialogBackdrop,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogTitle,
} from "@ui-sdk/react/dialog";
import { X } from "lucide-react";
import type { ReactNode } from "react";
import { Button } from "./button";

/** A box in the middle of the page. On a small touch screen it slides up from the bottom. */
export function Sheet({
  open,
  onClose,
  title,
  description,
  children,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: ReactNode;
  children: ReactNode;
}) {
  return (
    <Dialog open={open} onOpenChange={(next) => !next && onClose()} presentation="auto">
      <DialogBackdrop className="fixed inset-0 bg-black/60 transition-opacity duration-150 data-ending-style:opacity-0 data-starting-style:opacity-0" />
      <DialogContent className="dialog flex flex-col rounded-xs bg-card pb-[env(safe-area-inset-bottom)] text-ink shadow-2xl outline-none">
        <div className="flex items-start gap-3 px-5 pt-4 pb-3">
          <div className="min-w-0 flex-1 pt-1">
            <DialogTitle className="text-xl leading-tight font-bold wrap-anywhere">
              {title}
            </DialogTitle>
            {description && (
              <DialogDescription className="mt-0.5 text-sm text-soft">
                {description}
              </DialogDescription>
            )}
          </div>
          <DialogClose
            render={<Button variant="quiet" size="icon" className="-mr-2" />}
            aria-label="Close"
          >
            <X className="size-5" aria-hidden />
          </DialogClose>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain">{children}</div>
      </DialogContent>
    </Dialog>
  );
}
