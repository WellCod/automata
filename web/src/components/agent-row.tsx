import { ArrowRight, FlaskConical } from "lucide-react";
import Link from "next/link";
import { SuiteBadge } from "@/components/suite-badge";
import { buttonVariants } from "@/components/ui/button";
import { Badge } from "@/components/ui/status-badge";
import type { components } from "@/lib/api/schema.d.ts";
import { cn } from "@/lib/utils";

type AgentConfig = components["schemas"]["AgentConfigResponse"];

export function AgentRow({
  agent,
  suite,
  canRun,
}: {
  agent: AgentConfig;
  suite?: components["schemas"]["EvalSuiteStatus"];
  canRun: boolean;
}) {
  const href = "/agents/" + agent.id;
  const description = agent.description?.trim();
  const published = agent.current_version;
  const draft = agent.draft_version;

  return (
    <tr className="border-border hover:bg-muted/35 focus-within:bg-muted/35 border-t transition-colors">
      <th scope="row" className="relative px-3 py-3 text-left font-normal sm:px-4">
        <Link
          href={href}
          aria-label={"Abrir " + agent.name}
          className="text-foreground focus-visible:ring-ring inline-flex items-center gap-1.5 rounded-sm text-sm font-semibold wrap-anywhere after:absolute after:inset-0 focus-visible:ring-2 focus-visible:outline-none"
        >
          <span>{agent.name}</span>
          <ArrowRight
            className="text-muted-foreground hidden size-3.5 shrink-0 sm:block"
            aria-hidden
          />
        </Link>
        {description && description !== agent.name && (
          <p className="text-muted-foreground mt-0.5 line-clamp-2 text-xs leading-5 wrap-anywhere">
            {description}
          </p>
        )}
      </th>
      <td className="px-2 py-3 sm:px-4">
        <div className="flex flex-wrap items-center gap-1">
          {published && (
            <Badge tone="active" className="text-xs">
              v{published.version_number} ativa
            </Badge>
          )}
          {draft && (
            <Badge tone="pending" className="text-xs">
              {published ? "Rascunho pendente" : "Rascunho"}
            </Badge>
          )}
          {!published && !draft && (
            <Badge tone="neutral" className="text-xs">
              Sem versão
            </Badge>
          )}
          <SuiteBadge status={suite} />
        </div>
      </td>
      <td className="px-1 py-2 text-right sm:px-3">
        {canRun && (draft || published) && (
          <Link
            href={href + "#testar"}
            aria-label={"Testar " + agent.name}
            className={cn(buttonVariants({ variant: "ghost" }), "size-9 px-0 sm:w-auto sm:px-3")}
          >
            <FlaskConical aria-hidden />
            <span className="hidden sm:inline">Testar</span>
          </Link>
        )}
      </td>
    </tr>
  );
}
