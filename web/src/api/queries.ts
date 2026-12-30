import { keepPreviousData, queryOptions, useMutation, useQueryClient } from "@tanstack/react-query";
import { client, unwrap } from "./client";

export const threadsQuery = queryOptions({
  queryKey: ["threads"],
  queryFn: async () => unwrap(await client.GET("/api/threads")),
});

export const threadQuery = (key: string) =>
  queryOptions({
    queryKey: ["thread", key],
    queryFn: async () =>
      unwrap(await client.GET("/api/threads/{key}", { params: { path: { key } } })),
  });

export const overviewQuery = (cycle: string) =>
  queryOptions({
    queryKey: ["panel", "overview", cycle],
    queryFn: async () =>
      unwrap(await client.GET("/api/panel/overview/{cycle}", { params: { path: { cycle } } })),
    placeholderData: keepPreviousData,
  });

export const transactionsQuery = (cycle: string) =>
  queryOptions({
    queryKey: ["panel", "transactions", cycle],
    queryFn: async () =>
      unwrap(await client.GET("/api/panel/transactions/{cycle}", { params: { path: { cycle } } })),
    placeholderData: keepPreviousData,
  });

export interface CategoryEdit {
  scope: "transaction" | "merchant";
  id: number;
  category: string;
}

/** Saves a category, then refetches the panel so its figures match. */
export function useChangeCategory() {
  const queries = useQueryClient();
  return useMutation({
    mutationFn: async ({ scope, id, category }: CategoryEdit) => {
      const body = { category };
      unwrap(
        scope === "transaction"
          ? await client.PATCH("/api/transactions/{transaction_id}/category", {
              params: { path: { transaction_id: id } },
              body,
            })
          : await client.PATCH("/api/merchants/{merchant_id}/category", {
              params: { path: { merchant_id: id } },
              body,
            }),
      );
    },
    onSuccess: () => queries.invalidateQueries({ queryKey: ["panel"] }),
  });
}
