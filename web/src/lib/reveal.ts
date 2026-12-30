const TICK_MS = 30;

/**
 * Shows an answer a few words at a time, at an even pace.
 *
 * Claude can send a short answer in one or two bursts, which would land on the screen all at
 * once. The more there is waiting, the faster it goes, so it is never far behind.
 */
export function reveal(show: (words: string) => void) {
  let waiting = "";
  let timer: ReturnType<typeof setTimeout> | undefined;
  let finished: (() => void) | undefined;
  let ending = false;

  function tick() {
    timer = undefined;
    if (!waiting) return finished?.();
    // Whole words, so a figure or a word in bold appears in one piece.
    const least = Math.min(waiting.length, Math.max(3, Math.ceil(waiting.length / 20)));
    const space = waiting.slice(least - 1).search(/\s/);
    if (space < 0 && !ending && !still()) return; // The rest of this word is on its way.
    const end = still() || space < 0 ? waiting.length : least + space;
    show(waiting.slice(0, end));
    waiting = waiting.slice(end);
    if (waiting) timer = setTimeout(tick, TICK_MS);
    else finished?.();
  }

  return {
    add(words: string) {
      waiting += words;
      if (waiting) timer ??= setTimeout(tick, TICK_MS);
    },
    /** Drops what has not been shown, when a new try replaces it. */
    clear() {
      waiting = "";
    },
    /** Waits until everything added so far has been shown. */
    async done() {
      if (!waiting) return;
      ending = true;
      timer ??= setTimeout(tick, TICK_MS);
      await new Promise<void>((resolve) => (finished = resolve));
    },
  };
}

/** No pacing for someone who asked for less motion, or in a tab nobody is looking at. */
const still = () =>
  document.hidden || window.matchMedia("(prefers-reduced-motion: reduce)").matches;
