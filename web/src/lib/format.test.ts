import { describe, expect, it } from "vitest";
import { addDays, daysBetween, money, period } from "./format";
import { readPanel, writePanel } from "./panel";

describe("money", () => {
  it("shows cents exactly, with a true minus sign", () => {
    expect(money(123450)).toBe("$1,234.50");
    expect(money(-5)).toBe("−$0.05");
    expect(money(0)).toBe("$0.00");
  });
});

describe("dates", () => {
  it("shows a period's own last day, not the day after it", () => {
    expect(period("2026-11-20", "2026-12-04")).toBe("20 Nov – 3 Dec");
    expect(period("2026-12-25", "2027-01-08", true)).toBe("25 Dec – 7 Jan 2027");
  });
  it("counts days across the end of daylight saving", () => {
    expect(addDays("2026-04-04", 2)).toBe("2026-04-06");
    expect(daysBetween("2026-03-30", "2026-04-13")).toHaveLength(14);
  });
});

describe("the panel part of a link", () => {
  it("reads back what it wrote", () => {
    for (const view of [
      { page: "overview", cycle: null },
      { page: "transactions", cycle: "2026-11-06" },
    ] as const) {
      expect(readPanel(writePanel(view))).toEqual(view);
    }
  });
  it("ignores a page that does not exist and a date that is not one", () => {
    expect(readPanel("habit:food-delivery")).toBeNull();
    expect(readPanel(undefined)).toBeNull();
    expect(readPanel("overview:soon")).toEqual({ page: "overview", cycle: null });
  });
});
