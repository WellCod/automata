import { ArrowRight, Bot, FlaskConical } from "lucide-react";
import Link from "next/link";
import { SuiteBadge } from "@/components/suite-badge";
import { buttonVariants } from "@/components/ui/button";
import { Badge } from "@/components/ui/status-badge";
import type { components } from "@/lib/api/schema.d.ts";
import { cn } from "@/lib/utils";

type AgentConfig = components["schemas"]["AgentConfigResponse"];

export function AgentCard({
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
    <article className="border-border bg-card hover:border-accent/50 focus-within:border-accent/50 relative flex min-w-0 flex-col rounded-lg border transition-[border-color]">
      <div className="flex flex-1 flex-col gap-3 p-4">
        <div className="flex items-start gap-3">
          <span className="bg-muted text-muted-foreground flex size-9 shrink-0 items-center justify-center rounded-md">
            <Bot className="size-4" aria-hidden />
          </span>
          <div className="min-w-0 flex-1">
            <h2 className="text-foreground text-base leading-6 font-semibold wrap-break-word">
              <Link
                href={href}
                aria-label={"Abrir " + agent.name}
                className="focus-visible:ring-ring rounded-sm after:absolute after:inset-0 after:rounded-lg focus-visible:ring-2 focus-visible:outline-none"
              >
                {agent.name}
              </Link>
            </h2>
            {description && description !== agent.name && (
              <p className="text-muted-foreground mt-1 line-clamp-2 text-sm leading-5 wrap-break-word">
                {description}
              </p>
            )}
          </div>
          <ArrowRight className="text-muted-foreground mt-1.5 size-4 shrink-0" aria-hidden />
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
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
      </div>
      {canRun && (draft || published) && (
        <div className="border-border flex border-t px-3 py-1.5">
          <Link
            href={href + "#testar"}
            aria-label={"Testar " + agent.name}
            className={cn(buttonVariants({ variant: "ghost" }), "relative z-10 h-9")}
          >
            <FlaskConical aria-hidden />
            Testar agente
          </Link>
        </div>
      )}
    </article>
  );
}
