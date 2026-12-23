"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState, type FormEvent, type ReactNode } from "react";
import { AnalyticsCosts, ComparePeriods, DayFailures } from "@/components/analytics-panels";
import { MetricsCharts, type SeriesRange } from "@/components/metrics-charts";
import { OtlpQueuePanel } from "@/components/otlp-queue-panel";
import { ReconciliationPanel } from "@/components/reconciliation-panel";
import { Button } from "@/components/ui/button";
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
import { formatDuration, formatTotalUsd } from "@/lib/format";
import { blockedHint, observedHint } from "@/lib/guardrail-labels";
import { resourceLink, setWorkspaceParam, useWorkspaceParam } from "@/lib/workspace-url";

const PERIODS = ["7d", "30d", "90d"] as const;
const DAY = 86_400_000;

function dateValue(value: string) {
  const time = Date.parse(value + "T00:00:00Z");
  return /^\d{4}-\d{2}-\d{2}$/.test(value) &&
    Number.isFinite(time) &&
    new Date(time).toISOString().slice(0, 10) === value
    ? time
    : NaN;
}

function validRange(start: string, end: string, today: string) {
  const count = (dateValue(end) - dateValue(start)) / DAY + 1;
  return count >= 1 && count <= 366 && end <= today && start >= "0001-01-01";
}

function DateSelector({ token, today }: { token: string; today: string }) {
  const [first, last] = token.includes("..") ? token.split("..") : ["", ""];
  const [start, setStart] = useState(first);
  const [end, setEnd] = useState(last);
  const [showError, setShowError] = useState(false);

  function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!validRange(start, end, today)) {
      setShowError(true);
      return;
    }
    setShowError(false);
    setWorkspaceParam("periodo", start + ".." + end);
  }

  return (
    <div className="flex flex-col gap-3">
      <div aria-label="Períodos rápidos" role="group" className="flex flex-wrap gap-2">
        {PERIODS.map((period) => (
          <Button
            key={period}
            size="sm"
            variant={period === token ? "accent" : "muted"}
            aria-pressed={period === token}
            onClick={() => {
              setStart("");
              setEnd("");
              setShowError(false);
              setWorkspaceParam("periodo", period === "30d" ? null : period);
            }}
          >
            {period.slice(0, -1)} dias
          </Button>
        ))}
      </div>
      <form onSubmit={apply} noValidate className="flex flex-wrap items-end gap-2">
        <label className="flex min-w-0 flex-col gap-1 text-sm">
          Data inicial
          <input
            type="date"
            className={inputClass}
            value={start}
            max={end || today}
            onChange={(event) => {
              setStart(event.target.value);
              setShowError(false);
            }}
          />
        </label>
        <label className="flex min-w-0 flex-col gap-1 text-sm">
          Data final
          <input
            type="date"
            className={inputClass}
            value={end}
            min={start || undefined}
            max={today}
            onChange={(event) => {
              setEnd(event.target.value);
              setShowError(false);
            }}
          />
        </label>
        <Button type="submit" size="sm" variant="muted" className="min-h-9">
          Aplicar datas
        </Button>
        {showError && (
          <p role="alert" className="text-destructive basis-full text-sm">
            Informe um intervalo de 1 a 366 dias, até hoje (UTC).
          </p>
        )}
      </form>
    </div>
  );
}

function SummaryCard({ label, value, hint }: { label: string; value: string; hint: ReactNode }) {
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

function LoadError({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div
      role="alert"
      className="border-border text-destructive flex flex-wrap items-center justify-between gap-2 rounded-md border p-3 text-sm"
    >
      <span>{message}</span>
      <Button onClick={onRetry} size="sm">
        Tentar de novo
      </Button>
    </div>
  );
}

const GROUPS = [
  { kind: "agent", label: "Agentes" },
  { kind: "team", label: "Times" },
  { kind: "workflow", label: "Workflows" },
] as const;

function ResourceSelector({
  value,
  onChange,
}: {
  value: string | undefined;
  onChange: (id: string | null) => void;
}) {
  const catalog = useQuery({
    queryKey: ["analytics:catalog"],
    staleTime: 30_000,
    queryFn: async ({ signal }) => {
      const options = new Map<string, { id: string; name: string; kind: string }>();
      const pageSize = 100;
      for (let page = 1; ; page++) {
        const result = await client.GET("/api/v1/configs", {
          params: { query: { page, page_size: pageSize } },
          signal,
        });
        if (!result.data?.items) throw new Error("Falha ao carregar recursos");
        for (const item of result.data.items) options.set(item.id, item);
        if (!result.data.items.length || page * pageSize >= result.data.total) break;
      }
      return [...options.values()].sort((a, b) => a.name.localeCompare(b.name, "pt-BR"));
    },
  });
  return (
    <div className="min-w-0 sm:w-64">
      <div className="flex flex-col gap-1 text-sm">
        <label htmlFor="analytics-resource">Recurso</label>
        <select
          id="analytics-resource"
          className={inputClass + " w-full"}
          value={value ?? ""}
          onChange={(event) => onChange(event.target.value || null)}
        >
          <option value="">Todos os recursos</option>
          {value && !catalog.data?.some((item) => item.id === value) && (
            <option value={value}>
              {catalog.isPending ? "Carregando seleção…" : "Recurso indisponível"}
            </option>
          )}
          {GROUPS.map(({ kind, label }) => {
            const options = catalog.data?.filter((item) => item.kind === kind);
            return options?.length ? (
              <optgroup key={kind} label={label}>
                {options.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.name}
                  </option>
                ))}
              </optgroup>
            ) : null;
          })}
        </select>
      </div>
      {catalog.isPending && (
        <p role="status" className="text-muted-foreground mt-1 text-xs">
          Carregando recursos…
        </p>
      )}
      {catalog.isError && (
        <div className="mt-1 flex flex-wrap items-center gap-2 text-xs">
          <span className="text-muted-foreground">Recursos indisponíveis.</span>
          <Button variant="ghost" size="xs" onClick={() => void catalog.refetch()}>
            Tentar novamente
          </Button>
        </div>
      )}
    </div>
  );
}

export default function AnalyticsPage() {
  const today = new Date().toISOString().slice(0, 10);
  const urlToken = useWorkspaceParam("periodo");
  const [start, end] = urlToken?.split("..") ?? [];
  const custom = Boolean(start && end && validRange(start, end, today));
  const period = PERIODS.find((item) => item === urlToken) ?? "30d";
  const range: SeriesRange = custom
    ? { start, end }
    : {
        start: new Date(dateValue(today) - (Number(period.slice(0, -1)) - 1) * DAY)
          .toISOString()
          .slice(0, 10),
        end: today,
      };
  const token = custom ? start + ".." + end : period;
  const [failureDay, setFailureDay] = useState<string | null>(null);
  const [showComparison, setShowComparison] = useState(false);
  const resourceParam = useWorkspaceParam("recurso");
  const agentId =
    resourceParam && /^[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$/i.test(resourceParam)
      ? resourceParam
      : undefined;
  const scopedQuery = { ...range, agent_id: agentId };
  const summary = useQuery({
    queryKey: ["analytics:summary", scopedQuery],
    queryFn: async () => {
      const result = await client.GET("/api/v1/metrics/summary", {
        params: { query: scopedQuery },
      });
      if (!result.data) throw new Error("Falha ao carregar resumo");
      return result.data;
    },
  });
  const breakdown = useQuery({
    queryKey: ["analytics:by-agent", scopedQuery],
    queryFn: async () => {
      const result = await client.GET("/api/v1/metrics/by-agent", {
        params: { query: scopedQuery },
      });
      if (!result.data) throw new Error("Falha ao carregar uso por recurso");
      return result.data;
    },
  });
  const data = summary.data;
  const selectedLabel = dateLabel(range.start) + " a " + dateLabel(range.end) + " · UTC";

  return (
    <main className="mx-auto flex w-full max-w-screen-2xl flex-col gap-6 px-4 py-5 sm:px-6">
      <header className="border-border flex flex-col gap-4 border-b pb-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Analytics</h1>
          <p className="text-muted-foreground mt-1 text-sm">{selectedLabel}</p>
        </div>
        <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
          <DateSelector key={token} token={token} today={today} />
          <ResourceSelector
            value={agentId}
            onChange={(id) => {
              setFailureDay(null);
              setWorkspaceParam("recurso", id);
            }}
          />
        </div>
      </header>

      {summary.isPending ? (
        <p className="text-muted-foreground text-sm" role="status">
          Carregando…
        </p>
      ) : summary.isError || !data ? (
        <LoadError
          message="Erro ao carregar o resumo do período."
          onRetry={() => void summary.refetch()}
        />
      ) : (
        <section aria-label="Resumo do período" className="space-y-3">
          <dl className="grid grid-cols-2 gap-2.5 xl:grid-cols-4">
            <SummaryCard
              label="Execuções"
              value={numberLabel(data.total_runs)}
              hint={agentId ? "Execuções diretas e etapas do recurso" : "Execuções principais"}
            />
            <SummaryCard
              label="Taxa de falha"
              value={data.total_runs ? rateLabel(data.error_rate) : "—"}
              hint="Erros sobre o total de execuções"
            />
            <SummaryCard
              label="Duração p95"
              value={formatDuration(data.p95_ms)}
              hint={numberLabel(data.latency_samples ?? 0) + " durações registradas"}
            />
            <SummaryCard
              label="Custo de execução"
              value={
                data.total_cost === null ? costLabel(null, data) : formatTotalUsd(data.total_cost)
              }
              hint={
                data.unpriced_events
                  ? (data.total_cost === null ? "" : "Custo parcial · ") + coverageLabel(data)
                  : "Chamadas de modelo"
              }
            />
          </dl>
          <details className="border-border bg-card rounded-md border p-3 text-sm">
            <summary className="cursor-pointer font-medium">Mais indicadores e custos</summary>
            <dl className="mt-3 grid grid-cols-2 gap-3 xl:grid-cols-5">
              {[
                ["Bloqueios", numberLabel(data.blocked_runs ?? 0)],
                ["Duração p50", formatDuration(data.p50_ms)],
                ["Tokens de execução", numberLabel(data.total_tokens)],
                ["Embeddings", costLabel(data.embedding_cost ?? null, data.embedding_coverage)],
                ["Suítes de teste", costLabel(data.eval_cost ?? null, data.eval_coverage)],
              ].map(([label, value]) => (
                <div key={label}>
                  <dt className="text-muted-foreground text-xs">{label}</dt>
                  <dd className="mt-0.5 font-medium">{value}</dd>
                </div>
              ))}
            </dl>
            {!!data.observed_runs && (
              <p className="text-muted-foreground mt-3 text-xs">
                Regras em observação teriam barrado {numberLabel(data.observed_runs)}{" "}
                {data.observed_runs === 1 ? "execução" : "execuções"}:{" "}
                {observedHint(data.observed_by ?? {})}
              </p>
            )}
            {!!data.blocked_runs && (
              <p className="text-muted-foreground mt-3 text-xs">
                {blockedHint(data.blocked_by ?? {})}
              </p>
            )}
            <p className="text-muted-foreground mt-3 text-xs">
              Tokens são unidades de entrada e saída processadas pelo modelo.
            </p>
          </details>
          <Button
            size="sm"
            variant="muted"
            aria-expanded={showComparison}
            onClick={() => setShowComparison((value) => !value)}
          >
            {showComparison ? "Ocultar comparação" : "Comparar com período anterior"}
          </Button>
          {showComparison && <ComparePeriods range={range} agentId={agentId} />}
        </section>
      )}

      <MetricsCharts range={range} agentId={agentId} onViewFailures={setFailureDay} />
      {failureDay && (
        <DayFailures
          key={failureDay + agentId}
          day={failureDay}
          agentId={agentId}
          onClose={() => setFailureDay(null)}
        />
      )}

      <section aria-labelledby="uso-recursos" className="space-y-2">
        <h2 className="text-base font-semibold" id="uso-recursos">
          Uso por recurso
        </h2>
        {!agentId && (
          <p className="text-muted-foreground text-xs">
            Tokens e custos das etapas aparecem no recurso que as executou. Selecione um workflow
            para ver seu consumo com as etapas incluídas.
          </p>
        )}
        {breakdown.isPending ? (
          <p className="text-muted-foreground text-sm">Carregando…</p>
        ) : breakdown.isError ? (
          <LoadError
            message="Erro ao carregar o uso por recurso."
            onRetry={() => void breakdown.refetch()}
          />
        ) : !breakdown.data?.length ? (
          <p className="text-muted-foreground text-sm">Nenhum dado neste período.</p>
        ) : (
          <div
            className="border-border overflow-x-auto rounded-lg border"
            role="region"
            aria-label="Tabela de uso por recurso"
            tabIndex={0}
          >
            <table className="w-full text-sm">
              <thead className="border-border bg-card text-muted-foreground border-b">
                <tr>
                  {[
                    "Recurso",
                    "Execuções diretas",
                    "Etapas",
                    agentId ? "Falhas no recorte" : "Falhas nas execuções diretas",
                    "Bloqueios",
                    "Tokens",
                    "Custo",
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
                {breakdown.data.map((row) => (
                  <tr key={row.agent_config_id} className="border-border border-b last:border-0">
                    <th scope="row" className="min-w-40 px-3 py-2 text-left font-medium">
                      <Link
                        href={resourceLink(row.kind ?? "agent", row.agent_config_id) + "?aba=runs"}
                        className="text-accent hover:underline"
                      >
                        {row.agent_name}
                      </Link>
                      <span className="text-muted-foreground block text-xs">
                        {resourceKinds[row.kind ?? "agent"]}
                      </span>
                    </th>
                    {[
                      numberLabel(row.total_runs),
                      numberLabel(row.step_count ?? 0),
                      row.total_runs + (agentId ? (row.step_count ?? 0) : 0)
                        ? rateLabel(row.error_rate)
                        : "—",
                      numberLabel(row.blocked_runs ?? 0),
                      numberLabel(row.total_tokens),
                      costLabel(row.total_cost, row),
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

      <AnalyticsCosts range={range} agentId={agentId} />
      <OtlpQueuePanel />
      <ReconciliationPanel range={range} />
    </main>
  );
}
