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
        "rounded-lg px-4 py-3 text-sm",
        tone === "warn" ? "bg-warn text-ink" : "bg-perch text-ink",
      )}
    >
      <h3 className="font-semibold">{title}</h3>
      {children && <div className="mt-1 text-ink/80">{children}</div>}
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
      <div className="h-32 animate-pulse rounded-lg bg-perch" />
      <div className="h-4 w-2/3 animate-pulse rounded bg-perch" />
      <div className="h-4 w-1/2 animate-pulse rounded bg-perch" />
    </div>
  );
}
