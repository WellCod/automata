"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";
import { formatUsd } from "@/components/budget-section";
import { Button } from "@/components/ui/button";
import client from "@/lib/api/client";
import { apiErrorMessage } from "@/lib/api/errors";
import type { InstanceBudget } from "@/lib/api/instance";
import { cn } from "@/lib/utils";

const KEY = ["instance", "budget"];

const LEVELS: Record<NonNullable<InstanceBudget["level"]>, { label: string; bar: string }> = {
  ok: { label: "dentro do teto", bar: "bg-accent" },
  warning: { label: "perto do teto", bar: "bg-amber-500" },
  exceeded: { label: "teto estourado", bar: "bg-destructive" },
};

/** Teto mensal de custo da instância, com o gasto e a previsão do mês. */
export function InstanceBudgetSection() {
  const { data, isError } = useQuery({
    queryKey: KEY,
    queryFn: async () => {
      const result = await client.GET("/api/v1/instance/budget");
      if (!result.data) throw new Error("Falha ao carregar o teto de custo");
      return result.data;
    },
  });
  if (isError)
    return (
      <p role="alert" className="text-destructive text-sm">
        Não foi possível carregar o teto de custo.
      </p>
    );
  if (!data) return null;
  // o formulário remonta com o que a API salvou
  return <BudgetCard key={`${data.monthly_usd}-${data.hard_stop}`} data={data} />;
}

function BudgetCard({ data }: { data: InstanceBudget }) {
  const queryClient = useQueryClient();
  const [limit, setLimit] = useState(
    data.monthly_usd != null ? String(data.monthly_usd).replace(".", ",") : "",
  );
  const [hardStop, setHardStop] = useState(data.hard_stop);
  const save = useMutation({
    mutationFn: async () => {
      const typed = limit.trim().replace(",", ".");
      const monthlyUsd = typed ? Number(typed) : null;
      // sem isto, um texto virava null no JSON e apagava o teto
      if (monthlyUsd !== null && !Number.isFinite(monthlyUsd))
        throw new Error("Informe o teto só com números, por exemplo 250 ou 99,90.");
      const result = await client.PUT("/api/v1/instance/budget", {
        body: { monthly_usd: monthlyUsd, hard_stop: hardStop },
      });
      if (!result.data) throw new Error(apiErrorMessage(result.error, "Falha ao salvar o teto"));
      return result.data;
    },
    onSuccess: (saved) => {
      queryClient.setQueryData(KEY, saved);
      toast.success(saved.monthly_usd == null ? "Teto removido" : "Teto salvo");
    },
  });
  const width = Math.min(data.percent ?? 0, 100);
  const forecastExceeds = data.monthly_usd != null && data.forecast_usd > data.monthly_usd;

  return (
    <section
      aria-labelledby="instance-budget-title"
      className="border-border bg-card flex flex-col gap-3 rounded-lg border px-4 py-3"
    >
      <h2 id="instance-budget-title" className="text-sm font-semibold">
        Teto de custo do mês
      </h2>
      <dl className="grid grid-cols-2 gap-3 text-sm">
        <div>
          <dt className="text-muted-foreground text-xs">Gasto até agora</dt>
          <dd className="tabular-nums">
            {formatUsd(data.spent_usd)}
            {data.monthly_usd != null && ` de ${formatUsd(data.monthly_usd)}`}
            {data.level && (
              <span className="text-muted-foreground"> · {LEVELS[data.level].label}</span>
            )}
          </dd>
        </div>
        <div>
          <dt className="text-muted-foreground text-xs">Previsão para o mês</dt>
          <dd className={cn("tabular-nums", forecastExceeds && "text-destructive")}>
            {formatUsd(data.forecast_usd)}
            {forecastExceeds && " · passa do teto"}
          </dd>
        </div>
      </dl>
      {data.level && (
        <div
          className="bg-muted h-1.5 overflow-hidden rounded"
          role="meter"
          aria-label="Gasto sobre o teto"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={Math.round(width)}
        >
          <div className={cn("h-full", LEVELS[data.level].bar)} style={{ width: `${width}%` }} />
        </div>
      )}
      {!!data.models_without_price.length && (
        <p className="text-xs">
          Sem preço cadastrado para {data.models_without_price.join(", ")}.
          {data.hard_stop && data.monthly_usd != null
            ? " Com o bloqueio ligado, os agentes que usam esses modelos não atendem."
            : " O gasto exibido pode estar incompleto."}
        </p>
      )}
      <p className="text-muted-foreground text-xs">
        Soma o custo estimado de todos os agentes, com testes e chamadas auxiliares; a indexação das
        bases fica fora. A previsão repete a média dos últimos 7 dias (
        {formatUsd(data.daily_average_usd)} por dia) até o fim do mês. Avisos em 80% e em 100% saem
        pelos destinos da página Alertas que recebem eventos de orçamento.
      </p>
      <form
        className="flex flex-wrap items-center gap-3 text-sm"
        onSubmit={(event) => {
          event.preventDefault();
          save.mutate();
        }}
      >
        <label className="flex items-center gap-2">
          Teto em US$
          <input
            inputMode="decimal"
            value={limit}
            onChange={(event) => setLimit(event.target.value)}
            placeholder="sem teto"
            className="border-border bg-input text-foreground focus-visible:ring-ring h-9 w-28 rounded-md border px-3 text-sm outline-none focus-visible:ring-2"
          />
        </label>
        <label className="flex items-center gap-2">
          <input
            type="checkbox"
            checked={hardStop}
            onChange={(event) => setHardStop(event.target.checked)}
          />
          Barrar runs ao estourar
        </label>
        <Button size="sm" variant="strong" type="submit" disabled={save.isPending}>
          {save.isPending ? "Salvando…" : "Salvar teto"}
        </Button>
      </form>
      {hardStop && (
        <p className="text-xs">
          O bloqueio vale para todos os agentes, times, workflows e canais: estourado o teto, nenhum
          run novo começa até o mês virar ou o teto subir.
        </p>
      )}
      {save.error && (
        <p role="alert" className="text-destructive text-xs">
          {save.error.message}
        </p>
      )}
    </section>
  );
}
