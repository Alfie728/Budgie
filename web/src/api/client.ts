import createClient from "openapi-fetch";
import type { components, paths } from "./types";

type Schemas = components["schemas"];
export type Sidebar = Schemas["Sidebar"];
export type ThreadView = Schemas["ThreadView"];
export type ThreadItem = Schemas["ThreadItem"];
export type Answer = Schemas["Answer"];
export type Step = Schemas["Step"];
export type BudgetOverview = Schemas["BudgetOverview"];
export type SpendingOverview = Schemas["SpendingOverview"];
export type NoDataOverview = Schemas["NoDataOverview"];
export type Overview = BudgetOverview | SpendingOverview | NoDataOverview;
export type PanelPeriod = Transactions | Overview;
export type Transactions = Schemas["Transactions"];
export type TransactionRow = Schemas["TransactionRow"];
export type CategoryChoice = Schemas["CategoryChoice"];
export type StreamEvent = Schemas["StreamEvent"];

export const client = createClient<paths>({
  baseUrl: window.location.origin,
  // Looked up on each call, so a test can stand in for the network.
  fetch: (request) => globalThis.fetch(request),
});

/** A reply the server refused. The message is written for the person using the app. */
export class ApiError extends Error {
  readonly status: number;
  constructor(status: number, detail: unknown) {
    super(typeof detail === "string" ? detail : "Something went wrong. Try again.");
    this.status = status;
  }
}

export function unwrap<T>(result: { data?: T; error?: unknown; response: Response }): T {
  if (!result.response.ok) {
    const detail = (result.error as { detail?: unknown } | undefined)?.detail;
    throw new ApiError(result.response.status, detail);
  }
  return result.data as T;
}
