"use client";

import { useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import type { SeriesRange } from "@/components/metrics-charts";
import { Button } from "@/components/ui/button";
import { inputClass } from "@/lib/analytics-format";
import client from "@/lib/api/client";
import { setWorkspaceParam, useWorkspaceParam } from "@/lib/workspace-url";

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

export function DateSelector({ token, today }: { token: string; today: string }) {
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

const GROUPS = [
  { kind: "agent", label: "Agentes" },
  { kind: "team", label: "Times" },
  { kind: "workflow", label: "Workflows" },
] as const;

export function ResourceSelector({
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

/** Período e recurso lidos do endereço, iguais no analytics e nos resultados. */
export function usePeriodFilters() {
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
  const resourceParam = useWorkspaceParam("recurso");
  const agentId =
    resourceParam && /^[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$/i.test(resourceParam)
      ? resourceParam
      : undefined;
  return { today, range, token, agentId };
}
