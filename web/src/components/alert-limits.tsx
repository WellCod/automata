"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import client from "@/lib/api/client";
import { apiErrorMessage } from "@/lib/api/errors";
import type { components } from "@/lib/api/schema.d.ts";

type Limits = components["schemas"]["AlertLimits"];
type LimitsResponse = components["schemas"]["AlertLimitsResponse"];
type AgentLimits = components["schemas"]["AgentAlertLimits"];

const KEY = ["alert-thresholds"];
const DEFAULT_ERROR_PERCENT = 50;
const DEFAULT_P95_MS = 30_000;
const inputCls =
  "w-20 rounded border border-border bg-[var(--input)] px-2 py-1 text-[12px] text-foreground focus:border-accent focus:outline-none disabled:opacity-50";

const BASE_PATH = {
  agent: "/agents",
  team: "/times",
  workflow: "/workflows",
} as const;

function useAlertLimits() {
  return useQuery({
    queryKey: KEY,
    queryFn: async (): Promise<LimitsResponse> => {
      const result = await client.GET("/api/v1/alert-thresholds");
      if (!result.data) throw new Error("Falha ao carregar os limites de aviso");
      return result.data;
    },
  });
}

/** Os limites numa frase, para a lista e para quem só confere. */
export function limitsText(limits: Limits): string {
  const rules = [
    limits.error_rate_percent != null && `erro a partir de ${limits.error_rate_percent}%`,
    limits.p95_ms != null &&
      `95% das respostas acima de ${(limits.p95_ms / 1000).toLocaleString("pt-BR")} s`,
  ].filter(Boolean);
  if (rules.length === 0) return "não avisa";
  return `avisa com ${rules.join(" ou ")}, com ${limits.min_runs} execuções ou mais em ${limits.window_minutes} min`;
}

function LimitsForm({
  label,
  limits,
  save,
  pending,
  children,
}: {
  label: string;
  limits: Limits;
  save: (next: Limits) => void;
  pending: boolean;
  children?: React.ReactNode;
}) {
  const [errorOn, setErrorOn] = useState(limits.error_rate_percent != null);
  const [errorPercent, setErrorPercent] = useState(
    limits.error_rate_percent ?? DEFAULT_ERROR_PERCENT,
  );
  const [slowOn, setSlowOn] = useState(limits.p95_ms != null);
  const [slowSeconds, setSlowSeconds] = useState((limits.p95_ms ?? DEFAULT_P95_MS) / 1000);
  const [minRuns, setMinRuns] = useState(limits.min_runs);
  const [windowMinutes, setWindowMinutes] = useState(limits.window_minutes);

  return (
    <form
      aria-label={label}
      className="text-foreground flex flex-col gap-2 text-[12px]"
      onSubmit={(event) => {
        event.preventDefault();
        save({
          error_rate_percent: errorOn ? errorPercent : null,
          p95_ms: slowOn ? Math.round(slowSeconds * 1000) : null,
          min_runs: minRuns,
          window_minutes: windowMinutes,
        });
      }}
    >
      <div className="flex flex-wrap items-center gap-2">
        <label className="flex items-center gap-1.5">
          <input
            type="checkbox"
            checked={errorOn}
            onChange={(event) => setErrorOn(event.target.checked)}
          />
          Avisar de erro a partir de
        </label>
        <input
          type="number"
          aria-label="Taxa de erro, em porcentagem"
          min={1}
          max={100}
          required
          disabled={!errorOn}
          value={errorPercent}
          onChange={(event) => setErrorPercent(Number(event.target.value))}
          className={inputCls}
        />
        % das execuções
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <label className="flex items-center gap-1.5">
          <input
            type="checkbox"
            checked={slowOn}
            onChange={(event) => setSlowOn(event.target.checked)}
          />
          Avisar de lentidão quando 95% das respostas passarem de
        </label>
        <input
          type="number"
          aria-label="Tempo de resposta, em segundos"
          min={0.1}
          max={3600}
          step={0.1}
          required
          disabled={!slowOn}
          value={slowSeconds}
          onChange={(event) => setSlowSeconds(Number(event.target.value))}
          className={inputCls}
        />
        s
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <label className="flex items-center gap-1.5">
          Só com
          <input
            type="number"
            aria-label="Mínimo de execuções"
            min={1}
            max={10000}
            required
            value={minRuns}
            onChange={(event) => setMinRuns(Number(event.target.value))}
            className={inputCls}
          />
          execuções ou mais
        </label>
        <label className="flex items-center gap-1.5">
          nos últimos
          <input
            type="number"
            aria-label="Janela, em minutos"
            min={5}
            max={1440}
            required
            value={windowMinutes}
            onChange={(event) => setWindowMinutes(Number(event.target.value))}
            className={inputCls}
          />
          minutos
        </label>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button size="xs" variant="strong" type="submit" disabled={pending}>
          {pending ? "Salvando…" : "Salvar limites"}
        </Button>
        {children}
      </div>
    </form>
  );
}

function useSaveLimits(configId: string | null, onSaved?: () => void) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (limits: Limits) => {
      const result = configId
        ? await client.PUT("/api/v1/alert-thresholds/configs/{config_id}", {
            params: { path: { config_id: configId } },
            body: limits,
          })
        : await client.PUT("/api/v1/alert-thresholds/instance", { body: limits });
      if (!result.data)
        throw new Error(apiErrorMessage(result.error, "Falha ao salvar os limites"));
      return result.data;
    },
    onSuccess: (saved) => {
      queryClient.setQueryData(KEY, saved);
      toast.success("Limites salvos");
      onSaved?.();
    },
  });
}

function useRemoveLimits() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (configId: string) => {
      const result = await client.DELETE("/api/v1/alert-thresholds/configs/{config_id}", {
        params: { path: { config_id: configId } },
      });
      if (!result.data)
        throw new Error(apiErrorMessage(result.error, "Falha ao remover os limites"));
      return result.data;
    },
    onSuccess: (saved) => {
      queryClient.setQueryData(KEY, saved);
      toast.success("Volta a valer o limite da instância");
    },
  });
}

function ErrorText({ error }: { error: Error | null }) {
  if (!error) return null;
  return (
    <p className="text-destructive text-[12px]" role="alert">
      {error.message}
    </p>
  );
}

function ExceptionRow({ limits }: { limits: AgentLimits }) {
  const remove = useRemoveLimits();
  const basePath = BASE_PATH[limits.config_kind as keyof typeof BASE_PATH] ?? BASE_PATH.agent;
  return (
    <li className="flex flex-wrap items-center justify-between gap-2 text-[12px]">
      <span>
        <Link href={`${basePath}/${limits.config_id}`} className="text-accent hover:underline">
          {limits.config_name}
        </Link>
        <span className="text-muted-foreground">: {limitsText(limits)}</span>
      </span>
      <Button
        size="xs"
        variant="muted"
        disabled={remove.isPending}
        aria-label={`Usar o limite da instância em ${limits.config_name}`}
        onClick={() => remove.mutate(limits.config_id)}
      >
        Usar o da instância
      </Button>
      <ErrorText error={remove.error} />
    </li>
  );
}

/** Quando a instância avisa de erro e lentidão, e quem tem limite próprio (ADR-0065). */
export function InstanceAlertLimitsSection() {
  const { data, isError } = useAlertLimits();
  const save = useSaveLimits(null);
  if (isError)
    return (
      <p className="text-destructive text-[13px]" role="alert">
        Falha ao carregar os limites de aviso.
      </p>
    );
  if (!data) return null;
  return (
    <section
      aria-labelledby="alert-limits-title"
      className="border-border bg-card flex flex-col gap-3 rounded border p-3"
    >
      <div>
        <h2 id="alert-limits-title" className="text-foreground text-[13px] font-medium">
          Quando avisar de erro e lentidão
        </h2>
        <p className="text-muted-foreground text-[12px]">
          Vale para todos os agentes, times e workflows sem limite próprio. O aviso sai uma vez por
          hora, ou uma vez por janela quando ela é maior, nos destinos que recebem Pico de erro e
          Respostas lentas.
        </p>
      </div>
      <LimitsForm
        // o formulário remonta com o que a API salvou
        key={limitsText(data.instance)}
        label="Limites da instância"
        limits={data.instance}
        save={save.mutate}
        pending={save.isPending}
      />
      <ErrorText error={save.error} />
      {data.agents.length > 0 && (
        <div className="border-border flex flex-col gap-1.5 border-t pt-2">
          <h3 className="text-foreground text-[12px] font-medium">Com limite próprio</h3>
          <ul aria-label="Limites próprios" className="flex flex-col gap-1.5">
            {data.agents.map((limits) => (
              <ExceptionRow key={limits.config_id} limits={limits} />
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

/** Exceção de um agente, time ou workflow, na aba Desempenho dele. */
export function AgentAlertLimitsSection({ configId }: { configId: string }) {
  const { data } = useAlertLimits();
  const [editing, setEditing] = useState(false);
  const save = useSaveLimits(configId, () => setEditing(false));
  const remove = useRemoveLimits();
  if (!data) return null;
  const own = data.agents.find((limits) => limits.config_id === configId);
  const inUse = own ?? data.instance;
  return (
    <section
      aria-label="Avisos de erro e lentidão"
      className="border-border bg-card flex flex-col gap-2 rounded border px-3 py-2.5"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <span className="text-foreground text-[13px] font-medium">Avisos de erro e lentidão</span>
        <span className="text-muted-foreground text-[12px]">
          {own ? "limite próprio" : "limite da instância"}
        </span>
      </div>
      {editing ? (
        <LimitsForm
          label="Limites próprios"
          limits={inUse}
          save={save.mutate}
          pending={save.isPending}
        >
          <Button size="xs" variant="muted" onClick={() => setEditing(false)}>
            Cancelar
          </Button>
        </LimitsForm>
      ) : (
        <>
          <p className="text-muted-foreground text-[12px] first-letter:uppercase">
            {limitsText(inUse)}.
          </p>
          <div className="flex flex-wrap gap-2">
            <Button size="xs" variant="muted" onClick={() => setEditing(true)}>
              {own ? "Editar limites" : "Definir limite próprio"}
            </Button>
            {own && (
              <Button
                size="xs"
                variant="muted"
                disabled={remove.isPending}
                onClick={() => remove.mutate(configId)}
              >
                Usar o da instância
              </Button>
            )}
          </div>
        </>
      )}
      <ErrorText error={save.error ?? remove.error} />
    </section>
  );
}
