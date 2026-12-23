"use client";

import dynamic from "next/dynamic";
import { formatDuration } from "@/lib/format";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { AgentAlertLimitsSection } from "@/components/alert-limits";
import { BudgetSection } from "@/components/budget-section";
import { Button } from "@/components/ui/button";
import { InfoHint } from "@/components/ui/info-hint";
import client from "@/lib/api/client";
import { useCan } from "@/lib/api/users";
import { blockedHint, observedHint } from "@/lib/guardrail-labels";
import { LATENCY_HINTS } from "@/lib/metric-hints";
import type { components } from "@/lib/api/schema.d.ts";

// Recharts (449 KB) só quando a aba Desempenho abre (Fase 44)
const MetricsCharts = dynamic(
  () => import("@/components/metrics-charts").then((module) => module.MetricsCharts),
  {
    ssr: false,
  },
);

type AgentMetricsResponse = components["schemas"]["AgentMetricsResponse"];

interface Props {
  agentId: string;
  kind?: "agent" | "workflow";
}

const PERIODS = [
  { value: "7d", label: "7 dias" },
  { value: "30d", label: "30 dias" },
  { value: "90d", label: "90 dias" },
] as const;

type Period = (typeof PERIODS)[number]["value"];

function formatRate(rate: number): string {
  return `${(rate * 100).toFixed(1)}%`;
}

function MetricCard({
  label,
  value,
  sub,
  hint,
}: {
  label: string;
  value: string;
  sub?: string;
  hint?: string;
}) {
  return (
    <div className="border-border bg-card flex flex-col gap-0.5 rounded border px-3 py-2.5">
      <span className="text-muted-foreground flex items-center gap-1 text-[11px]">
        {label}
        {hint && <InfoHint ariaLabel={`O que é ${label}`}>{hint}</InfoHint>}
      </span>
      <span className="text-foreground text-[20px] leading-tight font-semibold">{value}</span>
      {sub && <span className="text-muted-foreground text-[11px]">{sub}</span>}
    </div>
  );
}

export function MetricsPanel({ agentId, kind = "agent" }: Props) {
  const [period, setPeriod] = useState<Period>("30d");
  // os limites de aviso são do owner, como os destinos
  const canSetAlerts = useCan("integrations:write");

  const { data, isPending, isError } = useQuery<AgentMetricsResponse>({
    queryKey: ["metrics", agentId, period],
    queryFn: async () => {
      const result = await client.GET("/api/v1/configs/{config_id}/metrics", {
        params: { path: { config_id: agentId }, query: { period } },
      });
      if (result.error) throw new Error("Falha ao carregar métricas");
      return result.data!;
    },
  });

  return (
    <div className="flex flex-col gap-3">
      <BudgetSection configId={agentId} kind={kind} />
      {canSetAlerts && <AgentAlertLimitsSection configId={agentId} />}
      <div className="flex gap-1">
        {PERIODS.map((option) => (
          <Button
            key={option.value}
            size="sm"
            variant={period === option.value ? "accent" : "muted"}
            aria-pressed={period === option.value}
            onClick={() => setPeriod(option.value)}
          >
            {option.label}
          </Button>
        ))}
      </div>

      {isPending && <p className="text-muted-foreground text-[13px]">Carregando…</p>}
      {isError && <p className="text-destructive text-[13px]">Falha ao carregar métricas.</p>}

      {data && (
        <div className="grid grid-cols-2 gap-2">
          <MetricCard label="Total de runs" value={String(data.total_runs)} />
          <MetricCard
            label="Taxa de erro"
            value={formatRate(data.error_rate)}
            sub={data.total_runs === 0 ? "sem dados" : undefined}
          />
          <MetricCard
            label="Latência p50"
            value={formatDuration(data.p50_ms)}
            hint={LATENCY_HINTS.p50}
          />
          <MetricCard
            label="Latência p95"
            value={formatDuration(data.p95_ms)}
            hint={LATENCY_HINTS.p95}
          />
          <MetricCard
            label="Bloqueios"
            value={String(data.blocked_runs ?? 0)}
            sub={blockedHint(data.blocked_by ?? {})}
          />
          {!!data.observed_runs && (
            <MetricCard
              label="Em observação"
              value={String(data.observed_runs)}
              sub={observedHint(data.observed_by ?? {})}
              hint="Execuções que uma regra em observação teria barrado. Elas seguiram e não contam como bloqueio."
            />
          )}
        </div>
      )}

      <MetricsCharts range={{ period }} agentId={agentId} />
    </div>
  );
}
