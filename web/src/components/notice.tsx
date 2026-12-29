import { TriangleAlert } from "lucide-react";
import type { ReactNode } from "react";
import { ApiError } from "@/api/client";
import { cn } from "@/lib/utils";
import { Button } from "./ui/button";

/** Something the reader has to know before trusting the figures beside it. */
export function Notice({
  tone = "plain",
  title,
  children,
}: {
  tone?: "plain" | "warn";
  title: string;
  children?: ReactNode;
}) {
  return (
    <section
      className={cn(
        "flex max-w-3xl gap-3 rounded-xs border-2 px-4 py-3 text-[0.9375rem]",
        tone === "warn" ? "border-over" : "border-edge",
      )}
    >
      {tone === "warn" && <TriangleAlert className="mt-px size-5 shrink-0 text-over" aria-hidden />}
      <div className="min-w-0">
        <h2 className="font-semibold">{title}</h2>
        {children && <div className="mt-1 space-y-1 text-soft">{children}</div>}
      </div>
    </section>
  );
}

export function Failed({ error, retry }: { error: Error; retry: () => void }) {
  const known = error instanceof ApiError;
  return (
    <div role="alert" className="flex flex-col items-start gap-3">
      <p>{known ? error.message : "Budgie's server did not answer. Check that it is running."}</p>
      {!(known && error.status === 404) && <Button onClick={retry}>Try again</Button>}
    </div>
  );
}

export function Loading({ label }: { label: string }) {
  return (
    <div role="status" className="space-y-3">
      <span className="sr-only">{label}</span>
      <div className="h-24 max-w-md animate-pulse rounded-xs bg-pick" />
      <div className="h-4 w-2/3 animate-pulse rounded-xs bg-pick" />
      <div className="h-4 w-1/2 animate-pulse rounded-xs bg-pick" />
    </div>
  );
}
