"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Workflow } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useId, useState } from "react";
import client from "@/lib/api/client";
import { fetchAllConfigs } from "@/lib/api/configs";
import { apiErrorMessage } from "@/lib/api/errors";
import { SuiteBadge } from "@/components/suite-badge";
import { useSuiteStatus } from "@/lib/api/evals";
import { ArchivedConfigs } from "@/components/archived-configs";
import { ImportConfig } from "@/components/import-config";
import { CatalogHeader } from "@/components/layout/catalog-header";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/status-badge";
import { useCan } from "@/lib/api/users";

const inputCls =
  "w-full rounded border border-border bg-[var(--input)] px-3 py-1.5 text-[13px] text-foreground placeholder:text-muted-foreground focus:border-accent focus:outline-none";

function NewWorkflowForm({ onCancel }: { onCancel: () => void }) {
  const id = useId();
  const router = useRouter();
  const queryClient = useQueryClient();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");

  const create = useMutation({
    mutationFn: async () => {
      const result = await client.POST("/api/v1/configs", {
        body: { name: name.trim(), description: description.trim(), kind: "workflow" },
      });
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao criar workflow"));
      return result.data!;
    },
    onSuccess: (data) => {
      void queryClient.invalidateQueries({ queryKey: ["configs"] });
      router.push(`/workflows/${data.id}`);
    },
  });

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        if (name.trim() && description.trim()) create.mutate();
      }}
      className="border-border bg-card flex flex-col gap-3 rounded border p-4"
      aria-label="Novo workflow"
    >
      <div className="flex flex-col gap-1">
        <label htmlFor={`${id}-name`} className="text-foreground text-[13px] font-medium">
          Nome
        </label>
        <input
          id={`${id}-name`}
          autoFocus
          value={name}
          onChange={(e) => setName(e.target.value)}
          className={inputCls}
        />
      </div>
      <div className="flex flex-col gap-1">
        <label htmlFor={`${id}-desc`} className="text-foreground text-[13px] font-medium">
          Descrição
        </label>
        <input
          id={`${id}-desc`}
          value={description}
          onChange={(e) => setDescription(e.target.value)}
          placeholder="Em que situação usar este workflow"
          className={inputCls}
        />
      </div>
      {create.isError && (
        <p className="text-destructive text-[13px]" role="alert">
          {create.error.message}
        </p>
      )}
      <div className="flex justify-end gap-2">
        <Button onClick={onCancel} variant="muted">
          Cancelar
        </Button>
        <Button
          type="submit"
          disabled={create.isPending || !name.trim() || !description.trim()}
          variant="strong"
        >
          {create.isPending ? "Criando…" : "Criar"}
        </Button>
      </div>
    </form>
  );
}

export default function WorkflowsPage() {
  const [showNew, setShowNew] = useState(false);
  const canWrite = useCan("configs:write");
  const { data: suites } = useSuiteStatus();
  const { data, isPending, isError } = useQuery({
    queryKey: ["configs", "workflows"],
    queryFn: () => fetchAllConfigs({ kind: "workflow" }, "Falha ao carregar workflows"),
  });

  return (
    <main className="mx-auto w-full max-w-[88rem] px-4 py-6 sm:px-7 lg:px-10 lg:py-9">
      <CatalogHeader
        title="Workflows"
        description="Organize agentes e times em etapas, com condições e caminhos em paralelo."
        action={
          canWrite && (
            <div className="flex flex-wrap justify-end gap-2">
              <ImportConfig />
              <Button
                onClick={() => setShowNew(true)}
                variant={showNew ? "muted" : "strong"}
                className="h-10"
                aria-expanded={showNew}
              >
                <Plus aria-hidden />
                Novo workflow
              </Button>
            </div>
          )
        }
      />

      {canWrite && showNew && (
        <div className="mb-5">
          <NewWorkflowForm onCancel={() => setShowNew(false)} />
        </div>
      )}

      {isPending && <p className="text-muted-foreground text-[13px]">Carregando…</p>}
      {isError && (
        <p className="text-destructive text-[13px]" role="alert">
          Erro ao carregar workflows.
        </p>
      )}
      {data && data.length === 0 && !showNew && (
        <div className="border-border bg-card flex flex-col items-center gap-3 rounded-lg border border-dashed px-6 py-12 text-center">
          <Workflow className="text-accent h-5 w-5" aria-hidden />
          <p className="text-foreground text-sm">Nenhum workflow ainda</p>
          <p className="text-muted-foreground max-w-md text-[13px]">
            Publique os agentes e times de cada etapa e monte a ordem: triagem, análises em
            paralelo, uma condição e a resposta final.
          </p>
        </div>
      )}
      {data && data.length > 0 && (
        <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {data.map((wf) => (
            <li key={wf.id}>
              <Link
                href={`/workflows/${wf.id}`}
                className="border-border bg-card hover:border-accent/50 focus-visible:ring-ring flex h-full min-w-0 flex-col gap-2 rounded-lg border p-4 transition-colors focus-visible:ring-2 focus-visible:outline-none"
              >
                <span className="text-foreground text-base font-semibold wrap-break-word">
                  {wf.name}
                </span>
                <span className="text-muted-foreground line-clamp-2 text-[13px]">
                  {wf.description}
                </span>
                <span className="mt-auto flex flex-wrap gap-1 pt-2">
                  {wf.current_version ? (
                    <Badge tone="active">v{wf.current_version.version_number} ativa</Badge>
                  ) : wf.draft_version ? (
                    <Badge tone="pending">Rascunho</Badge>
                  ) : (
                    <Badge tone="neutral">Sem versão</Badge>
                  )}
                  <SuiteBadge status={suites?.get(wf.id)} />
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
      <ArchivedConfigs kind="workflow" />
    </main>
  );
}
