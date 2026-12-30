import { clsx, type ClassValue } from "clsx";
import { useState, useSyncExternalStore } from "react";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}

// In rem, so a reader with larger text gets the one-column page before the columns get cramped.
const WIDE = "(min-width: 64rem)";

/** Whether the chat sits beside the money, or slides over it as a sheet. */
export function useWide(): boolean {
  return useMedia(WIDE);
}

/** Whether a finger is the main way to point, so typing is on the screen's own keyboard. */
export function useTouch(): boolean {
  return useMedia("(pointer: coarse)");
}

function useMedia(media: string): boolean {
  return useSyncExternalStore(
    (changed) => {
      const query = window.matchMedia(media);
      query.addEventListener("change", changed);
      return () => query.removeEventListener("change", changed);
    },
    () => window.matchMedia(media).matches,
  );
}

/** The window's width in rem. */
export function useRoom(): number {
  return useSyncExternalStore(
    (changed) => {
      window.addEventListener("resize", changed);
      return () => window.removeEventListener("resize", changed);
    },
    () =>
      window.innerWidth / (parseFloat(getComputedStyle(document.documentElement).fontSize) || 16),
  );
}

/** Whether a side column is open. The browser remembers a choice. Until there is one, `fits` decides. */
export function useColumn(name: "threads" | "chat", fits: string) {
  const roomy = useMedia(fits);
  const key = `budgie:${name}`;
  const [chosen, setChosen] = useState(() => localStorage.getItem(key));
  const choose = (open: boolean) => {
    const value = open ? "open" : "closed";
    localStorage.setItem(key, value);
    setChosen(value);
  };
  return [chosen ? chosen === "open" : roomy, choose] as const;
}
