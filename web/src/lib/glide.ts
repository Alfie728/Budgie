import { useLayoutEffect, useRef, type RefObject } from "react";

/**
 * Something in a row jumps when a button beside it comes or goes. This starts it from where it was,
 * and slides it to its new place in time with the columns. `edge` is the end of the row it keeps to.
 */
export function useGlide(ref: RefObject<HTMLElement | null>, edge: "left" | "right"): void {
  const last = useRef<number | null>(null);
  useLayoutEffect(() => {
    const el = ref.current;
    const row = el?.offsetParent;
    if (!el || !row) return;
    const place =
      edge === "left" ? el.offsetLeft : el.offsetLeft + el.offsetWidth - row.clientWidth;
    const jump = last.current === null ? 0 : last.current - place;
    last.current = place;
    if (Math.abs(jump) < 1 || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const style = getComputedStyle(el);
    // Part of an earlier slide may still be to go.
    const left = parseFloat(style.translate) || 0;
    for (const slide of el.getAnimations()) slide.cancel();
    el.animate([{ translate: `${jump + left}px` }, { translate: "0px" }], {
      duration: parseFloat(style.getPropertyValue("--slide-ms")),
      easing: style.getPropertyValue("--slide-ease"),
    });
  });
}
