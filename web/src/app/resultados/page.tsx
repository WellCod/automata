"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import type { ReactNode } from "react";
import { DateSelector, ResourceSelector, usePeriodFilters } from "@/components/period-filters";
import { REASON_LABEL } from "@/components/run-feedback";
import { Button, buttonVariants } from "@/components/ui/button";
import { dateLabel, numberLabel, rateLabel, resourceKinds } from "@/lib/analytics-format";
import client from "@/lib/api/client";
import type { components } from "@/lib/api/schema.d.ts";
import { formatUsd, useInstance } from "@/lib/instance";
import { resourceLink, setWorkspaceParam } from "@/lib/workspace-url";

type ResultItem = components["schemas"]["ResultItem"];

function Card({ label, value, hint }: { label: string; value: string; hint: ReactNode }) {
  return (
    <div className="border-border bg-card min-w-0 rounded-lg border p-3 sm:p-4">
      <dt className="text-muted-foreground text-sm">{label}</dt>
      <dd className="text-foreground mt-1 text-xl font-semibold wrap-break-word tabular-nums sm:text-2xl">
        {value}
      </dd>
      <dd className="text-muted-foreground mt-1 text-xs">{hint}</dd>
    </div>
  );
}

// com poucos casos a taxa engana: a API não a calcula, e a tela mostra a contagem
function share(rate: number | null, part: number, whole: number, minimum: number) {
  if (whole === 0) return { value: "—", few: false };
  const count = `${numberLabel(part)} de ${numberLabel(whole)}`;
  if (rate === null) return { value: count, few: whole < minimum };
  return { value: rateLabel(rate), few: false };
}

function reasonsText(reasons: ResultItem["reasons"]): string {
  return Object.entries(reasons)
    .sort(([, left], [, right]) => right - left)
    .map(
      ([reason, count]) =>
        `${REASON_LABEL[reason as keyof typeof REASON_LABEL] ?? reason} (${numberLabel(count)})`,
    )
    .join(" · ");
}

export default function ResultsPage() {
  const { today, range, token, agentId } = usePeriodFilters();
  const { brl_per_usd: brlPerUsd } = useInstance();
  const filters = { ...range, agent_id: agentId };
  const results = useQuery({
    queryKey: ["results", filters],
    queryFn: async ({ signal }) => {
      const result = await client.GET("/api/v1/results", { params: { query: filters }, signal });
      if (!result.data) throw new Error("Falha ao carregar resultados");
      return result.data;
    },
  });
  const data = results.data;
  const csv = new URLSearchParams({
    ...range,
    ...(agentId ? { agent_id: agentId } : {}),
  }).toString();

  const minimum = data?.min_for_rate ?? 0;
  const satisfaction = (row: ResultItem) =>
    share(row.satisfaction, row.good, row.good + row.bad, minimum);
  const resolution = (row: ResultItem) =>
    share(row.resolution, row.without_attendant, row.channel_conversations, minimum);
  const cost = (value: number | null, row: ResultItem) =>
    formatUsd(value, brlPerUsd) + (value !== null && row.unpriced_events ? " · parcial" : "");

  return (
    <main className="mx-auto flex w-full max-w-screen-2xl flex-col gap-6 px-4 py-5 sm:px-6">
      <header className="border-border flex flex-col gap-4 border-b pb-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight">Resultados</h1>
            <p className="text-muted-foreground mt-1 text-sm">
              {dateLabel(range.start)} a {dateLabel(range.end)} · UTC
            </p>
          </div>
          <a
            href={"/api/api/v1/results/export?" + csv}
            className={buttonVariants({ size: "sm", variant: "muted" })}
          >
            Exportar CSV
          </a>
        </div>
        <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
          <DateSelector key={token} token={token} today={today} />
          <ResourceSelector value={agentId} onChange={(id) => setWorkspaceParam("recurso", id)} />
        </div>
      </header>

      {results.isPending ? (
        <p role="status" className="text-muted-foreground text-sm">
          Carregando…
        </p>
      ) : !data ? (
        <div role="alert" className="text-destructive flex flex-wrap items-center gap-2 text-sm">
          Erro ao carregar os resultados.
          <Button size="sm" onClick={() => void results.refetch()}>
            Tentar de novo
          </Button>
        </div>
      ) : (
        <>
          <dl className="grid grid-cols-2 gap-2.5 xl:grid-cols-4">
            <Card
              label="Conversas"
              value={numberLabel(data.total.conversations)}
              hint={`${numberLabel(data.total.runs)} execuções`}
            />
            <Card
              label="Resolvidas sem atendente"
              value={resolution(data.total).value}
              hint={
                data.total.channel_conversations
                  ? `Das ${numberLabel(data.total.channel_conversations)} conversas de canal`
                  : "Nenhuma conversa de canal no período"
              }
            />
            <Card
              label="Custo por conversa"
              value={cost(data.total.cost_per_conversation, data.total)}
              hint={`${cost(data.total.cost, data.total)} em chamadas de modelo`}
            />
            <Card
              label="Satisfação"
              value={satisfaction(data.total).value}
              hint={
                data.total.good + data.total.bad === 0
                  ? "Nenhuma avaliação no período"
                  : satisfaction(data.total).few
                    ? `Boas; taxa a partir de ${data.min_for_rate} avaliações`
                    : `${numberLabel(data.total.good + data.total.bad)} avaliações de quem perguntou`
              }
            />
          </dl>
          {Object.keys(data.total.reasons).length > 0 && (
            <p className="text-sm">
              <span className="text-muted-foreground">Motivos das ruins:</span>{" "}
              {reasonsText(data.total.reasons)}
            </p>
          )}
          {data.total.team_good + data.total.team_bad > 0 && (
            <p className="text-muted-foreground text-xs">
              A equipe avaliou {numberLabel(data.total.team_good + data.total.team_bad)} respostas (
              {numberLabel(data.total.team_bad)} ruins), fora da satisfação.
            </p>
          )}

          <section aria-labelledby="por-recurso" className="space-y-2">
            <h2 id="por-recurso" className="text-base font-semibold">
              Por recurso
            </h2>
            {data.items.length === 0 ? (
              <p className="text-muted-foreground text-sm">Nenhum movimento neste período.</p>
            ) : (
              <div
                role="region"
                aria-label="Tabela de resultados por recurso"
                tabIndex={0}
                className="border-border overflow-x-auto rounded-lg border"
              >
                <table className="w-full text-sm">
                  <thead className="border-border bg-card text-muted-foreground border-b">
                    <tr>
                      {[
                        "Recurso",
                        "Conversas",
                        "Sem atendente",
                        "Custo por conversa",
                        "Custo",
                        "Satisfação",
                      ].map((label) => (
                        <th
                          key={label}
                          scope="col"
                          className="px-3 py-2 text-right font-medium whitespace-nowrap first:text-left"
                        >
                          {label}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {data.items.map((row) => (
                      <tr key={row.config_id} className="border-border border-b last:border-0">
                        <th scope="row" className="min-w-40 px-3 py-2 text-left font-medium">
                          <Link
                            href={resourceLink(row.kind, row.config_id ?? "") + "?aba=runs"}
                            className="text-accent hover:underline"
                          >
                            {row.name}
                          </Link>
                          <span className="text-muted-foreground block text-xs">
                            {resourceKinds[row.kind]}
                          </span>
                        </th>
                        {[
                          numberLabel(row.conversations),
                          resolution(row).value,
                          cost(row.cost_per_conversation, row),
                          cost(row.cost, row),
                          satisfaction(row).value,
                        ].map((value, index) => (
                          <td
                            key={index}
                            className="px-3 py-2 text-right whitespace-nowrap tabular-nums"
                          >
                            {value}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section aria-labelledby="temas" className="space-y-2">
            <h2 id="temas" className="text-base font-semibold">
              Temas
            </h2>
            <p className="text-muted-foreground text-xs">
              Bases de conhecimento usadas nas respostas, e quantas perguntas elas não responderam.
            </p>
            {data.topics.length === 0 ? (
              <p className="text-muted-foreground text-sm">
                Nenhuma resposta usou base de conhecimento neste período.
              </p>
            ) : (
              <ul className="border-border divide-border divide-y rounded-lg border text-sm">
                {data.topics.map((topic) => (
                  <li
                    key={topic.base_id}
                    className="flex flex-wrap items-center justify-between gap-2 px-3 py-2"
                  >
                    <span className="font-medium">{topic.name}</span>
                    <span className="text-muted-foreground">
                      {numberLabel(topic.answers)} {topic.answers === 1 ? "resposta" : "respostas"}
                      {topic.unanswered > 0 && ` · ${numberLabel(topic.unanswered)} sem resposta`}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      )}
    </main>
  );
}
