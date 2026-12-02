"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import client from "@/lib/api/client";
import { apiErrorMessage } from "@/lib/api/errors";
import { useVersionMcpCheck } from "@/lib/api/version-mcp-check";
import type { components } from "@/lib/api/schema.d.ts";
import { formatDuration, formatTotalUsd } from "@/lib/format";

type CanaryState = components["schemas"]["CanaryState"];
type VersionStats = components["schemas"]["VersionStats"];
type Version = components["schemas"]["AgentConfigVersionDetail"];

const MAX_PERCENT = 50;
const DRAFT = "draft";

const inputCls =
  "w-16 rounded border border-border bg-[var(--input)] px-2 py-1 text-[12px] text-foreground focus:border-accent focus:outline-none";
const selectCls =
  "rounded border border-border bg-[var(--input)] px-2 py-1 text-[12px] text-foreground focus:border-accent focus:outline-none";

const pctFmt = new Intl.NumberFormat("pt-BR", { style: "percent", maximumFractionDigits: 1 });

interface Props {
  configId: string;
  versions: Version[];
  currentVersionId?: string | null;
  draftVersionId?: string | null;
  // o gate da suíte barra o canário a partir do rascunho, como a publicação
  draftBlocked?: boolean;
}

export function useCanary(configId: string, enabled = true) {
  return useQuery<CanaryState>({
    queryKey: ["canary", configId],
    enabled,
    queryFn: async () => {
      const result = await client.GET("/api/v1/configs/{config_id}/canary", {
        params: { path: { config_id: configId } },
      });
      if (result.error) throw new Error("Falha ao carregar o canário");
      return result.data!;
    },
  });
}

function suiteText(stats: VersionStats): string {
  const suite = stats.suite;
  if (!suite) return "—";
  if (suite.status === "failed") return "falhou";
  if (suite.status !== "completed") return "rodando";
  return `${suite.passed} de ${suite.total}`;
}

const ROWS: { label: string; value: (stats: VersionStats) => string }[] = [
  { label: "Conversas", value: (stats) => stats.runs.toLocaleString("pt-BR") },
  { label: "Taxa de erro", value: (stats) => (stats.runs ? pctFmt.format(stats.error_rate) : "—") },
  { label: "p50", value: (stats) => formatDuration(stats.p50_ms) },
  { label: "p95", value: (stats) => formatDuration(stats.p95_ms) },
  { label: "Custo médio", value: (stats) => formatTotalUsd(stats.avg_cost) },
  { label: "Última suíte", value: suiteText },
];

function Comparison({ current, canary }: { current: VersionStats; canary: VersionStats }) {
  return (
    <table className="w-full text-[12px]" aria-label="Comparação entre a vigente e o canário">
      <thead>
        <tr className="text-muted-foreground text-left">
          <th className="py-1 font-normal" />
          <th className="py-1 font-medium">v{current.version_number} (vigente)</th>
          <th className="py-1 font-medium">v{canary.version_number} (canário)</th>
        </tr>
      </thead>
      <tbody>
        {ROWS.map((row) => (
          <tr key={row.label} className="border-border border-t">
            <th scope="row" className="text-muted-foreground py-1 text-left font-normal">
              {row.label}
            </th>
            <td className="text-foreground py-1 tabular-nums">{row.value(current)}</td>
            <td className="text-foreground py-1 tabular-nums">{row.value(canary)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function McpCheckFeedback({
  check,
  enabled,
  error,
  onRecovered,
}: {
  check: ReturnType<typeof useVersionMcpCheck>;
  enabled: boolean;
  error: Error | null;
  onRecovered: () => void;
}) {
  const issues = enabled ? (check.data?.issues ?? []) : [];
  const checkError = enabled ? check.error : null;
  const message = checkError?.message ?? (issues.length === 0 ? error?.message : undefined);

  async function recheck() {
    const result = await check.refetch({ cancelRefetch: false });
    if (result.isSuccess && result.data.issues.length === 0) onRecovered();
  }

  return (
    <>
      {enabled && check.isFetching && (
        <p role="status" className="text-muted-foreground text-[12px]">
          Verificando ferramentas MCP…
        </p>
      )}
      {(issues.length > 0 || message) && (
        <div className="border-border bg-card text-foreground flex flex-col gap-2 rounded border px-3 py-2 text-[12px]">
          <div role="alert">
            {issues.length > 0 && (
              <>
                <p className="font-medium">Esta versão tem permissões MCP indisponíveis.</p>
                <ul className="mt-1 list-disc space-y-1 pl-4">
                  {issues.map((issue) => (
                    <li key={issue}>{issue}</li>
                  ))}
                </ul>
              </>
            )}
            {message && <p className="text-destructive">{message}</p>}
          </div>
          {enabled && (
            <div>
              <Button type="button" size="xs" disabled={check.isFetching} onClick={recheck}>
                Verificar novamente
              </Button>
            </div>
          )}
        </div>
      )}
    </>
  );
}

export function CanaryPanel({
  configId,
  versions,
  currentVersionId,
  draftVersionId,
  draftBlocked = false,
}: Props) {
  const queryClient = useQueryClient();
  const { data: state, isError } = useCanary(configId);
  const draft = draftVersionId
    ? versions.find((version) => version.id === draftVersionId)
    : undefined;
  // o rascunho publicado ganha o próximo número, não o dele
  const next = Math.max(0, ...versions.map((version) => version.version_number)) + 1;
  const others = versions.filter(
    (version) => version.status === "published" && version.id !== currentVersionId,
  );
  const [source, setSource] = useState<string>("");
  const [percent, setPercent] = useState(10);
  const [newPercent, setNewPercent] = useState<number | null>(null);
  const [confirming, setConfirming] = useState<"promote" | "stop" | null>(null);

  const chosen = source || (draft ? DRAFT : (others[0]?.id ?? ""));
  const candidate = others.find((version) => version.id === chosen);
  const needsMcpCheck = candidate?.payload.mcp_servers?.some((binding) => !!binding.tools?.length);
  const promoting = confirming === "promote";
  const increasing = newPercent !== null && newPercent > (state?.percent ?? 0);
  const checkVersionId = state?.active
    ? promoting || increasing
      ? state.canary?.version_id
      : undefined
    : state?.active === false && needsMcpCheck
      ? candidate?.id
      : undefined;
  const mcpCheck = useVersionMcpCheck(configId, checkVersionId);
  const mcpBlocked =
    !!checkVersionId &&
    (mcpCheck.isFetching || !mcpCheck.isSuccess || mcpCheck.data.issues.length > 0);

  function refresh() {
    void queryClient.invalidateQueries({ queryKey: ["canary", configId] });
    void queryClient.invalidateQueries({ queryKey: ["versions", configId] });
    void queryClient.invalidateQueries({ queryKey: ["config", configId] });
    void queryClient.invalidateQueries({ queryKey: ["configs"] });
    void queryClient.invalidateQueries({ queryKey: ["eval-settings", configId] });
    void queryClient.invalidateQueries({ queryKey: ["audit"] });
  }

  const start = useMutation({
    mutationFn: async () => {
      const result = await client.POST("/api/v1/configs/{config_id}/canary", {
        params: { path: { config_id: configId } },
        body: { percent, version_id: chosen === DRAFT ? null : chosen },
      });
      if (result.error) throw new Error(apiErrorMessage(result.error, "Erro ao ligar o canário."));
      return result.data!;
    },
    onSuccess: (canary) => {
      toast.success(`v${canary.canary?.version_number} em ${canary.percent}% das conversas`);
      setSource("");
      refresh();
    },
  });

  const change = useMutation({
    mutationFn: async (value: number) => {
      const result = await client.PATCH("/api/v1/configs/{config_id}/canary", {
        params: { path: { config_id: configId } },
        body: { percent: value },
      });
      if (result.error)
        throw new Error(apiErrorMessage(result.error, "Erro ao mudar o percentual."));
      return result.data!;
    },
    onError: () => {
      void queryClient.invalidateQueries({ queryKey: ["canary", configId] });
      if (increasing) void mcpCheck.refetch();
    },
    onSuccess: (canary) => {
      toast.success(`Canário em ${canary.percent}% das conversas`);
      setNewPercent(null);
      refresh();
    },
  });

  const finish = useMutation({
    mutationFn: async (kind: "promote" | "stop") => {
      const result =
        kind === "promote"
          ? await client.POST("/api/v1/configs/{config_id}/canary/promote", {
              params: { path: { config_id: configId } },
            })
          : await client.DELETE("/api/v1/configs/{config_id}/canary", {
              params: { path: { config_id: configId } },
            });
      if (result.error) {
        const fallback =
          kind === "promote" ? "Erro ao promover o canário." : "Erro ao desligar o canário.";
        throw new Error(apiErrorMessage(result.error, fallback));
      }
      return kind;
    },
    onError: (error, kind) => {
      if (kind === "stop") toast.error(error.message);
      else void mcpCheck.refetch();
    },
    onSuccess: (kind) => {
      toast.success(kind === "promote" ? "Canário promovido a vigente" : "Canário desligado");
      setConfirming(null);
      refresh();
    },
  });

  if (isError) return <p className="text-destructive text-[12px]">Erro ao carregar o canário.</p>;
  if (!state || !currentVersionId) return null;

  if (state.active && state.canary) {
    const canary = state.canary;
    const busy = change.isPending || finish.isPending;
    const adjustmentDisabled = busy || newPercent === null || (increasing && mcpBlocked);
    function openConfirmation(kind: "promote" | "stop") {
      finish.reset();
      setConfirming(kind);
    }

    return (
      <section
        aria-label="Canário"
        className="border-border bg-card flex flex-col gap-3 rounded border px-3 py-3"
      >
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h3 className="text-foreground text-[13px] font-medium">
            Canário: v{canary.version_number} em {state.percent}% das conversas
          </h3>
          {state.started_at && (
            <span className="text-muted-foreground text-[11px]">
              desde {new Date(state.started_at).toLocaleString("pt-BR")}
            </span>
          )}
        </div>
        <p className="text-muted-foreground text-[12px]">
          Cada conversa fica sempre na mesma versão. O modo teste continua usando a versão que você
          escolher.
        </p>
        {state.current && <Comparison current={state.current} canary={canary} />}

        <form
          className="flex flex-wrap items-center gap-2 text-[12px]"
          onSubmit={(e) => {
            e.preventDefault();
            if (newPercent !== null && !adjustmentDisabled) change.mutate(newPercent);
          }}
        >
          <label className="text-muted-foreground flex items-center gap-1">
            Percentual
            <input
              type="number"
              min={1}
              max={MAX_PERCENT}
              value={newPercent ?? state.percent ?? 10}
              onChange={(e) => {
                setNewPercent(Number(e.target.value));
                change.reset();
              }}
              disabled={busy}
              className={inputCls}
            />
            %
          </label>
          <Button size="xs" type="submit" disabled={adjustmentDisabled}>
            Ajustar
          </Button>
          <div className="ml-auto flex gap-2">
            <Button size="xs" onClick={() => openConfirmation("stop")} disabled={busy}>
              Desligar
            </Button>
            <Button
              size="xs"
              variant="accent"
              onClick={() => openConfirmation("promote")}
              disabled={busy}
            >
              Promover v{canary.version_number}
            </Button>
          </div>
        </form>

        {!promoting && (
          <McpCheckFeedback
            check={mcpCheck}
            enabled={increasing}
            error={change.error}
            onRecovered={change.reset}
          />
        )}

        {confirming && (
          <div role="alertdialog" aria-label="Confirmar" className="flex flex-col gap-2">
            <p className="text-foreground text-[13px]">
              {confirming === "promote"
                ? `Promover v${canary.version_number}? Ela passa a responder em todas as conversas.`
                : "Desligar o canário? Todas as conversas voltam para a vigente."}
            </p>
            {promoting && (
              <McpCheckFeedback
                check={mcpCheck}
                enabled
                error={finish.error}
                onRecovered={finish.reset}
              />
            )}
            <div className="flex justify-end gap-2">
              <Button size="sm" onClick={() => setConfirming(null)} disabled={finish.isPending}>
                Cancelar
              </Button>
              <Button
                variant="accent"
                size="sm"
                onClick={() => finish.mutate(confirming)}
                disabled={busy || (promoting && mcpBlocked)}
              >
                {confirming === "promote" ? "Confirmar promoção" : "Confirmar"}
              </Button>
            </div>
          </div>
        )}
      </section>
    );
  }

  if (!draft && others.length === 0) return null;
  const blocked = chosen === DRAFT && draftBlocked;
  const startDisabled = start.isPending || blocked || mcpBlocked || !chosen;

  return (
    <section
      aria-label="Canário"
      className="border-border flex flex-col gap-2 rounded border px-3 py-3"
    >
      <h3 className="text-foreground text-[13px] font-medium">Liberação gradual</h3>
      <p className="text-muted-foreground text-[12px]">
        Uma parte das conversas passa a usar outra versão, sem mexer na vigente. Compare os números
        e promova quando estiver seguro.
      </p>
      <form
        className="flex flex-wrap items-center gap-2 text-[12px]"
        onSubmit={(e) => {
          e.preventDefault();
          if (!startDisabled) start.mutate();
        }}
      >
        <label className="text-muted-foreground flex items-center gap-1">
          Versão
          <select
            value={chosen}
            onChange={(e) => {
              setSource(e.target.value);
              start.reset();
            }}
            disabled={start.isPending}
            className={selectCls}
          >
            {draft && <option value={DRAFT}>Rascunho (vira v{next})</option>}
            {others.map((version) => (
              <option key={version.id} value={version.id}>
                v{version.version_number}
              </option>
            ))}
          </select>
        </label>
        <label className="text-muted-foreground flex items-center gap-1">
          em
          <input
            type="number"
            min={1}
            max={MAX_PERCENT}
            value={percent}
            onChange={(e) => setPercent(Number(e.target.value))}
            className={inputCls}
          />
          % das conversas
        </label>
        <Button size="xs" variant="strong" type="submit" disabled={startDisabled}>
          {start.isPending ? "Ligando…" : "Ligar canário"}
        </Button>
      </form>
      <McpCheckFeedback
        check={mcpCheck}
        enabled={!!checkVersionId}
        error={start.error}
        onRecovered={start.reset}
      />
      {blocked && (
        <p className="text-destructive text-[11px]">
          O rascunho precisa da suíte verde para virar canário, como na publicação.
        </p>
      )}
    </section>
  );
}
