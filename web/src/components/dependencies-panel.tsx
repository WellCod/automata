"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight } from "lucide-react";
import Link from "next/link";
import { Button } from "@/components/ui/button";
import { Badge, type BadgeTone } from "@/components/ui/status-badge";
import client from "@/lib/api/client";
import type { components } from "@/lib/api/schema.d.ts";

type Dependency = components["schemas"]["DependencyLink"];
type Version = NonNullable<Dependency["versions"]>[number];
type Group = { title: string; path: string; items: Dependency[] };

const VERSION: Record<Version, { label: string; tone: BadgeTone }> = {
  current: { label: "Versão ativa", tone: "active" },
  draft: { label: "Rascunho", tone: "neutral" },
  canary: { label: "Canário", tone: "pending" },
};

export function DependencyGroup({
  title,
  path,
  items,
  newTab = false,
}: Group & { newTab?: boolean }) {
  return (
    <section className="space-y-2">
      <h3 className="text-foreground text-sm font-semibold">{title}</h3>
      {items.length === 0 ? (
        <p className="border-border bg-card text-muted-foreground rounded-lg border px-4 py-3 text-sm">
          Nenhum vínculo encontrado.
        </p>
      ) : (
        <ul className="border-border bg-card divide-border divide-y rounded-lg border">
          {items.map((item) => {
            const via = item.via_teams ?? [];
            return (
              <li key={item.id}>
                <Link
                  href={`${path}/${item.id}`}
                  target={newTab ? "_blank" : undefined}
                  rel={newTab ? "noopener noreferrer" : undefined}
                  className="hover:bg-muted focus-visible:ring-ring flex min-h-13 items-center gap-3 rounded-md px-4 py-3 focus-visible:ring-2 focus-visible:outline-none focus-visible:ring-inset"
                >
                  <div className="flex min-w-0 flex-1 flex-wrap items-start justify-between gap-x-4 gap-y-1">
                    <div className="min-w-0">
                      <p className="text-foreground text-sm font-medium wrap-anywhere">
                        {item.name}
                      </p>
                      {via.length > 0 && (
                        <p className="text-muted-foreground mt-1 text-xs wrap-anywhere">
                          {item.direct ? "Uso direto e via " : "Via "}
                          {via.length === 1 ? "time " : "times "}
                          {via.join(", ")}
                        </p>
                      )}
                    </div>
                    <div className="flex flex-wrap gap-1">
                      {(item.versions ?? []).map((version) => (
                        <Badge key={version} tone={VERSION[version].tone} className="text-xs">
                          {VERSION[version].label}
                        </Badge>
                      ))}
                    </div>
                  </div>
                  <ArrowRight className="text-muted-foreground size-4 shrink-0" aria-hidden />
                  {newTab && <span className="sr-only">(abre em nova aba)</span>}
                </Link>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

export function DependenciesPanel({ id, resource }: { id: string; resource: "agent" | "base" }) {
  const query = useQuery({
    queryKey: ["dependencies", resource, id],
    staleTime: 0,
    queryFn: async ({ signal }): Promise<Group[]> => {
      if (resource === "agent") {
        const { data } = await client.GET("/api/v1/configs/{config_id}/dependencies", {
          params: { path: { config_id: id } },
          signal,
        });
        if (!data) throw new Error("Falha ao carregar dependências");
        return [
          { title: "Times", path: "/times", items: data.teams },
          { title: "Workflows", path: "/workflows", items: data.workflows },
        ];
      }
      const { data } = await client.GET("/api/v1/knowledge-bases/{base_id}/dependencies", {
        params: { path: { base_id: id } },
        signal,
      });
      if (!data) throw new Error("Falha ao carregar dependências");
      return [{ title: "Agentes", path: "/agents", items: data }];
    },
  });

  return (
    <div className="space-y-5">
      <header>
        <h2 className="text-foreground text-lg font-semibold">Dependências</h2>
        <p className="text-muted-foreground mt-1 text-sm leading-relaxed">
          {resource === "agent"
            ? "Times e workflows que usam este agente. Os selos indicam onde o vínculo está configurado."
            : "Agentes com esta base vinculada na versão ativa, no rascunho ou no canário."}
        </p>
      </header>
      {query.isPending && (
        <p role="status" className="text-muted-foreground text-sm">
          Carregando dependências…
        </p>
      )}
      {query.isError && (
        <div className="border-border bg-card space-y-2 rounded-lg border p-4">
          <p role="alert" className="text-destructive text-sm">
            Não foi possível carregar as dependências.
          </p>
          <Button variant="muted" onClick={() => void query.refetch()} disabled={query.isFetching}>
            Tentar novamente
          </Button>
        </div>
      )}
      {query.data?.map((group) => (
        <DependencyGroup key={group.path} {...group} />
      ))}
    </div>
  );
}
