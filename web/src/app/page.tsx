"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, ChevronLeft, ChevronRight, Plus, Search, SearchX } from "lucide-react";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { AgentCard } from "@/components/agent-card";
import { FirstAgent } from "@/components/first-agent";
import { CatalogHeader } from "@/components/layout/catalog-header";
import { Button } from "@/components/ui/button";
import client from "@/lib/api/client";
import { apiErrorMessage } from "@/lib/api/errors";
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

function NewAgentForm({ onCancel }: { onCancel: () => void }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");

  const create = useMutation({
    mutationFn: async ({ agentName, summary }: { agentName: string; summary: string }) => {
      const result = await client.POST("/api/v1/configs", {
        body: { name: agentName, description: summary || agentName, kind: "agent" },
      });
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao criar agente"));
      return result.data!;
    },
    onSuccess: (data) => {
      void queryClient.invalidateQueries({ queryKey: ["configs"] });
      router.push("/agents/" + data.id);
    },
  });

  return (
    <form
      id="new-agent-form"
      aria-label="Novo agente"
      onSubmit={(event) => {
        event.preventDefault();
        if (name.trim() && !create.isPending) {
          create.mutate({ agentName: name.trim(), summary: description.trim() });
        }
      }}
      className="border-border bg-card mb-5 space-y-3 rounded-lg border p-4"
    >
      <div>
        <h2 className="text-foreground text-base font-semibold">Novo agente</h2>
        <p id="new-agent-help" className="text-muted-foreground mt-1 text-sm">
          Na próxima tela você escolhe o modelo e escreve o prompt.
        </p>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="flex min-w-0 flex-col gap-1.5">
          <label htmlFor="agent-name" className="text-sm font-medium">
            Nome do agente
          </label>
          <input
            id="agent-name"
            aria-describedby="new-agent-help"
            autoFocus
            required
            value={name}
            onChange={(event) => setName(event.target.value)}
            placeholder="Ex. Atendimento ao cliente"
            className="border-border bg-input focus-visible:ring-ring h-10 w-full rounded-md border px-3 text-sm outline-none focus-visible:ring-2"
            disabled={create.isPending}
          />
        </div>
        <div className="flex min-w-0 flex-col gap-1.5">
          <label htmlFor="new-agent-description" className="text-sm font-medium">
            Descrição <span className="text-muted-foreground font-normal">(opcional agora)</span>
          </label>
          <input
            id="new-agent-description"
            value={description}
            onChange={(event) => setDescription(event.target.value)}
            placeholder="Ex. Acompanha entregas e orienta sobre trocas"
            className="border-border bg-input focus-visible:ring-ring h-10 w-full rounded-md border px-3 text-sm outline-none focus-visible:ring-2"
            disabled={create.isPending}
          />
        </div>
      </div>
      <div className="flex flex-wrap items-center justify-end gap-2">
        <Button
          type="button"
          onClick={onCancel}
          disabled={create.isPending}
          variant="muted"
          className="h-10"
        >
          Cancelar
        </Button>
        <Button
          type="submit"
          disabled={create.isPending || !name.trim()}
          variant="strong"
          className="h-10"
        >
          {create.isPending ? "Criando…" : "Continuar para configuração"}
          <ArrowRight aria-hidden />
        </Button>
      </div>
      {create.isError && (
        <p className="text-destructive text-sm" role="alert">
          {create.error.message}
        </p>
      )}
    </form>
  );
}

export default function AgentsPage() {
  const [page, setPage] = useState(1);
  const [q, setQ] = useState("");
  const [status, setStatus] = useState<StatusFilter>("");
  const [showNew, setShowNew] = useState(false);
  const newAgentButton = useRef<HTMLButtonElement>(null);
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
      <CatalogHeader
        title="Agentes"
        description="Configure instruções, teste respostas e publique versões dos seus agentes."
        action={
          canWrite && (
            <Button
              ref={newAgentButton}
              onClick={() => setShowNew(true)}
              variant={showNew ? "muted" : "strong"}
              className="h-10"
              aria-expanded={showNew}
              aria-controls={showNew ? "new-agent-form" : undefined}
            >
              <Plus aria-hidden />
              Novo agente
            </Button>
          )
        }
      />

      {canWrite && showNew && (
        <NewAgentForm
          onCancel={() => {
            setShowNew(false);
            newAgentButton.current?.focus();
          }}
        />
      )}

      {!isNewInstance && (
        <div className="mb-4 flex flex-wrap gap-2">
          <div className="relative min-w-0 flex-[1_1_16rem]">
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
              className="border-border bg-input text-foreground placeholder:text-muted-foreground focus-visible:ring-ring dark:border-muted-foreground/55 h-10 w-full rounded-md border pr-3 pl-9 text-sm outline-none focus-visible:ring-2"
            />
          </div>
          <select
            aria-label="Filtrar por versão"
            value={status}
            onChange={(event) => {
              setStatus(event.target.value as StatusFilter);
              setPage(1);
            }}
            className="border-border bg-input text-foreground focus-visible:ring-ring dark:border-muted-foreground/55 h-10 grow rounded-md border px-3 text-sm outline-none focus-visible:ring-2 sm:grow-0"
          >
            <option value="">Todas as versões</option>
            <option value="published">Com versão ativa</option>
            <option value="draft">Com rascunho</option>
          </select>
        </div>
      )}

      <p className="text-muted-foreground mb-3 text-sm empty:mb-0" role="status">
        {data && !isNewInstance && (
          <>
            {data.total} {data.total === 1 ? "agente" : "agentes"}
          </>
        )}
      </p>

      {isPending ? (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3 motion-reduce:[&>*]:animate-none">
          <span className="sr-only">Carregando…</span>
          {Array.from({ length: 6 }, (_, index) => (
            <div
              key={index}
              className="border-border bg-card h-40 animate-pulse rounded-lg border"
            />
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
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {data.items.map((agent) => (
            <AgentCard key={agent.id} agent={agent} suite={suites?.get(agent.id)} canRun={canRun} />
          ))}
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
    </main>
  );
}
