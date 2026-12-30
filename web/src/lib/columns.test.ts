import { expect, it } from "vitest";
import { fitColumns, readWidths, saveWidths } from "./columns";

const both = { threads: true, chat: true };

it("keeps the chosen widths when there is room for them", () => {
  const { widths, limits } = fitColumns({ threads: 15, chat: 30 }, both, 90);
  expect(widths).toEqual({ threads: 15, chat: 30 });
  // Neither can be dragged so wide that it pushes the other.
  expect(limits.threads.max).toBe(20);
  expect(limits.chat.max).toBe(40);
  expect(fitColumns({ threads: 15, chat: 30 }, both, 80).limits.chat.max).toBe(35);
});

it("takes room from the chat, then the threads, before the money", () => {
  expect(fitColumns({ threads: 12.5, chat: 24 }, both, 64).widths).toEqual({
    threads: 12.5,
    chat: 21.5,
  });
  expect(fitColumns({ threads: 20, chat: 40 }, both, 64).widths).toEqual({ threads: 16, chat: 18 });
});

it("gives a hidden column no width", () => {
  const { widths } = fitColumns({ threads: 15, chat: 30 }, { threads: false, chat: false }, 90);
  expect(widths).toEqual({ threads: 0, chat: 0 });
});

it("remembers the widths, and starts again from anything it cannot read", () => {
  saveWidths({ threads: 14, chat: 33 });
  expect(readWidths()).toEqual({ threads: 14, chat: 33 });
  for (const broken of ["{", "null", '{"threads":"wide"}']) {
    localStorage.setItem("budgie:widths", broken);
    expect(readWidths()).toEqual({ threads: 12.5, chat: 24 });
  }
});
