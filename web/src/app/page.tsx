"use client";

import { useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, Search, SearchX } from "lucide-react";
import { useRef, useState } from "react";
import { AgentRow } from "@/components/agent-row";
import { FirstAgent } from "@/components/first-agent";
import { ArchivedConfigs } from "@/components/archived-configs";
import { ImportConfig } from "@/components/import-config";
import { SetupNotice } from "@/components/instance-setup";
import { NewAgentDialog } from "@/components/new-agent-dialog";
import { Button } from "@/components/ui/button";
import client from "@/lib/api/client";
import { useSuiteStatus } from "@/lib/api/evals";
import type { components } from "@/lib/api/schema.d.ts";
import { useCan } from "@/lib/api/users";

type StatusFilter = components["schemas"]["ConfigPayloadStatus"] | "";
const PAGE_SIZE = 20;

async function fetchConfigs(page: number, q: string, status: StatusFilter) {
  const result = await client.GET("/api/v1/configs", {
    params: {
      query: {
        page,
        page_size: PAGE_SIZE,
        q: q || undefined,
        status: status || undefined,
        kind: "agent",
      },
    },
  });
  if (result.error) throw new Error("Falha ao carregar agentes");
  return result.data!;
}

export default function AgentsPage() {
  const [page, setPage] = useState(1);
  const [q, setQ] = useState("");
  const [status, setStatus] = useState<StatusFilter>("");
  const searchInput = useRef<HTMLInputElement>(null);
  const canWrite = useCan("configs:write");
  const canRun = useCan("agents:run");

  const { data, isPending, isError, isFetching, refetch } = useQuery({
    queryKey: ["configs", page, q.trim(), status],
    queryFn: () => fetchConfigs(page, q.trim(), status),
  });
  const { data: suites } = useSuiteStatus();
  const totalPages = data ? Math.ceil(data.total / PAGE_SIZE) : 0;
  const hasFilters = Boolean(q.trim() || status);
  const isNewInstance = data?.total === 0 && !hasFilters && page === 1;

  return (
    <main className="mx-auto w-full max-w-[88rem] px-4 py-6 sm:px-7 lg:px-10 lg:py-9">
      <header className="border-border mb-4 grid grid-cols-[minmax(0,1fr)_auto] items-center gap-3 border-b pb-4 xl:grid-cols-[minmax(0,1fr)_auto_auto]">
        <h1 className="text-foreground text-2xl font-semibold tracking-tight">Agentes</h1>
        {!isNewInstance && (
          <div className="col-span-2 row-start-2 flex min-w-0 flex-wrap gap-2 xl:col-span-1 xl:col-start-2 xl:row-start-1">
            <div className="relative min-w-0 flex-[1_1_14rem] xl:w-60">
              <Search
                className="text-muted-foreground pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2"
                aria-hidden
              />
              <input
                ref={searchInput}
                type="search"
                aria-label="Buscar agente"
                placeholder="Buscar por nome ou ID…"
                value={q}
                onChange={(event) => {
                  setQ(event.target.value);
                  setPage(1);
                }}
                className="border-border bg-input text-foreground placeholder:text-muted-foreground focus-visible:ring-ring h-10 w-full rounded-md border pr-3 pl-9 text-sm outline-none focus-visible:ring-2"
              />
            </div>
            <select
              aria-label="Filtrar por versão"
              value={status}
              onChange={(event) => {
                setStatus(event.target.value as StatusFilter);
                setPage(1);
              }}
              className="border-border bg-input text-foreground focus-visible:ring-ring h-10 grow rounded-md border px-3 text-sm outline-none focus-visible:ring-2 sm:grow-0"
            >
              <option value="">Todas as versões</option>
              <option value="published">Com versão ativa</option>
              <option value="draft">Com rascunho</option>
            </select>
          </div>
        )}
        {canWrite && (
          <div className="flex flex-wrap justify-end gap-2">
            <ImportConfig />
            <NewAgentDialog />
          </div>
        )}
      </header>

      <SetupNotice />

      <p className="text-muted-foreground mb-3 text-sm empty:mb-0" role="status">
        {data && !isNewInstance && (
          <>
            {data.total} {data.total === 1 ? "agente" : "agentes"}
          </>
        )}
      </p>

      {isPending ? (
        <div className="border-border bg-card divide-border divide-y rounded-lg border motion-reduce:[&_div]:animate-none">
          <span className="sr-only">Carregando…</span>
          {Array.from({ length: 6 }, (_, index) => (
            <div key={index} className="flex h-14 items-center px-4">
              <div className="bg-muted h-3.5 w-40 animate-pulse rounded" />
            </div>
          ))}
        </div>
      ) : isError ? (
        <div className="border-border bg-card rounded-lg border p-6 text-center text-sm">
          <p className="text-destructive" role="alert">
            Erro ao carregar agentes.
          </p>
          <Button
            variant="muted"
            className="mt-3"
            disabled={isFetching}
            onClick={() => void refetch()}
          >
            Tentar novamente
          </Button>
        </div>
      ) : isNewInstance ? (
        canWrite ? (
          <FirstAgent />
        ) : (
          <div className="border-border bg-card text-muted-foreground rounded-lg border p-10 text-center text-sm">
            Nenhum agente ainda. Quem tem papel de editor cria o primeiro.
          </div>
        )
      ) : data.items.length === 0 ? (
        <div className="border-border bg-card rounded-lg border p-10 text-center">
          <SearchX className="text-muted-foreground mx-auto mb-3 size-6" aria-hidden />
          <p className="text-foreground text-sm font-medium">Nenhum agente encontrado</p>
          {hasFilters ? (
            <Button
              variant="muted"
              className="mt-3"
              onClick={() => {
                setQ("");
                setStatus("");
                setPage(1);
                searchInput.current?.focus();
              }}
            >
              Limpar filtros
            </Button>
          ) : (
            <Button variant="muted" className="mt-3" onClick={() => setPage(1)}>
              Voltar à primeira página
            </Button>
          )}
        </div>
      ) : (
        <div className="border-border bg-card rounded-lg border">
          <table aria-label="Lista de agentes" className="w-full table-fixed text-sm">
            <colgroup>
              <col />
              <col className="w-[34%] sm:w-[32%]" />
              <col className="w-11 sm:w-28" />
            </colgroup>
            <thead className="text-muted-foreground text-left text-xs">
              <tr>
                <th scope="col" className="px-3 py-2.5 font-medium sm:px-4">
                  Agente
                </th>
                <th scope="col" className="px-2 py-2.5 font-medium sm:px-4">
                  Status
                </th>
                <th scope="col">
                  <span className="sr-only">Ações</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((agent) => (
                <AgentRow
                  key={agent.id}
                  agent={agent}
                  suite={suites?.get(agent.id)}
                  canRun={canRun}
                />
              ))}
            </tbody>
          </table>
        </div>
      )}

      {totalPages > 1 && (
        <nav
          aria-label="Páginas de agentes"
          className="text-muted-foreground mt-5 flex items-center justify-end gap-2 text-sm"
        >
          <Button
            size="icon"
            variant="muted"
            className="size-9"
            onClick={() => setPage(page - 1)}
            disabled={page === 1}
            aria-label="Página anterior"
          >
            <ChevronLeft aria-hidden />
          </Button>
          <span>
            {page} de {totalPages}
          </span>
          <Button
            size="icon"
            variant="muted"
            className="size-9"
            onClick={() => setPage(page + 1)}
            disabled={page >= totalPages}
            aria-label="Próxima página"
          >
            <ChevronRight aria-hidden />
          </Button>
        </nav>
      )}
      <ArchivedConfigs kind="agent" />
    </main>
  );
}
