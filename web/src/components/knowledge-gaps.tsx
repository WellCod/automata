"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import client from "@/lib/api/client";
import { apiErrorMessage } from "@/lib/api/errors";

const PERIODS = [7, 30, 90] as const;
const when = (iso: string) => new Date(iso).toLocaleDateString("pt-BR");
const plural = (count: number, one: string, many: string) =>
  `${count.toLocaleString("pt-BR")} ${count === 1 ? one : many}`;

/** Perguntas que a base não respondeu (ADR-0054), para o curador saber o que falta. */
export function KnowledgeGaps({ baseId }: { baseId: string }) {
  const queryClient = useQueryClient();
  const periodId = useId();
  const [days, setDays] = useState<number>(30);
  const gaps = useQuery({
    queryKey: ["knowledge-gaps", baseId, days],
    queryFn: async ({ signal }) => {
      const result = await client.GET("/api/v1/knowledge-bases/{base_id}/gaps", {
        params: { path: { base_id: baseId }, query: { days } },
        signal,
      });
      if (!result.data) throw new Error("Falha ao carregar as perguntas sem resposta");
      return result.data;
    },
  });
  const dismiss = useMutation({
    mutationFn: async (groupKey: string) => {
      const result = await client.DELETE("/api/v1/knowledge-bases/{base_id}/gaps/{group_key}", {
        params: { path: { base_id: baseId, group_key: groupKey } },
      });
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao tirar da lista"));
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["knowledge-gaps", baseId] }),
    onError: (error) => toast.error(error.message),
  });

  return (
    <section aria-label="Perguntas sem resposta" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <p className="text-muted-foreground max-w-2xl text-[13px]">
          Buscas dos agentes em que nenhum trecho tratava da pergunta, com as parecidas juntas e sem
          dados pessoais. É uma estimativa: confira na busca de teste antes de escrever o documento.
        </p>
        <label htmlFor={periodId} className="flex flex-col gap-1 text-[13px]">
          Período
          <select
            id={periodId}
            value={days}
            onChange={(event) => setDays(Number(event.target.value))}
            className="border-border text-foreground rounded border bg-[var(--input)] px-2 py-1"
          >
            {PERIODS.map((period) => (
              <option key={period} value={period}>
                {period} dias
              </option>
            ))}
          </select>
        </label>
      </div>
      {gaps.isPending && <p className="text-muted-foreground text-[13px]">Carregando…</p>}
      {gaps.isError && (
        <p role="alert" className="text-destructive text-[13px]">
          {gaps.error.message}
        </p>
      )}
      {gaps.data?.length === 0 && (
        <p className="text-muted-foreground text-[13px]">
          Nenhuma pergunta ficou sem resposta no período.
        </p>
      )}
      {!!gaps.data?.length && (
        <ul className="border-border divide-border divide-y rounded border">
          {gaps.data.map((gap) => (
            <li
              key={gap.group_key}
              className="flex flex-wrap items-center justify-between gap-2 px-3 py-2"
            >
              <div className="min-w-0">
                <p className="text-foreground text-[13px] wrap-break-word">{gap.question}</p>
                <p className="text-muted-foreground text-xs">
                  {plural(gap.conversations, "conversa", "conversas")} ·{" "}
                  {plural(gap.times, "busca", "buscas")} · última em {when(gap.last_seen_at)}
                </p>
              </div>
              <Button
                size="xs"
                variant="muted"
                disabled={dismiss.isPending}
                aria-label={`Tirar da lista: ${gap.question}`}
                onClick={() => dismiss.mutate(gap.group_key)}
              >
                Tirar da lista
              </Button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
