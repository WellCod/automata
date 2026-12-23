"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { Button } from "@/components/ui/button";
import { useUnarchiveConfig } from "@/lib/api/config-lifecycle";
import { fetchAllConfigs } from "@/lib/api/configs";
import type { components } from "@/lib/api/schema.d.ts";
import { useCan } from "@/lib/api/users";

type ConfigKind = components["schemas"]["ConfigKind"];

const PATHS: Record<ConfigKind, string> = {
  agent: "/agents",
  team: "/times",
  workflow: "/workflows",
};

/** Arquivados no fim da lista, recolhidos; não aparece quando não há nenhum. */
export function ArchivedConfigs({ kind }: { kind: ConfigKind }) {
  const canPublish = useCan("configs:publish");
  const unarchive = useUnarchiveConfig();
  const { data: archived } = useQuery({
    queryKey: ["configs", "archived", kind],
    queryFn: () => fetchAllConfigs({ kind, archived: true }, "Falha ao carregar arquivados"),
  });
  if (!archived?.length) return null;

  return (
    <details className="mt-6 text-sm">
      <summary className="text-muted-foreground hover:text-foreground w-fit cursor-pointer py-1">
        Arquivados ({archived.length})
      </summary>
      <ul className="border-border bg-card divide-border mt-2 divide-y rounded-lg border">
        {archived.map((config) => (
          <li key={config.id} className="flex items-center justify-between gap-3 px-4 py-2">
            <Link
              href={`${PATHS[kind]}/${config.id}`}
              className="text-foreground min-w-0 wrap-anywhere hover:underline"
            >
              {config.name}
            </Link>
            {canPublish && (
              <Button
                size="sm"
                variant="muted"
                aria-label={`Desarquivar ${config.name}`}
                disabled={unarchive.isPending}
                onClick={() => unarchive.mutate(config.id)}
              >
                Desarquivar
              </Button>
            )}
          </li>
        ))}
      </ul>
    </details>
  );
}
