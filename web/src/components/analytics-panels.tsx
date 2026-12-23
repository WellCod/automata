"use client";

import { Dialog } from "@base-ui/react/dialog";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState, type FormEvent } from "react";
import type { SeriesRange } from "@/components/metrics-charts";
import { Button, buttonVariants } from "@/components/ui/button";
import {
  costLabel,
  coverageLabel,
  dateLabel,
  inputClass,
  numberLabel,
  rateLabel,
  resourceKinds,
} from "@/lib/analytics-format";
import client from "@/lib/api/client";
import type { paths } from "@/lib/api/schema.d.ts";
import { formatDuration, formatTotalUsd } from "@/lib/format";
import { resourceLink } from "@/lib/workspace-url";

type CostQuery = NonNullable<paths["/api/v1/metrics/costs"]["get"]["parameters"]["query"]>;
const sources = {
  runs: "Execuções",
  evals: "Suítes e links de teste",
  embeddings: "Embeddings",
} as const;
const billingOrigins = {
  openai: "OpenAI direta",
  azure_openai: "Azure OpenAI",
  external: "Endpoint personalizado ou conta separada",
  unknown: "Origem desconhecida",
  anthropic: "Anthropic direta",
  voyage: "Voyage",
  rerank_cohere: "Cohere",
  rerank_bedrock: "Amazon Bedrock",
  replay: "Demo",
} satisfies Record<NonNullable<CostQuery["billing_origin"]>, string>;

const signed = new Intl.NumberFormat("pt-BR", {
  signDisplay: "exceptZero",
  maximumFractionDigits: 1,
});

export function ComparePeriods({ range, agentId }: { range: SeriesRange; agentId?: string }) {
  const filters = { ...range, agent_id: agentId };
  const query = useQuery({
    queryKey: ["analytics:comparison", filters],
    queryFn: async () => {
      const result = await client.GET("/api/v1/metrics/comparison", { params: { query: filters } });
      if (!result.data) throw new Error("Falha ao comparar");
      return result.data;
    },
  });
  if (query.isPending)
    return (
      <p role="status" className="text-muted-foreground text-sm">
        Carregando comparação…
      </p>
    );
  if (query.isError)
    return (
      <p role="alert" className="text-destructive text-sm">
        Não foi possível comparar os períodos.
      </p>
    );
  const { current, previous, partial_day: partialDay } = query.data;
  const validRates = current.total_runs > 0 && previous.total_runs > 0;
  const validCosts =
    current.total_cost !== null &&
    previous.total_cost !== null &&
    !current.unpriced_events &&
    !previous.unpriced_events;
  const rows = [
    [
      "Execuções",
      numberLabel(current.total_runs),
      numberLabel(previous.total_runs),
      signed.format(current.total_runs - previous.total_runs),
    ],
    [
      "Taxa de falha",
      current.total_runs ? rateLabel(current.error_rate) : "—",
      previous.total_runs ? rateLabel(previous.error_rate) : "—",
      validRates ? signed.format(100 * (current.error_rate - previous.error_rate)) + " p.p." : "—",
    ],
    [
      "Duração p95",
      formatDuration(current.p95_ms),
      formatDuration(previous.p95_ms),
      current.p95_ms !== null && previous.p95_ms !== null
        ? signed.format(current.p95_ms - previous.p95_ms) + " ms"
        : "—",
    ],
    [
      "Custo de execução",
      costLabel(current.total_cost, current),
      costLabel(previous.total_cost, previous),
      validCosts ? formatTotalUsd(current.total_cost! - previous.total_cost!) : "—",
    ],
  ];
  return (
    <section
      aria-label="Comparação com período anterior"
      className="border-border bg-card space-y-3 rounded-lg border p-3 sm:p-4"
    >
      <h2 className="text-base font-semibold">Comparação com período anterior</h2>
      <p className="text-muted-foreground text-xs">
        Anterior: {dateLabel(previous.start)} a {dateLabel(previous.end)} · UTC.
        {partialDay && " O último dia tem o mesmo horário de corte nos dois períodos."}
      </p>
      <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Tabela de comparação">
        <table className="w-full text-sm">
          <thead className="text-muted-foreground">
            <tr>
              {["Indicador", "Atual", "Anterior", "Variação"].map((label) => (
                <th
                  scope="col"
                  key={label}
                  className="px-2 py-1.5 text-right font-medium whitespace-nowrap first:text-left"
                >
                  {label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map(([label, ...values]) => (
              <tr className="border-border border-t" key={label}>
                <th scope="row" className="px-2 py-1.5 text-left font-medium">
                  {label}
                </th>
                {values.map((value, index) => (
                  <td key={index} className="px-2 py-1.5 text-right whitespace-nowrap tabular-nums">
                    {value}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="text-muted-foreground text-xs">
        Amostra do p95: {numberLabel(current.latency_samples ?? 0)} no período atual e{" "}
        {numberLabel(previous.latency_samples ?? 0)} no anterior.
      </p>
    </section>
  );
}

const time = new Intl.DateTimeFormat("pt-BR", {
  hour: "2-digit",
  minute: "2-digit",
  timeZone: "UTC",
});

export function DayFailures({
  day,
  agentId,
  onClose,
}: {
  day: string;
  agentId?: string;
  onClose: () => void;
}) {
  const [page, setPage] = useState(1);
  const query = useQuery({
    queryKey: ["analytics:day-runs", day, page, agentId],
    queryFn: async () => {
      const result = await client.GET("/api/v1/metrics/day-runs", {
        params: { query: { day, page, agent_id: agentId } },
      });
      if (!result.data) throw new Error("Falha ao carregar execuções");
      return result.data;
    },
  });
  return (
    <Dialog.Root
      open
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
    >
      <Dialog.Portal>
        <Dialog.Backdrop className="fixed inset-0 z-40 bg-black/55" />
        <Dialog.Viewport className="fixed inset-0 z-50 grid place-items-center p-3 sm:p-6">
          <Dialog.Popup className="border-border bg-card flex max-h-[80dvh] w-full max-w-xl flex-col gap-3 overflow-y-auto rounded-xl border p-4 text-sm sm:p-5">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <Dialog.Title className="text-lg font-semibold">
                  Falhas de {dateLabel(day)}
                </Dialog.Title>
                <Dialog.Description className="text-muted-foreground">
                  Execuções que você pode consultar · UTC
                </Dialog.Description>
              </div>
              <Dialog.Close render={<Button size="sm" variant="muted" />}>Fechar</Dialog.Close>
            </div>
            {query.isPending && <p role="status">Carregando…</p>}
            {query.isError && (
              <p role="alert" className="text-destructive">
                Não foi possível carregar as falhas.
              </p>
            )}
            {query.data?.total === 0 && (
              <p className="text-muted-foreground">
                Nenhuma falha disponível para sua conta nesse dia.
              </p>
            )}
            {!!query.data?.items.length && (
              <ul className="divide-border divide-y">
                {query.data.items.map((row) => (
                  <li key={row.id}>
                    <Link
                      href={resourceLink(row.kind, row.config_id) + "?aba=runs&execucao=" + row.id}
                      onNavigate={onClose}
                      className="hover:bg-muted focus-visible:ring-ring flex items-center justify-between gap-3 rounded-md px-2 py-2.5 focus-visible:ring-2 focus-visible:outline-none"
                    >
                      <span>
                        <span className="block font-medium">{row.name}</span>
                        <span className="text-muted-foreground text-xs">
                          {resourceKinds[row.kind]}
                        </span>
                      </span>
                      <time className="text-muted-foreground shrink-0" dateTime={row.created_at}>
                        {time.format(new Date(row.created_at))}
                      </time>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
            {(query.data?.total ?? 0) > 25 && (
              <div className="flex items-center justify-end gap-2">
                <Button
                  size="sm"
                  variant="muted"
                  disabled={page === 1}
                  onClick={() => setPage(page - 1)}
                >
                  Anterior
                </Button>
                <span>Página {page}</span>
                <Button
                  size="sm"
                  variant="muted"
                  disabled={page * 25 >= query.data!.total}
                  onClick={() => setPage(page + 1)}
                >
                  Próxima
                </Button>
              </div>
            )}
          </Dialog.Popup>
        </Dialog.Viewport>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

const PER_PAGE = 20;

export function AnalyticsCosts({ range, agentId }: { range: SeriesRange; agentId?: string }) {
  const [filters, setFilters] = useState<CostQuery>({});
  const [invalid, setInvalid] = useState(false);
  const [page, setPage] = useState(1);
  const params = {
    ...range,
    ...filters,
    agent_id: agentId,
    kind: agentId ? undefined : filters.kind,
    name: agentId ? undefined : filters.name,
  };
  const query = useQuery({
    queryKey: ["analytics:costs", params],
    queryFn: async () => {
      const response = await client.GET("/api/v1/metrics/costs", { params: { query: params } });
      if (!response.data) throw new Error("Falha ao carregar custos");
      return response.data;
    },
  });
  function filter(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const read = (key: string) => String(form.get(key) ?? "").trim() || undefined;
    const version = read("version");
    if (
      version &&
      (!/^\d+$/.test(version) || Number(version) < 1 || Number(version) > 2147483647)
    ) {
      setInvalid(true);
      return;
    }
    setInvalid(false);
    setPage(1);
    const kind = read("kind") as CostQuery["kind"];
    const name = read("name");
    const source = read("source") as CostQuery["source"];
    const model = read("model");
    setFilters((previous) => ({
      source,
      billing_origin: read("billing_origin") as CostQuery["billing_origin"],
      kind: agentId ? previous.kind : kind,
      name: agentId ? previous.name : name,
      model,
      version: version ? Number(version) : undefined,
    }));
  }
  const csv = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined) csv.set(key, String(value));
  });
  const count = query.data?.length ?? 0;
  const currentPage = Math.min(page, Math.max(1, Math.ceil(count / PER_PAGE)));
  const rows = query.data?.slice((currentPage - 1) * PER_PAGE, currentPage * PER_PAGE) ?? [];

  return (
    <section aria-labelledby="custos-analytics" className="space-y-3">
      <h2 id="custos-analytics" className="text-base font-semibold">
        Detalhamento de custos
      </h2>
      <form
        onSubmit={filter}
        noValidate
        className="border-border bg-card flex flex-wrap items-end gap-3 rounded-lg border p-3"
      >
        <label className="flex flex-col gap-1 text-sm">
          Tipo de consumo
          <select className={inputClass} name="source">
            <option value="">Todas</option>
            {Object.entries(sources).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <div className="flex min-w-0 flex-col gap-1 text-sm">
          <label htmlFor="analytics-billing-origin">Origem do custo</label>
          <select
            className={inputClass + " w-full max-w-64"}
            id="analytics-billing-origin"
            name="billing_origin"
          >
            <option value="">Todas as origens</option>
            {Object.entries(billingOrigins).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </div>
        <div hidden={Boolean(agentId)}>
          <div className="flex flex-wrap items-end gap-3">
            <label className="flex flex-col gap-1 text-sm">
              Tipo
              <select className={inputClass} name="kind" disabled={Boolean(agentId)}>
                <option value="">Todos</option>
                {Object.entries(resourceKinds).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <label className="flex min-w-0 flex-col gap-1 text-sm">
              Nome do recurso
              <input
                className={inputClass + " w-36"}
                name="name"
                maxLength={120}
                disabled={Boolean(agentId)}
              />
            </label>
          </div>
        </div>
        <label className="flex min-w-0 flex-col gap-1 text-sm">
          Modelo
          <input className={inputClass + " w-36"} name="model" maxLength={120} />
        </label>
        <label className="flex min-w-0 flex-col gap-1 text-sm">
          Versão
          <input className={inputClass + " w-20"} name="version" inputMode="numeric" />
        </label>
        <Button type="submit" variant="muted" size="sm" className="min-h-9">
          Filtrar custos
        </Button>
        <Button
          type="reset"
          variant="ghost"
          size="sm"
          className="min-h-9"
          onClick={() => {
            setFilters({});
            setPage(1);
            setInvalid(false);
          }}
        >
          Limpar
        </Button>
        {invalid && (
          <p role="alert" className="text-destructive basis-full text-sm">
            Informe um número de versão inteiro e positivo.
          </p>
        )}
      </form>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-muted-foreground text-xs">
          {params.kind === "workflow" ||
          (agentId && query.data?.some((row) => row.kind === "workflow"))
            ? "Inclui o custo das etapas por workflow. A versão aparece quando registrada."
            : "A cobertura conta os eventos com preço conhecido."}
        </p>
        <a
          href={"/api/api/v1/metrics/costs/export?" + csv}
          className={buttonVariants({ variant: "muted", size: "sm" })}
        >
          Exportar recorte (CSV)
        </a>
      </div>
      {query.isPending && (
        <p role="status" className="text-muted-foreground text-sm">
          Carregando custos…
        </p>
      )}
      {query.isError && (
        <p role="alert" className="text-destructive text-sm">
          Não foi possível carregar os custos.
        </p>
      )}
      {query.data?.length === 0 && (
        <p className="text-muted-foreground text-sm">Nenhum consumo neste recorte.</p>
      )}
      {rows.some((row) => row.tokens === null) && (
        <p className="text-muted-foreground text-xs">
          Quando uma execução usa mais de uma origem, os custos são separados e os tokens ficam em
          branco. O modelo exibido é o registrado na execução.
        </p>
      )}
      {rows.length > 0 && (
        <div
          className="border-border overflow-x-auto rounded-lg border"
          tabIndex={0}
          role="region"
          aria-label="Tabela de custos"
        >
          <table className="w-full text-sm">
            <thead className="border-border bg-card text-muted-foreground border-b">
              <tr>
                {[
                  "Origem do custo",
                  "Tipo de consumo",
                  "Recurso",
                  "Modelo registrado",
                  "Versão",
                  "Tokens",
                  "Custo",
                  "Cobertura",
                ].map((label) => (
                  <th
                    scope="col"
                    key={label}
                    className="px-3 py-2 text-left font-medium whitespace-nowrap"
                  >
                    {label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr
                  className="border-border border-b last:border-0"
                  key={JSON.stringify([
                    row.source,
                    row.config_id,
                    row.model,
                    row.version,
                    row.billing_origin,
                  ])}
                >
                  <td className="text-foreground min-w-36 px-3 py-2">
                    {billingOrigins[row.billing_origin]}
                  </td>
                  <td className="px-3 py-2 whitespace-nowrap">{sources[row.source]}</td>
                  <th scope="row" className="min-w-36 px-3 py-2 text-left font-medium">
                    {row.name ?? "Sem recurso vinculado"}
                    {row.kind && (
                      <span className="text-muted-foreground block text-xs">
                        {resourceKinds[row.kind]}
                      </span>
                    )}
                  </th>
                  <td className="px-3 py-2">{row.model}</td>
                  <td className="px-3 py-2 whitespace-nowrap">{row.version ?? "—"}</td>
                  <td className="px-3 py-2 tabular-nums">
                    {row.tokens === null ? "—" : numberLabel(row.tokens)}
                  </td>
                  <td className="px-3 py-2 whitespace-nowrap tabular-nums">
                    {costLabel(row.total_cost, row)}
                  </td>
                  <td className="px-3 py-2 whitespace-nowrap">{coverageLabel(row)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {count > PER_PAGE && (
        <div className="flex items-center justify-end gap-2 text-sm">
          <Button
            size="sm"
            variant="muted"
            disabled={currentPage <= 1}
            onClick={() => setPage(currentPage - 1)}
          >
            Anterior
          </Button>
          <span>
            Página {currentPage} de {Math.ceil(count / PER_PAGE)}
          </span>
          <Button
            size="sm"
            variant="muted"
            disabled={currentPage * PER_PAGE >= count}
            onClick={() => setPage(currentPage + 1)}
          >
            Próxima
          </Button>
        </div>
      )}
    </section>
  );
}
