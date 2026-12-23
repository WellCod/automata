import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/status-badge";
import type { components } from "@/lib/api/schema.d.ts";
import { formatDateTime } from "@/lib/format";

type PanelSession = components["schemas"]["SessionResponse"];

/** Sessões abertas de uma conta. A atual não tem botão: para ela existe o Sair. */
export function SessionList({
  sessions,
  onEnd,
  disabled,
}: {
  sessions: PanelSession[];
  onEnd: (sessionId: string) => void;
  disabled: boolean;
}) {
  return (
    <ul aria-label="Sessões abertas" className="border-border bg-card rounded border px-3">
      {sessions.map((session) => (
        <li
          key={session.id}
          className="border-border flex items-start justify-between gap-3 border-b py-2 last:border-b-0"
        >
          <div className="flex min-w-0 flex-col gap-0.5">
            <span className="text-foreground flex flex-wrap items-center gap-2 text-[13px]">
              <span>{session.browser ?? "Navegador desconhecido"}</span>
              {session.current && <Badge tone="active">Esta sessão</Badge>}
            </span>
            <span className="text-muted-foreground text-[11px]">
              entrou em {formatDateTime(session.started_at)}, último uso em{" "}
              {formatDateTime(session.last_used_at)}
              {session.ip && <>, rede {session.ip}</>}
            </span>
          </div>
          {!session.current && (
            <Button
              size="xs"
              variant="subtleDestructive"
              disabled={disabled}
              aria-label={`Encerrar ${session.browser ?? "navegador desconhecido"}`}
              onClick={() => onEnd(session.id)}
            >
              Encerrar
            </Button>
          )}
        </li>
      ))}
    </ul>
  );
}
