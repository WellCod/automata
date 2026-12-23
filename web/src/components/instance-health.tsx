"use client";

import { useQuery } from "@tanstack/react-query";
import client from "@/lib/api/client";
import type { InstancePart } from "@/lib/api/instance";
import { cn } from "@/lib/utils";

const PART_LABELS: Record<InstancePart["key"], string> = {
  database: "Banco de dados",
  poller: "Tarefas agendadas",
  ingest_worker: "Worker de ingestão",
  retention: "Retenção de conversas",
  backup: "Backup",
  queue: "Fila de execuções",
  channels: "Canais",
  audit_export: "Envio da trilha de auditoria",
  models: "Modelos em uso",
};

const STATUS: Record<InstancePart["status"], { label: string; dot: string }> = {
  ok: { label: "Funcionando", dot: "bg-accent" },
  attention: { label: "Atenção", dot: "bg-amber-500" },
  failing: { label: "Com falha", dot: "bg-destructive" },
  off: { label: "Desligado", dot: "bg-muted-foreground/40" },
};

const dateFormat = new Intl.DateTimeFormat("pt-BR", { dateStyle: "short", timeStyle: "short" });

/** Situação de cada parte e a última vez em que ela funcionou. Só leitura. */
export function InstanceHealth() {
  const { data, isPending, isError } = useQuery({
    queryKey: ["instance", "health"],
    queryFn: async () => {
      const result = await client.GET("/api/v1/instance/health");
      if (!result.data) throw new Error("Falha ao carregar a saúde da instância");
      return result.data;
    },
    refetchInterval: 30_000,
    retry: false,
  });
  return (
    <section
      aria-labelledby="health-title"
      className="border-border bg-card overflow-hidden rounded-lg border"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2 px-4 py-3">
        <h2 id="health-title" className="text-sm font-semibold">
          Situação das partes
        </h2>
        {data && (
          <span className="text-muted-foreground text-xs">
            Versão {data.version} · migration {data.migration ?? "desconhecida"} · conferido em{" "}
            {dateFormat.format(new Date(data.checked_at))}
          </span>
        )}
      </div>
      {isPending && (
        <p role="status" className="text-muted-foreground px-4 pb-3 text-sm">
          Carregando…
        </p>
      )}
      {isError && (
        <p role="alert" className="text-destructive px-4 pb-3 text-sm">
          Não foi possível atualizar a saúde da instância. Só owners têm acesso.
        </p>
      )}
      {data && (
        <ul>
          {data.parts.map((part) => (
            <li
              key={part.key}
              className="border-border grid grid-cols-[minmax(0,1fr)_auto] gap-x-4 gap-y-0.5 border-t px-4 py-3 text-sm"
            >
              <span className="font-medium">{PART_LABELS[part.key]}</span>
              <span className="flex items-center gap-2">
                <span
                  className={cn("size-2 shrink-0 rounded-full", STATUS[part.status].dot)}
                  aria-hidden
                />
                {STATUS[part.status].label}
              </span>
              <span className="text-muted-foreground col-span-2 text-xs wrap-break-word">
                {part.message}
                {/* o banco responde agora: a hora dele é sempre a da consulta */}
                {part.key !== "database" && part.last_ok_at && (
                  <> Funcionou pela última vez em {dateFormat.format(new Date(part.last_ok_at))}.</>
                )}
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
