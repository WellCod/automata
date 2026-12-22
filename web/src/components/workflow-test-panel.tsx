"use client";

import { useQueryClient } from "@tanstack/react-query";
import {
  Bot,
  CheckCircle2,
  GitBranch,
  Loader2,
  Repeat,
  ShieldAlert,
  Split,
  XCircle,
} from "lucide-react";
import { useState } from "react";
import { decideWorkflowStep, type StepDecision } from "@/lib/api/approvals";
import { StepReviewActions } from "@/components/step-review-actions";
import { CompareRuns, type ComparisonVersions } from "@/components/compare-runs";
import { blockLabel } from "@/lib/guardrail-labels";
import { fetchWithSession } from "@/lib/session";
import { readSse } from "@/lib/sse";
import {
  applyContinue,
  applyEvent,
  EMPTY_PROGRESS,
  type ProgressKind,
  type ProgressStatus,
  type WorkflowProgress,
} from "@/lib/workflow-progress";
import { Button } from "@/components/ui/button";
import { failureText } from "@/lib/run-failure";

interface Props {
  workflowId: string;
  draftVersionId?: string;
  hasCurrentVersion?: boolean;
  comparison?: ComparisonVersions;
}

const KIND_ICON: Record<ProgressKind, typeof Bot> = {
  step: Bot,
  parallel: Split,
  condition: GitBranch,
  router: GitBranch,
  loop: Repeat,
};

const STATUS_ICON: Record<ProgressStatus, React.ReactNode> = {
  running: <Loader2 className="text-accent h-3.5 w-3.5 shrink-0 animate-spin" aria-hidden />,
  done: (
    <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-green-600 dark:text-green-500" aria-hidden />
  ),
  error: <XCircle className="text-destructive h-3.5 w-3.5 shrink-0" aria-hidden />,
  blocked: <ShieldAlert className="h-3.5 w-3.5 shrink-0 text-amber-400" aria-hidden />,
};

const STATUS_LABEL: Record<ProgressStatus, string> = {
  running: "rodando",
  done: "concluída",
  error: "falhou",
  blocked: "bloqueada",
};

export function WorkflowTestPanel({
  workflowId,
  draftVersionId,
  hasCurrentVersion = true,
  comparison,
}: Props) {
  const queryClient = useQueryClient();
  const [progress, setProgress] = useState<WorkflowProgress>(EMPTY_PROGRESS);
  const [input, setInput] = useState("");
  const [message, setMessage] = useState("");
  const [useDraft, setUseDraft] = useState(false);
  const runsDraft = Boolean(draftVersionId) && (useDraft || !hasCurrentVersion);
  const [failure, setFailure] = useState<string | null>(null);
  const running = progress.status === "running";
  const [deciding, setDeciding] = useState(false);

  // decisão da revisão humana retoma o run pausado; a resposta do continue vem inteira, sem stream
  async function decide(decision: StepDecision) {
    if (!progress.runId) return;
    setDeciding(true);
    setFailure(null);
    try {
      const output = await decideWorkflowStep(
        workflowId,
        progress.runId,
        progress.sessionId,
        decision,
      );
      setProgress((current) => applyContinue(current, output));
    } catch (e) {
      setFailure(e instanceof Error ? e.message : "Falha ao registrar a decisão.");
    } finally {
      setDeciding(false);
      void queryClient.invalidateQueries({ queryKey: ["runs", workflowId] });
      void queryClient.invalidateQueries({ queryKey: ["approvals"] });
    }
  }

  async function send() {
    const text = input.trim();
    if (!text || running || progress.status === "paused") return;
    setInput("");
    setMessage(text);
    setFailure(null);
    // cada mensagem é um run novo; a sessão segue para o histórico do workflow
    const sessionId = progress.sessionId;
    // cópia local do progresso: o setProgress é assíncrono e cada evento precisa do estado anterior
    let state: WorkflowProgress = { ...EMPTY_PROGRESS, status: "running", sessionId };
    setProgress(state);

    const form = new FormData();
    form.append("message", text);
    form.append("stream", "true");
    if (sessionId) form.append("session_id", sessionId);
    if (runsDraft) {
      form.append("factory_input", JSON.stringify({ version_id: draftVersionId }));
    }
    try {
      const response = await fetchWithSession(`/api/workflows/${workflowId}/runs`, {
        method: "POST",
        body: form,
      });
      if (!response.ok || !response.body) throw new Error(await failureText(response));
      for await (const sseEvent of readSse(response.body)) {
        state = applyEvent(state, sseEvent);
        setProgress(state);
      }
      // stream que fecha sem WorkflowCompleted nem WorkflowError
      if (state.status === "running") setProgress({ ...state, status: "done" });
    } catch (e) {
      setFailure(e instanceof Error && e.message ? e.message : "Erro ao executar o workflow.");
      setProgress((current) => ({ ...current, status: "error" }));
    } finally {
      void queryClient.invalidateQueries({ queryKey: ["runs", workflowId] });
    }
  }

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-foreground text-[13px] font-medium">Modo teste</h2>
        {comparison && <CompareRuns configId={workflowId} kind="workflows" versions={comparison} />}
      </div>
      {!hasCurrentVersion && (
        <p className="text-muted-foreground text-[13px]">
          {draftVersionId
            ? "Sem versão publicada: o teste roda o último rascunho."
            : "Salve um rascunho para testar."}
        </p>
      )}
      {draftVersionId && hasCurrentVersion && (
        <label className="text-muted-foreground flex items-center gap-2 text-[13px]">
          <input
            type="checkbox"
            checked={useDraft}
            onChange={(e) => setUseDraft(e.target.checked)}
            className="h-3.5 w-3.5 accent-[var(--accent)]"
          />
          Testar rascunho
        </label>
      )}

      <div className="flex gap-2">
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && void send()}
          placeholder="Mensagem de entrada do workflow…"
          aria-label="Mensagem para o workflow"
          disabled={running}
          className="border-border text-foreground placeholder:text-muted-foreground focus:border-accent flex-1 rounded border bg-[var(--input)] px-3 py-1.5 text-[13px] transition-colors focus:outline-none disabled:opacity-40"
        />
        <Button onClick={() => void send()} disabled={running || !input.trim()} variant="strong">
          {running ? "…" : "Rodar"}
        </Button>
      </div>

      {message && (
        <p className="text-muted-foreground text-[12px]">
          Entrada: <span className="text-foreground">{message}</span>
        </p>
      )}

      {progress.steps.length > 0 && (
        <ol aria-label="Progresso das etapas" aria-busy={running} className="flex flex-col gap-1">
          {progress.steps.map((step) => {
            const Icon = KIND_ICON[step.kind];
            return (
              <li
                key={step.id}
                aria-label={`${step.name}: ${STATUS_LABEL[step.status]}`}
                className="border-border bg-card flex flex-col gap-0.5 rounded border px-2.5 py-1.5"
                style={{ marginLeft: `${step.depth * 12}px` }}
              >
                <div className="flex items-center gap-1.5 text-[12px]">
                  {STATUS_ICON[step.status]}
                  <Icon className="text-muted-foreground h-3 w-3 shrink-0" aria-hidden />
                  <span className="text-foreground font-medium">{step.name}</span>
                  {step.who && <span className="text-muted-foreground truncate">· {step.who}</span>}
                </div>
                {step.detail && (
                  <span
                    className={`text-[11px] ${
                      step.status === "error"
                        ? "text-destructive"
                        : step.status === "blocked"
                          ? "text-amber-400"
                          : "text-muted-foreground"
                    }`}
                  >
                    {step.status === "blocked"
                      ? `bloqueada · ${blockLabel(step.detail)}`
                      : step.detail}
                  </span>
                )}
                {step.output && (
                  <p
                    title={step.output}
                    className="text-muted-foreground line-clamp-2 text-[11px] whitespace-pre-wrap"
                  >
                    {step.output}
                  </p>
                )}
              </li>
            );
          })}
        </ol>
      )}

      {progress.status === "paused" && progress.pending && (
        <div
          role="group"
          aria-label="Revisão humana"
          className="flex flex-col gap-1.5 rounded border border-amber-500/50 p-2.5 text-[12px]"
        >
          <p className="text-foreground">
            <strong>{progress.pending.stepName}</strong>
            {progress.pending.when === "loop"
              ? " terminou uma volta: siga ou peça outra."
              : progress.pending.when === "after"
                ? " terminou e espera aprovação da saída."
                : " espera confirmação para rodar."}
          </p>
          {progress.pending.message && (
            <p className="text-muted-foreground">{progress.pending.message}</p>
          )}
          {progress.pending.output && (
            <pre className="border-border bg-muted text-foreground max-h-48 overflow-auto rounded border p-2 whitespace-pre-wrap">
              {progress.pending.output}
            </pre>
          )}
          <StepReviewActions
            key={`${progress.pending.stepName}-${progress.pending.output ?? ""}`}
            when={progress.pending.when}
            output={progress.pending.output}
            busy={deciding}
            size="xs"
            onDecide={(decision) => void decide(decision)}
          />
        </div>
      )}

      {progress.status === "done" && progress.final && (
        <div className="flex flex-col gap-0.5" role="status">
          <span className="text-muted-foreground text-[11px]">Resposta final</span>
          <div className="border-border bg-background text-foreground rounded border px-3 py-1.5 text-[13px] whitespace-pre-wrap">
            {progress.final}
          </div>
        </div>
      )}

      {(progress.error || failure) && (
        <p className="text-destructive text-[13px]" role="alert">
          {progress.error ?? failure}
        </p>
      )}
    </div>
  );
}
