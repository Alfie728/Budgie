import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

afterEach(() => {
  cleanup();
  screenSize.wide = true;
  localStorage.clear();
});

// jsdom has no layout, so tests run as a wide screen unless they say otherwise.
export const screenSize = { wide: true };
window.matchMedia = (query: string) =>
  ({
    matches: query.includes("min-width") && screenSize.wide,
    media: query,
    addEventListener: () => {},
    removeEventListener: () => {},
  }) as unknown as MediaQueryList;
Element.prototype.scrollIntoView = () => {};

// jsdom has no top layer, animations or observers, which UI SDK's menus and dialogs use.
// Turns UI SDK's development warnings into failures.
Object.assign(globalThis, { __UI_SDK_STRICT__: true });
HTMLElement.prototype.showPopover = () => {};
HTMLElement.prototype.hidePopover = () => {};
Element.prototype.getAnimations = () => [];
Element.prototype.checkVisibility = () => true;
document.elementFromPoint = () => null;
document.elementsFromPoint = () => [];
class Observer {
  observe() {}
  unobserve() {}
  disconnect() {}
  takeRecords() {
    return [];
  }
}
globalThis.ResizeObserver ??= Observer;
globalThis.IntersectionObserver ??= Observer as unknown as typeof IntersectionObserver;
document.head.append(
  Object.assign(document.createElement("style"), {
    textContent: "[popover] { display: block !important }",
  }),
);
window.scrollTo = () => {};
