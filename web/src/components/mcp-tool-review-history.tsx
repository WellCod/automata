"use client";

import { useInfiniteQuery } from "@tanstack/react-query";
import { useState } from "react";
import { McpContractDiff } from "@/components/mcp-contract-diff";
import { Button } from "@/components/ui/button";
import client from "@/lib/api/client";
import { mcpToolHistoryKey } from "@/lib/api/mcp-servers";
import type { components } from "@/lib/api/schema.d.ts";
import { useMe } from "@/lib/api/users";

type Review = components["schemas"]["McpToolReviewRecord"];

function ApprovedReview({ review }: { review: Review }) {
  const [open, setOpen] = useState(false);
  const approver =
    review.approver_email ||
    (review.approved_by === "panel" ? "Painel sem usuário identificado" : review.approved_by);

  return (
    <li>
      <details
        className="border-border bg-background rounded border p-3"
        onToggle={(event) => setOpen(event.currentTarget.open)}
      >
        <summary className="text-foreground cursor-pointer text-sm">
          <code className="font-medium wrap-anywhere">{review.after.name}</code>
          <span className="text-muted-foreground mt-1 block pl-4 text-xs wrap-anywhere">
            {approver} ·{" "}
            <time dateTime={review.approved_at}>
              {new Date(review.approved_at).toLocaleString("pt-BR", {
                dateStyle: "short",
                timeStyle: "medium",
              })}
            </time>
          </span>
        </summary>
        {open && (
          <div className="mt-3">
            <McpContractDiff approved={review.before} observed={review.after} />
          </div>
        )}
      </details>
    </li>
  );
}

export function McpToolReviewHistory({ serverId }: { serverId: string }) {
  const { data: me } = useMe();
  const [open, setOpen] = useState(false);
  const query = useInfiniteQuery({
    queryKey: mcpToolHistoryKey(serverId),
    initialPageParam: undefined as string | undefined,
    enabled: open && me?.role === "owner",
    queryFn: async ({ pageParam }) => {
      const result = await client.GET("/api/v1/mcp-servers/{server_id}/tool-review-history", {
        params: { path: { server_id: serverId }, query: { cursor: pageParam } },
      });
      if (!result.data) throw new Error("Não foi possível carregar o histórico.");
      return result.data;
    },
    getNextPageParam: (lastPage) => lastPage.next_cursor ?? undefined,
  });
  if (me?.role !== "owner") return null;

  const reviews = query.data?.pages.flatMap((page) => page.items) ?? [];
  return (
    <details onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary className="text-muted-foreground hover:text-foreground cursor-pointer text-[13px]">
        Histórico de revisões aprovadas
      </summary>
      {open && (
        <div className="mt-2 space-y-2">
          {query.isPending && <p className="text-muted-foreground text-xs">Carregando…</p>}
          {query.isError && (
            <div className="flex flex-wrap items-center gap-2">
              <p className="text-destructive text-xs" role="alert">
                {query.error.message}
              </p>
              <Button variant="muted" onClick={() => void query.refetch()}>
                Tentar novamente
              </Button>
            </div>
          )}
          {query.isSuccess && reviews.length === 0 && (
            <p className="text-muted-foreground text-xs">Nenhuma revisão aprovada registrada.</p>
          )}
          {reviews.length > 0 && (
            <ul className="space-y-2">
              {reviews.map((review) => (
                <ApprovedReview key={review.id} review={review} />
              ))}
            </ul>
          )}
          {query.hasNextPage && (
            <Button
              variant="muted"
              onClick={() => void query.fetchNextPage()}
              disabled={query.isFetchingNextPage}
            >
              {query.isFetchingNextPage ? "Carregando…" : "Carregar mais"}
            </Button>
          )}
        </div>
      )}
    </details>
  );
}
