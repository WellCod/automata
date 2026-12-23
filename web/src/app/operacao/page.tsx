"use client";

import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  ArrowRight,
  CalendarX,
  FolderSync,
  MessageSquareX,
  Plug,
  ShieldCheck,
} from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";
import { CatalogHeader } from "@/components/layout/catalog-header";
import { LimitNotice } from "@/components/ui/limit-notice";
import { usePendingApprovals } from "@/lib/api/approvals";
import client from "@/lib/api/client";
import { changedToolsWarning, mcpToolStatus } from "@/lib/mcp-tool-status";
import { resourceLink } from "@/lib/workspace-url";

// teto da API nas listas de falha, repetido nas aprovações
const SECTION_LIMIT = 12;

const dateFormat = new Intl.DateTimeFormat("pt-BR", { dateStyle: "short", timeStyle: "short" });

function Item({ href, name, detail }: { href: string; name: string; detail?: string }) {
  return (
    <li className="border-border border-t">
      <Link
        href={href}
        className="hover:bg-muted focus-visible:ring-ring flex items-center gap-4 px-4 py-3 text-sm focus-visible:ring-2 focus-visible:outline-none focus-visible:ring-inset"
      >
        <span className="min-w-0 flex-1">
          <span className="block font-medium wrap-break-word">{name}</span>
          {detail && <span className="text-muted-foreground block text-xs">{detail}</span>}
        </span>
        <ArrowRight className="text-muted-foreground size-4 shrink-0" aria-hidden />
      </Link>
    </li>
  );
}

function Section({
  title,
  icon,
  empty,
  pending,
  failed,
  count,
  limitNotice,
  action,
  children,
}: {
  title: string;
  icon: ReactNode;
  empty: string;
  pending: boolean;
  failed: boolean;
  count: number;
  limitNotice?: string;
  action?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="border-border bg-card overflow-hidden rounded-lg border">
      <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3">
        <h2 className="flex items-center gap-2 text-sm font-semibold">
          {icon}
          {title}
        </h2>
        {action}
      </div>
      {pending && (
        <p className="text-muted-foreground px-4 pb-3 text-sm" role="status">
          Carregando…
        </p>
      )}
      {failed && (
        <p className="text-destructive px-4 pb-3 text-sm" role="alert">
          Não foi possível carregar esta seção.
        </p>
      )}
      {!pending && !failed && count === 0 && (
        <p className="text-muted-foreground px-4 pb-3 text-sm">{empty}</p>
      )}
      {count > 0 && <ul>{children}</ul>}
      {limitNotice && (
        <div className="border-border border-t px-2">
          <LimitNotice count={count} limit={SECTION_LIMIT}>
            {limitNotice}
          </LimitNotice>
        </div>
      )}
    </section>
  );
}

export default function OperationsPage() {
  const approvals = usePendingApprovals();
  const runs = useQuery({
    queryKey: ["operations", "failed-runs"],
    queryFn: async ({ signal }) => {
      const result = await client.GET("/api/v1/operations/failed-runs", { signal });
      if (result.response.status === 403) return null;
      if (!result.data) throw new Error("Falha ao carregar execuções");
      return result.data;
    },
    refetchInterval: 30_000,
    retry: false,
  });
  const syncs = useQuery({
    queryKey: ["operations", "failed-syncs"],
    queryFn: async ({ signal }) => {
      const result = await client.GET("/api/v1/operations/failed-syncs", { signal });
      if (result.response.status === 403) return null;
      if (!result.data) throw new Error("Falha ao carregar sincronizações");
      return result.data;
    },
    refetchInterval: 30_000,
    retry: false,
  });
  const mcpServers = useQuery({
    queryKey: ["operations", "mcp-changes"],
    queryFn: async ({ signal }) => {
      const result = await client.GET("/api/v1/mcp-servers", { signal });
      if (result.response.status === 403) return null;
      if (!result.data) throw new Error("Falha ao carregar servidores MCP");
      return result.data
        .map((server) => ({ server, changed: mcpToolStatus(server).changed.length }))
        .filter(({ changed }) => changed > 0);
    },
    refetchInterval: 30_000,
    retry: false,
  });

  const stoppedSuites = useQuery({
    queryKey: ["operations", "stopped-suites"],
    queryFn: async ({ signal }) => {
      const result = await client.GET("/api/v1/operations/stopped-suites", { signal });
      if (result.response.status === 403) return null;
      if (!result.data) throw new Error("Falha ao carregar suítes agendadas");
      return result.data;
    },
    refetchInterval: 30_000,
    retry: false,
  });

  const channels = useQuery({
    queryKey: ["operations", "failed-channels"],
    queryFn: async ({ signal }) => {
      const result = await client.GET("/api/v1/operations/failed-channels", { signal });
      if (result.response.status === 403) return null;
      if (!result.data) throw new Error("Falha ao carregar canais");
      return result.data;
    },
    refetchInterval: 30_000,
    retry: false,
  });

  return (
    <main className="mx-auto w-full max-w-4xl px-4 py-6 sm:px-6">
      <CatalogHeader
        title="Caixa de entrada"
        description="Acompanhe aprovações e falhas que precisam de atenção."
      />
      <div className="space-y-4">
        <Section
          title="Aprovações pendentes"
          icon={<ShieldCheck className="text-muted-foreground size-4" aria-hidden />}
          pending={approvals.isPending}
          failed={approvals.isError}
          count={approvals.data?.length ?? 0}
          empty="Nenhuma aprovação pendente."
          action={
            <Link
              href="/aprovacoes"
              className="text-accent inline-flex min-h-6 items-center rounded text-sm hover:underline"
            >
              Ver todas{approvals.data?.length ? ` (${approvals.data.length})` : ""}
            </Link>
          }
        >
          {approvals.data?.slice(0, SECTION_LIMIT).map((item) => (
            <Item
              key={item.run_id}
              href={"/aprovacoes?pendencia=" + encodeURIComponent(item.run_id)}
              name={item.agent_name || "Execução aguardando decisão"}
              detail={dateFormat.format(new Date(item.created_at))}
            />
          ))}
        </Section>
        {runs.data !== null && (
          <Section
            title="Falhas de execução"
            icon={<Activity className="text-muted-foreground size-4" aria-hidden />}
            pending={runs.isPending}
            failed={runs.isError}
            count={runs.data?.length ?? 0}
            limitNotice={`Só as ${SECTION_LIMIT} falhas mais recentes aparecem aqui.`}
            empty="Nenhuma execução falhou nos últimos 7 dias."
            action={<span className="text-muted-foreground text-xs">Últimos 7 dias</span>}
          >
            {runs.data?.map((item) => (
              <Item
                key={item.id}
                href={resourceLink(item.kind, item.config_id) + "?aba=runs&execucao=" + item.id}
                name={item.name}
                detail={dateFormat.format(new Date(item.created_at))}
              />
            ))}
          </Section>
        )}
        {stoppedSuites.data !== null && (
          <Section
            title="Suítes agendadas paradas"
            icon={<CalendarX className="text-muted-foreground size-4" aria-hidden />}
            pending={stoppedSuites.isPending}
            failed={stoppedSuites.isError}
            count={stoppedSuites.data?.length ?? 0}
            limitNotice={`Só as ${SECTION_LIMIT} paradas há mais tempo aparecem aqui.`}
            empty="Nenhuma suíte agendada à espera de aceite."
          >
            {stoppedSuites.data?.map((item) => (
              <Item
                key={item.config_id}
                href={
                  resourceLink(item.kind, item.config_id) +
                  // a mesma aba tem outro nome no time e no workflow
                  (item.kind === "agent" ? "?aba=testes" : "?aba=suite")
                }
                name={item.name}
                detail="Falta o proprietário aceitar as ferramentas que podem alterar dados"
              />
            ))}
          </Section>
        )}
        {channels.data !== null && (
          <Section
            title="Canais que não conseguem enviar"
            icon={<MessageSquareX className="text-muted-foreground size-4" aria-hidden />}
            pending={channels.isPending}
            failed={channels.isError}
            count={channels.data?.length ?? 0}
            empty="Nenhum canal com envio recusado nas últimas 24 horas."
          >
            {channels.data?.map((item) => (
              <Item
                key={item.id}
                href="/canais"
                name={item.name}
                detail={`${item.failures === 1 ? "1 mensagem recusada" : `${item.failures} mensagens recusadas`}${item.last_error ? ` · ${item.last_error}` : ""}`}
              />
            ))}
          </Section>
        )}
        {syncs.data !== null && (
          <Section
            title="Sincronizações com falha"
            icon={<FolderSync className="text-muted-foreground size-4" aria-hidden />}
            pending={syncs.isPending}
            failed={syncs.isError}
            count={syncs.data?.length ?? 0}
            limitNotice={`Só os ${SECTION_LIMIT} conectores com falha mais recente aparecem aqui.`}
            empty="Nenhum conector com falha na última sincronização."
          >
            {syncs.data?.map((item) => (
              <Item
                key={item.id}
                href={"/conhecimento/" + item.base_id + "?aba=conectores&conector=" + item.id}
                name={item.name}
                detail={item.base_name}
              />
            ))}
          </Section>
        )}
        {mcpServers.data !== null && (
          <Section
            title="Ferramentas MCP bloqueadas"
            icon={<Plug className="text-muted-foreground size-4" aria-hidden />}
            pending={mcpServers.isPending}
            failed={mcpServers.isError}
            count={mcpServers.data?.length ?? 0}
            empty="Nenhuma ferramenta em uso mudou de contrato."
          >
            {mcpServers.data?.map(({ server, changed }) => (
              <Item
                key={server.id}
                href="/mcp"
                name={server.name}
                detail={changedToolsWarning(changed)}
              />
            ))}
          </Section>
        )}
      </div>
    </main>
  );
}
