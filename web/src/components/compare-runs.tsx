"use client";

import { Dialog } from "@base-ui/react/dialog";
import { Columns2 } from "lucide-react";
import Link from "next/link";
import { useEffect, useId, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Badge, type BadgeTone } from "@/components/ui/status-badge";
import { formatDuration } from "@/lib/format";
import { formatUsd, useInstance } from "@/lib/instance";
import {
  compareVersion,
  type ComparisonKind,
  type ComparisonResult,
  type ComparisonVersion,
} from "@/lib/run-comparison";

export type ComparisonVersions = { current: ComparisonVersion; draft: ComparisonVersion };
type Side = keyof ComparisonVersions;
type Comparison = {
  versions: ComparisonVersions;
  message: string;
  results: Record<Side, ComparisonResult | null>;
};

const SIDES = ["current", "draft"] as const;
const LABELS: Record<Side, string> = { current: "Versão ativa", draft: "Rascunho salvo" };
const STATUS: Record<ComparisonResult["status"], { label: string; tone: BadgeTone }> = {
  done: { label: "Concluída", tone: "active" },
  paused: { label: "Aguardando revisão", tone: "pending" },
  blocked: { label: "Bloqueada", tone: "pending" },
  error: { label: "Falhou", tone: "danger" },
  cancelled: { label: "Interrompida", tone: "neutral" },
};

function ResultCard({
  side,
  version,
  result,
  brlPerUsd,
}: {
  side: Side;
  version: ComparisonVersion;
  result: ComparisonResult | null;
  brlPerUsd: number | null;
}) {
  return (
    <section aria-label={LABELS[side]} className="border-border bg-card min-w-0 rounded-lg border">
      <header className="border-border flex flex-wrap items-center justify-between gap-2 border-b px-4 py-3">
        <h3 className="text-foreground font-semibold">
          {LABELS[side]}{" "}
          <span className="text-muted-foreground font-normal">v{version.version_number}</span>
        </h3>
        {result ? (
          <Badge tone={STATUS[result.status].tone} className="text-xs">
            {STATUS[result.status].label}
          </Badge>
        ) : (
          <span className="text-muted-foreground text-xs" role="status">
            Executando…
          </span>
        )}
      </header>
      {result && (
        <div className="space-y-4 p-4">
          <dl className="grid grid-cols-2 gap-3 text-sm">
            <div>
              <dt className="text-muted-foreground text-xs">
                {result.observedTime ? "Tempo no navegador" : "Tempo"}
              </dt>
              <dd className="mt-1 font-semibold tabular-nums">
                {result.duration == null ? "Indisponível" : formatDuration(result.duration)}
              </dd>
            </div>
            <div>
              <dt className="text-muted-foreground text-xs">Custo registrado</dt>
              <dd className="mt-1 font-semibold tabular-nums">
                {result.cost == null ? "Indisponível" : formatUsd(result.cost, brlPerUsd, 6)}
              </dd>
            </div>
          </dl>
          <div>
            <h4 className="mb-1.5 font-medium">Resposta</h4>
            <div
              tabIndex={0}
              className="border-border bg-background focus-visible:ring-ring max-h-64 overflow-auto rounded-md border p-3 leading-relaxed wrap-anywhere whitespace-pre-wrap focus-visible:ring-2 focus-visible:outline-none"
            >
              {result.response || <span className="text-muted-foreground">Nenhuma resposta.</span>}
            </div>
            {result.detail && (
              <p
                className={
                  result.status === "error" ? "text-destructive mt-2" : "text-muted-foreground mt-2"
                }
              >
                {result.status === "paused" ? (
                  <>
                    A execução aguarda revisão em{" "}
                    <Link href="/aprovacoes" target="_blank" className="text-accent underline">
                      Aprovações
                    </Link>
                    .
                  </>
                ) : (
                  result.detail
                )}
              </p>
            )}
          </div>
          <div>
            <h4 className="mb-1.5 font-medium">Ferramentas chamadas</h4>
            {result.tools.length === 0 ? (
              <p className="text-muted-foreground">Nenhuma chamada registrada.</p>
            ) : (
              <ol className="text-muted-foreground list-decimal space-y-1 pl-5 wrap-anywhere">
                {result.tools.map((tool, index) => (
                  <li key={index}>{tool}</li>
                ))}
              </ol>
            )}
          </div>
        </div>
      )}
    </section>
  );
}

export function CompareRuns({
  configId,
  kind,
  versions,
  inline = false,
  disabled = false,
  onRunningChange,
}: {
  configId: string;
  kind: ComparisonKind;
  versions: ComparisonVersions;
  inline?: boolean;
  disabled?: boolean;
  onRunningChange?: (running: boolean) => void;
}) {
  const [isOpen, setIsOpen] = useState(false);
  const [message, setMessage] = useState("");
  const [comparison, setComparison] = useState<Comparison | null>(null);
  const [running, setRunning] = useState(false);
  const controller = useRef<AbortController | null>(null);
  const runIds = useRef(new Set<string>());
  const input = useRef<HTMLTextAreaElement>(null);
  const inputId = useId();
  const { brl_per_usd } = useInstance();

  useEffect(() => {
    return () => {
      if (controller.current) {
        controller.current.abort();
        onRunningChange?.(false);
      }
    };
  }, [onRunningChange]);

  async function start() {
    const text = message.trim();
    if (!text || disabled || controller.current) return;
    const abort = new AbortController();
    controller.current = abort;
    setRunning(true);
    onRunningChange?.(true);
    setComparison({ versions, message: text, results: { current: null, draft: null } });
    try {
      await Promise.all(
        SIDES.map(async (side) => {
          let runId: string | undefined;
          const result = await compareVersion({
            configId,
            kind,
            version: versions[side],
            message: text,
            signal: abort.signal,
            onRunId: (id) => {
              runId = id;
              runIds.current.add(id);
            },
          });
          if (runId) runIds.current.delete(runId);
          setComparison(
            (previous) =>
              previous && {
                ...previous,
                results: { ...previous.results, [side]: result },
              },
          );
        }),
      );
    } finally {
      controller.current = null;
      setRunning(false);
      onRunningChange?.(false);
    }
  }

  function stop() {
    controller.current?.abort();
    for (const id of runIds.current) {
      void fetch(`/api/${kind}/${configId}/runs/${encodeURIComponent(id)}/cancel`, {
        method: "POST",
      }).catch(() => {});
    }
  }

  const body = (
    <>
      <form
        className="space-y-3"
        onSubmit={(event) => {
          event.preventDefault();
          void start();
        }}
      >
        <label htmlFor={inputId} className="block font-medium">
          Mensagem de teste
        </label>
        <textarea
          ref={input}
          id={inputId}
          value={message}
          onChange={(event) => setMessage(event.target.value)}
          rows={2}
          disabled={running || disabled}
          placeholder="Digite a mensagem que as duas versões vão receber."
          className="border-border bg-input focus-visible:ring-ring dark:border-muted-foreground/55 block w-full resize-y rounded-md border px-3 py-2 outline-none focus-visible:ring-2"
        />
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-muted-foreground text-xs">
            As duas execuções podem chamar ferramentas e gerar cobrança.
          </p>
          {running ? (
            <Button type="button" variant="muted" onClick={stop}>
              Parar
            </Button>
          ) : (
            <Button
              type="submit"
              variant={inline ? "accent" : "strong"}
              disabled={disabled || !message.trim()}
            >
              Executar comparação
            </Button>
          )}
        </div>
      </form>
      {comparison && (
        <div className="border-border space-y-3 border-t pt-4">
          {message.trim() !== comparison.message && (
            <p className="text-muted-foreground text-xs wrap-anywhere">
              Mensagem executada: <span className="text-foreground">{comparison.message}</span>
            </p>
          )}
          <div className="grid gap-3 sm:grid-cols-2">
            {SIDES.map((side) => (
              <ResultCard
                key={side}
                side={side}
                version={comparison.versions[side]}
                result={comparison.results[side]}
                brlPerUsd={brl_per_usd}
              />
            ))}
          </div>
        </div>
      )}
    </>
  );

  if (inline) return <div className="space-y-4">{body}</div>;

  return (
    <Dialog.Root
      open={isOpen}
      onOpenChange={(open, event) => {
        if (controller.current && !open) event.cancel();
        else setIsOpen(open);
      }}
    >
      <Dialog.Trigger render={<Button variant="muted" />}>
        <Columns2 aria-hidden /> Comparar versões
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Backdrop className="fixed inset-0 z-40 bg-black/55" />
        <Dialog.Viewport className="fixed inset-0 z-50 grid place-items-center p-3 sm:p-6">
          <Dialog.Popup
            initialFocus={input}
            className="border-border bg-card flex max-h-[calc(100dvh-1.5rem)] w-full max-w-5xl min-w-0 flex-col overflow-hidden rounded-lg border text-sm outline-none sm:max-h-[calc(100dvh-3rem)]"
          >
            <header className="border-border border-b px-4 py-4 sm:px-6">
              <Dialog.Title className="text-lg font-semibold">Comparar versões</Dialog.Title>
              <Dialog.Description className="text-muted-foreground mt-1">
                {comparison
                  ? "Cada execução usa uma sessão nova, sem memória do usuário."
                  : `Versão ativa v${versions.current.version_number} · Rascunho salvo v${versions.draft.version_number}`}
              </Dialog.Description>
            </header>
            <div className="min-h-0 space-y-5 overflow-y-auto overscroll-contain px-4 py-4 sm:px-6">
              {body}
            </div>
            <footer className="border-border flex justify-end border-t px-4 py-3 sm:px-6">
              <Dialog.Close render={<Button variant="muted" disabled={running} />}>
                Fechar
              </Dialog.Close>
            </footer>
          </Dialog.Popup>
        </Dialog.Viewport>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
