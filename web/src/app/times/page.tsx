"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Users } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useId, useState } from "react";
import client from "@/lib/api/client";
import { fetchAllConfigs } from "@/lib/api/configs";
import { apiErrorMessage } from "@/lib/api/errors";
import { useSuiteStatus } from "@/lib/api/evals";
import { SuiteBadge } from "@/components/suite-badge";
import { ArchivedConfigs } from "@/components/archived-configs";
import { ImportConfig } from "@/components/import-config";
import { CatalogHeader } from "@/components/layout/catalog-header";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/status-badge";
import { useCan } from "@/lib/api/users";

const inputCls =
  "w-full rounded border border-border bg-[var(--input)] px-3 py-1.5 text-[13px] text-foreground placeholder:text-muted-foreground focus:border-accent focus:outline-none";

function NewTeamForm({ onCancel }: { onCancel: () => void }) {
  const id = useId();
  const router = useRouter();
  const queryClient = useQueryClient();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");

  const create = useMutation({
    mutationFn: async () => {
      const result = await client.POST("/api/v1/configs", {
        body: { name: name.trim(), description: description.trim(), kind: "team" },
      });
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao criar time"));
      return result.data!;
    },
    onSuccess: (data) => {
      void queryClient.invalidateQueries({ queryKey: ["configs"] });
      router.push(`/times/${data.id}`);
    },
  });

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        if (name.trim() && description.trim()) create.mutate();
      }}
      className="border-border bg-card flex flex-col gap-3 rounded border p-4"
      aria-label="Novo time"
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
          placeholder="Em que situação usar este time"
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

export default function TeamsPage() {
  const [showNew, setShowNew] = useState(false);
  const canWrite = useCan("configs:write");
  const { data: suites } = useSuiteStatus();
  const { data, isPending, isError } = useQuery({
    queryKey: ["configs", "teams"],
    queryFn: () => fetchAllConfigs({ kind: "team" }, "Falha ao carregar times"),
  });

  return (
    <main className="mx-auto w-full max-w-[88rem] px-4 py-6 sm:px-7 lg:px-10 lg:py-9">
      <CatalogHeader
        title="Times"
        description="Reúna agentes especialistas sob um líder que coordena as respostas."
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
                Novo time
              </Button>
            </div>
          )
        }
      />

      {canWrite && showNew && (
        <div className="mb-5">
          <NewTeamForm onCancel={() => setShowNew(false)} />
        </div>
      )}

      {isPending && <p className="text-muted-foreground text-[13px]">Carregando…</p>}
      {isError && (
        <p className="text-destructive text-[13px]" role="alert">
          Erro ao carregar times.
        </p>
      )}
      {data && data.length === 0 && !showNew && (
        <div className="border-border bg-card flex flex-col items-center gap-3 rounded-lg border border-dashed px-6 py-12 text-center">
          <Users className="text-accent h-5 w-5" aria-hidden />
          <p className="text-foreground text-sm">Nenhum time ainda</p>
          <p className="text-muted-foreground max-w-md text-[13px]">
            Publique os agentes especialistas, crie um time e escolha como o líder coordena:
            delegando, roteando para um só ou consultando todos.
          </p>
        </div>
      )}
      {data && data.length > 0 && (
        <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {data.map((team) => (
            <li key={team.id}>
              <Link
                href={`/times/${team.id}`}
                className="border-border bg-card hover:border-accent/50 focus-visible:ring-ring flex h-full min-w-0 flex-col gap-2 rounded-lg border p-4 transition-colors focus-visible:ring-2 focus-visible:outline-none"
              >
                <span className="text-foreground text-base font-semibold wrap-break-word">
                  {team.name}
                </span>
                <span className="text-muted-foreground line-clamp-2 text-[13px]">
                  {team.description}
                </span>
                <span className="mt-auto flex flex-wrap gap-1 pt-2">
                  {team.current_version ? (
                    <Badge tone="active">v{team.current_version.version_number} ativa</Badge>
                  ) : team.draft_version ? (
                    <Badge tone="pending">Rascunho</Badge>
                  ) : (
                    <Badge tone="neutral">Sem versão</Badge>
                  )}
                  <SuiteBadge status={suites?.get(team.id)} />
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
      <ArchivedConfigs kind="team" />
    </main>
  );
}
