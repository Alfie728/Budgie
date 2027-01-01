import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { reveal } from "./reveal";

beforeEach(() => void vi.useFakeTimers());
afterEach(() => void vi.useRealTimers());

it("shows one burst a word or two at a time, and says when it is all out", async () => {
  const shown: string[] = [];
  const words = reveal((next) => shown.push(next));
  const text = "You spent **$84.73** on eating out from 20 to 25 November 2026.";
  words.add(text);
  let done = false;
  void words.done().then(() => (done = true));
  await vi.advanceTimersByTimeAsync(60);
  expect(shown).toEqual(["You ", "spent "]);
  expect(done).toBe(false);
  await vi.advanceTimersByTimeAsync(1000);
  expect(shown.join("")).toBe(text);
  expect(done).toBe(true);
});

it("catches up with a long answer in about a second or two", async () => {
  const shown: string[] = [];
  reveal((next) => shown.push(next)).add("word ".repeat(400));
  await vi.advanceTimersByTimeAsync(2500);
  expect(shown.join("")).toHaveLength(2000);
});

it("never shows words that were cleared", async () => {
  const shown: string[] = [];
  const words = reveal((next) => shown.push(next));
  words.add("A first try that was wrong");
  words.clear();
  words.add("Second try, un");
  await vi.advanceTimersByTimeAsync(1000);
  expect(shown.join("")).toBe("Second try, ");
  // The end of a word waits for the rest of it, or for the end of the answer.
  words.add("finished");
  void words.done();
  await vi.advanceTimersByTimeAsync(1000);
  expect(shown.join("")).toBe("Second try, unfinished");
});
