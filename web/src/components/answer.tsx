import { Link } from "@tanstack/react-router";
import { Collapsible, CollapsiblePanel, CollapsibleTrigger } from "@ui-sdk/react/collapsible";
import { ChevronDown } from "lucide-react";
import type { ReactNode } from "react";
import Markdown, { type Components } from "react-markdown";
import type { Answer as Saved, Step } from "@/api/client";
import { unchecked } from "@/lib/thread";

const ELEMENTS = ["p", "strong", "em", "ul", "ol", "li", "a", "code", "br"];

/**
 * Only links to a thread of this app work. A shop's name or a memo is other people's text, so an
 * answer never gets to load a picture or lead to another site.
 */
function AppLink({ href, children }: { href?: string | undefined; children?: ReactNode }) {
  const key = /^\/t\/([\w-]+)$/.exec(href ?? "")?.[1];
  if (!key) return <>{children}</>;
  return (
    <Link to="/t/$key" params={{ key }} search={{}} className="underline underline-offset-4">
      {children}
    </Link>
  );
}

const COMPONENTS: Components = {
  a: ({ href, children }) => <AppLink href={href}>{children}</AppLink>,
  ul: ({ children }) => <ul className="list-disc space-y-1 pl-5">{children}</ul>,
  ol: ({ children }) => <ol className="list-decimal space-y-1 pl-5">{children}</ol>,
};

export function Words({ children }: { children: string }) {
  return (
    <div className="max-w-[65ch] space-y-3 wrap-anywhere">
      <Markdown allowedElements={ELEMENTS} unwrapDisallowed components={COMPONENTS}>
        {children}
      </Markdown>
    </div>
  );
}

export function Answer({ content: { text, outcome, steps } }: { content: Saved }) {
  const missed = outcome === "answered" ? unchecked(steps) : [];
  return (
    <div className="space-y-2">
      <Words>{text}</Words>
      {missed.map((line) => (
        <p key={line} className="text-sm text-soft">
          {line}
        </p>
      ))}
      <Working steps={steps} open={outcome === "withheld" || outcome === "stopped"} />
    </div>
  );
}

/** The lookups behind an answer, in words the server wrote. */
function Working({ steps, open }: { steps: readonly Step[]; open: boolean }) {
  const lines = steps.map((step) => step.words).filter(Boolean);
  if (lines.length === 0) return null;
  return (
    <Collapsible defaultOpen={open} className="text-sm">
      <CollapsibleTrigger className="group flex min-h-8 scroll-mb-44 items-center gap-1 text-soft underline underline-offset-4 pointer-coarse:min-h-11">
        How I worked this out
        <ChevronDown
          className="size-4 transition-transform group-aria-expanded:rotate-180"
          aria-hidden
        />
      </CollapsibleTrigger>
      <CollapsiblePanel>
        <ul className="mt-1 list-disc space-y-1 pl-5 wrap-anywhere">
          {lines.map((line, index) => (
            <li key={index}>{line}</li>
          ))}
        </ul>
      </CollapsiblePanel>
    </Collapsible>
  );
}
