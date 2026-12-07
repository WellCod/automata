"use client";

import { useQuery } from "@tanstack/react-query";
import client from "@/lib/api/client";
import type { components } from "@/lib/api/schema.d.ts";
import { formatUsd, useInstance } from "@/lib/instance";

type RollupItem = components["schemas"]["RollupItem"];

interface Props {
  agentId: string;
}

// mês em UTC, como a API grava o período; o mês local do navegador errava na virada
function currentPeriod(): string {
  const now = new Date();
  const year = now.getUTCFullYear();
  const month = String(now.getUTCMonth() + 1).padStart(2, "0");
  return `${year}${month}`;
}

function formatTokens(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)} M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)} k`;
  return String(n);
}

export function CostPanel({ agentId }: Props) {
  const { brl_per_usd: brlPerUsd } = useInstance();
  const period = currentPeriod();

  const { data, isPending, isError } = useQuery<RollupItem | null>({
    queryKey: ["usage:rollup", agentId, period],
    queryFn: async () => {
      const result = await client.GET("/api/v1/usage/rollup", {
        params: { query: { agent_id: agentId, period } },
      });
      if (result.error) throw new Error("Falha ao carregar uso");
      return result.data?.[0] ?? null;
    },
  });

  return (
    <div className="flex flex-col gap-3">
      <h2 className="text-foreground text-[13px] font-medium">
        Uso · {period.slice(0, 4)}/{period.slice(4)}
      </h2>

      {isPending && <p className="text-muted-foreground text-[13px]">Carregando…</p>}
      {isError && <p className="text-destructive text-[13px]">Erro ao carregar uso.</p>}

      {!isPending && !isError && (
        <dl className="grid grid-cols-3 gap-2">
          <div className="border-border bg-card flex flex-col gap-1 rounded border px-3 py-2">
            <dt className="text-label text-[11px] font-medium">Execuções</dt>
            <dd className="text-foreground text-[13px] font-medium">{data?.run_count ?? 0}</dd>
          </div>
          <div className="border-border bg-card flex flex-col gap-1 rounded border px-3 py-2">
            <dt className="text-label text-[11px] font-medium">Tokens</dt>
            <dd className="text-foreground text-[13px] font-medium">
              {formatTokens(data?.total_tokens ?? 0)}
            </dd>
          </div>
          <div className="border-border bg-card flex flex-col gap-1 rounded border px-3 py-2">
            <dt className="text-label text-[11px] font-medium">Custo</dt>
            <dd className="text-foreground text-[13px] font-medium">
              {formatUsd(data?.cost ?? null, brlPerUsd)}
            </dd>
          </div>
        </dl>
      )}
      {data && data.embedding_tokens > 0 && (
        <p className="text-muted-foreground text-[11px]">
          Buscas em bases de conhecimento: {formatTokens(data.embedding_tokens)} tokens ·{" "}
          {formatUsd(data.embedding_cost ?? null, brlPerUsd)}
        </p>
      )}
    </div>
  );
}
