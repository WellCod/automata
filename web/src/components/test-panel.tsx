"use client";

import { useRef, useState } from "react";
import { fetchWithSession } from "@/lib/session";
import { type KnowledgeSource, mergeSources, sourcesFromTool } from "@/lib/knowledge-sources";
import { blockLabel, CHECK_ERROR_TYPES } from "@/lib/guardrail-labels";
import { readSse } from "@/lib/sse";
import { Button } from "@/components/ui/button";
import { failureText, MCP_UNAVAILABLE } from "@/lib/run-failure";
import {
  appendToolDecisions,
  type PendingToolCall,
  type PendingToolExecution,
} from "@/lib/api/approvals";
import { RateRun } from "@/components/run-feedback";
import { CompareRuns, type ComparisonVersions } from "@/components/compare-runs";

interface ChatMessage {
  id: number;
  role: "user" | "assistant";
  content: string;
  // documentos das bases de conhecimento consultadas para esta resposta
  sources?: KnowledgeSource[];
  // regra de guardrail que barrou a mensagem ou a resposta (ADR-0013)
  blockedBy?: string;
  // run que terminou com esta resposta: a partir daí ela pode ser avaliada
  ratedRunId?: string;
}

interface PausedRun {
  runId: string;
  calls: PendingToolCall[];
}

interface Props {
  agentId: string;
  draftVersionId?: string;
  // sem versão publicada, o modo teste roda o rascunho (Fase 51)
  hasCurrentVersion?: boolean;
  defaultOpen?: boolean;
  // time usa as rotas /teams e eventos TeamRun*; membros aparecem no rastro
  kind?: "agent" | "team";
  memberNames?: Record<string, string>;
  comparison?: ComparisonVersions;
}

interface TraceStep {
  id: number;
  text: string;
}

interface ToolEventData {
  tool_name?: string | null;
  tool_args?: Record<string, unknown> | null;
  result?: unknown;
}

function describeTool(tool: ToolEventData | undefined, names: Record<string, string>): string {
  const args = tool?.tool_args ?? {};
  if (tool?.tool_name === "delegate_task_to_member") {
    const member = String(args.member_id ?? "");
    return `Delegou a ${names[member] ?? member}: ${String(args.task ?? "")}`;
  }
  if (tool?.tool_name === "delegate_task_to_members") {
    return `Delegou a todos: ${String(args.task ?? "")}`;
  }
  return `Chamou ${tool?.tool_name ?? "tool"}`;
}

/** Chamadas do evento de pausa que ainda esperam decisão, do componente ou de um membro. */
function pendingCalls(data: Record<string, unknown>, kind: "agent" | "team"): PendingToolCall[] {
  // no time, `tools` só traz as do líder: a do membro vem no requisito dele
  const calls: PendingToolCall[] =
    kind === "team"
      ? ((data.requirements as Record<string, unknown>[] | undefined) ?? []).map((requirement) => ({
          execution: (requirement.tool_execution ?? {}) as PendingToolExecution,
          requirement,
        }))
      : ((data.tools as PendingToolExecution[] | undefined) ?? []).map((execution) => ({
          execution,
        }));
  return calls.filter(
    ({ execution }) => execution.requires_confirmation && execution.confirmed == null,
  );
}

export function TestPanel({
  agentId,
  draftVersionId,
  hasCurrentVersion = true,
  defaultOpen = false,
  kind = "agent",
  memberNames = {},
  comparison,
}: Props) {
  // rota do BFF e prefixo dos eventos SSE mudam entre agente (RunContent) e time (TeamRunContent)
  const base = kind === "team" ? "teams" : "agents";
  const prefix = kind === "team" ? "Team" : "";
  const [trace, setTrace] = useState<TraceStep[]>([]);
  const [open, setOpen] = useState(defaultOpen);
  const [useDraft, setUseDraft] = useState(false);
  const runsDraft = Boolean(draftVersionId) && (useDraft || !hasCurrentVersion);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [isRunning, setIsRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [paused, setPaused] = useState<PausedRun | null>(null);
  // refs e não estado: são lidos e trocados dentro do laço do stream, sem re-render
  // sessão mantida entre mensagens para o agente lembrar a conversa; "Limpar" zera
  const sessionIdRef = useRef<string | null>(null);
  // run em andamento, para o botão Parar pedir o cancelamento no AgentOS
  const runIdRef = useRef<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  // chave crescente das mensagens e dos passos do rastro
  const nextId = useRef(0);

  // o texto do stream chega em pedaços e vai para a última mensagem, a do agente
  function appendToLast(text: string) {
    setMessages((prev) => {
      const copy = [...prev];
      const last = copy[copy.length - 1];
      copy[copy.length - 1] = { ...last, content: last.content + text };
      return copy;
    });
  }

  function allowRating(runId: string) {
    setMessages((prev) => {
      const last = prev[prev.length - 1];
      if (!last || last.role !== "assistant") return prev;
      return [...prev.slice(0, -1), { ...last, ratedRunId: runId }];
    });
  }

  function addSources(tool: ToolEventData | undefined) {
    const found = sourcesFromTool(tool);
    if (found.length === 0) return;
    setMessages((prev) => {
      const copy = [...prev];
      const last = copy[copy.length - 1];
      if (!last || last.role !== "assistant") return prev;
      copy[copy.length - 1] = { ...last, sources: mergeSources(last.sources ?? [], found) };
      return copy;
    });
  }

  function markBlocked(message: string, rule: string) {
    setMessages((prev) => {
      const copy = [...prev];
      const last = copy[copy.length - 1];
      if (!last || last.role !== "assistant") return prev;
      // na saída o texto já chegou; mantém e só marca
      copy[copy.length - 1] = { ...last, content: last.content || message, blockedBy: rule };
      return copy;
    });
  }

  /** Lê o stream SSE do run e distribui cada evento entre resposta, rastro, pausa e erro. */
  async function consume(response: Response) {
    if (!response.ok || !response.body) throw new Error(await failureText(response));
    for await (const { event, data } of readSse(response.body)) {
      // no time, evento de membro traz a sessão do membro: só a do líder vale para continuar
      if (typeof data.session_id === "string" && (kind !== "team" || !data.agent_id)) {
        sessionIdRef.current = data.session_id;
      }
      const memberEvent = kind === "team" && typeof data.agent_id === "string";
      if (memberEvent) {
        // membro trabalhando: vai para o rastro, não para a resposta do time
        if (event === "ToolCallStarted") {
          const who = memberNames[data.agent_id as string] ?? String(data.agent_name ?? "membro");
          addTrace(`${who}: ${describeTool(data.tool as ToolEventData, memberNames)}`);
        } else if (event === "ToolCallCompleted") {
          addSources(data.tool as ToolEventData);
        }
        continue;
      }
      if (typeof data.run_id === "string" && event === `${prefix}RunStarted`) {
        runIdRef.current = data.run_id;
      }
      if (event === `${prefix}ToolCallStarted`) {
        // agente sozinho também mostra as tools que chamou (UX-05)
        addTrace(describeTool(data.tool as ToolEventData, memberNames));
      } else if (event === `${prefix}ToolCallCompleted`) {
        addSources(data.tool as ToolEventData);
      } else if (event === `${prefix}RunContent` && typeof data.content === "string") {
        appendToLast(data.content);
      } else if (event === `${prefix}RunCompleted` && typeof data.run_id === "string") {
        allowRating(data.run_id);
      } else if (event === `${prefix}RunPaused`) {
        const calls = pendingCalls(data, kind);
        if (typeof data.run_id === "string" && calls.length > 0) {
          setPaused({ runId: data.run_id, calls });
        }
      } else if (
        event === `${prefix}RunError` &&
        typeof data.error_type === "string" &&
        CHECK_ERROR_TYPES.has(data.error_type)
      ) {
        // bloqueio é resposta do agente, não falha: a mensagem configurada aparece no chat
        const extra = (data.additional_data ?? {}) as { rule?: unknown };
        markBlocked(
          typeof data.content === "string" ? data.content : "",
          typeof extra.rule === "string" ? extra.rule : String(data.error_id ?? ""),
        );
      } else if (event === `${prefix}RunError` && data.error_type === MCP_UNAVAILABLE) {
        // nada rodou: como falha da requisição, uma decisão em curso volta para a tela
        throw new Error(typeof data.content === "string" ? data.content : undefined);
      } else if (event === `${prefix}RunError`) {
        setError(typeof data.content === "string" ? data.content : "Erro ao executar agente.");
      }
    }
  }

  function addTrace(text: string) {
    setTrace((prev) => [...prev, { id: nextId.current++, text }]);
  }

  /**
   * Roda uma requisição de stream (mensagem nova ou continue) com o estado de execução e a
   * parada. Devolve false quando ela falhou sem o run ter andado.
   */
  async function run(request: (signal: AbortSignal) => Promise<Response>): Promise<boolean> {
    setIsRunning(true);
    setError(null);
    const controller = new AbortController();
    abortRef.current = controller;
    runIdRef.current = null;
    try {
      await consume(await request(controller.signal));
      return true;
    } catch (e) {
      if (controller.signal.aborted) {
        setError("Execução interrompida.");
        return true;
      }
      setError(e instanceof Error && e.message ? e.message : "Erro ao executar agente.");
      return false;
    } finally {
      abortRef.current = null;
      setIsRunning(false);
    }
  }

  // Parar: avisa o AgentOS para cancelar o run e fecha o stream
  function stop() {
    const runId = runIdRef.current;
    if (runId) {
      void fetch(`/api/${base}/${agentId}/runs/${runId}/cancel`, { method: "POST" });
    }
    abortRef.current?.abort();
  }

  async function sendMessage() {
    if (!input.trim() || isRunning || paused) return;
    const text = input.trim();
    setInput("");
    setTrace([]);
    setMessages((prev) => [
      ...prev,
      { id: nextId.current++, role: "user", content: text },
      { id: nextId.current++, role: "assistant", content: "" },
    ]);

    const form = new FormData();
    form.append("message", text);
    form.append("stream", "true");
    if (sessionIdRef.current) form.append("session_id", sessionIdRef.current);
    if (runsDraft) {
      form.append("factory_input", JSON.stringify({ version_id: draftVersionId }));
    }
    await run((signal) =>
      fetchWithSession(`/api/${base}/${agentId}/runs`, { method: "POST", body: form, signal }),
    );
  }

  // aprova ou recusa todas as tools pendentes de uma vez e retoma o run pausado
  async function decide(approve: boolean) {
    if (!paused || !sessionIdRef.current) return;
    const { runId, calls } = paused;
    setPaused(null);
    const form = new FormData();
    appendToolDecisions(form, kind, calls, approve);
    form.append("session_id", sessionIdRef.current);
    form.append("stream", "true");
    const resumed = await run((signal) =>
      fetchWithSession(`/api/${base}/${agentId}/runs/${runId}/continue`, {
        method: "POST",
        body: form,
        signal,
      }),
    );
    // servidor MCP fora do ar ou decisão recusada: a pendência continua valendo
    if (!resumed) setPaused(paused);
  }

  function clearSession() {
    setMessages([]);
    setTrace([]);
    setPaused(null);
    sessionIdRef.current = null;
    setError(null);
  }

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center justify-between">
        <h2 className="text-foreground text-[13px] font-medium">Modo teste</h2>
        <Button onClick={() => setOpen((wasOpen) => !wasOpen)} variant="muted" size="sm">
          {open ? "Fechar" : "Abrir chat"}
        </Button>
      </div>

      {open && (
        <div className="flex flex-col gap-3">
          {comparison && (
            <div>
              <CompareRuns configId={agentId} kind={base} versions={comparison} />
            </div>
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
          {!hasCurrentVersion && (
            <p className="text-muted-foreground text-[13px]">
              {draftVersionId
                ? "Sem versão publicada: o teste roda o último rascunho."
                : "Salve um rascunho para testar."}
            </p>
          )}

          <div
            role="log"
            aria-live="polite"
            aria-busy={isRunning}
            className="border-border bg-muted flex max-h-72 min-h-24 flex-col gap-2 overflow-y-auto rounded border p-3"
          >
            {messages.length === 0 && (
              <p className="text-muted-foreground text-[13px]">Nenhuma mensagem ainda.</p>
            )}
            {messages.map((message) => (
              <div
                key={message.id}
                className={`flex flex-col gap-0.5 ${message.role === "user" ? "items-end" : "items-start"}`}
              >
                <span className="text-muted-foreground text-[11px]">
                  {message.role === "user" ? "Você" : "Agente"}
                </span>
                <div
                  className={`max-w-xs rounded border px-3 py-1.5 text-[13px] whitespace-pre-wrap ${
                    message.role === "user"
                      ? "border-foreground/20 bg-muted text-foreground"
                      : "border-border bg-background text-foreground"
                  }`}
                >
                  {message.content || (isRunning && message.role === "assistant" ? "▍" : "")}
                </div>
                {message.blockedBy && (
                  <span role="status" className="text-[11px] text-amber-700 dark:text-amber-400">
                    bloqueado pelo guardrail · {blockLabel(message.blockedBy)}
                  </span>
                )}
                {message.ratedRunId && !message.blockedBy && !isRunning && (
                  <RateRun runId={message.ratedRunId} />
                )}
                {message.sources && message.sources.length > 0 && (
                  <ul aria-label="Fontes" className="flex max-w-xs flex-col gap-0.5 text-[11px]">
                    {message.sources.map((src) => (
                      <li key={`${src.base}|${src.documento}`} className="text-muted-foreground">
                        <span className="text-[var(--text-label)]">fonte</span> {src.documento}
                        {src.base && <span> · {src.base}</span>}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            ))}
          </div>

          {trace.length > 0 && (
            <ol aria-label="Rastro de delegação" className="flex flex-col gap-1 text-[12px]">
              {trace.map((step) => (
                <li key={step.id} className="text-muted-foreground">
                  → {step.text}
                </li>
              ))}
            </ol>
          )}

          {paused && (
            <div
              role="alertdialog"
              aria-label="Confirmação de ferramenta"
              className="flex flex-col gap-2 rounded border border-amber-500/50 p-3"
            >
              <p className="text-foreground text-[13px] font-medium">
                O agente quer executar uma ação que exige confirmação
              </p>
              <ul className="flex flex-col gap-1.5">
                {paused.calls.map(({ execution: tool, requirement }) => (
                  <li
                    key={`${String(requirement?.id ?? "")}|${tool.tool_call_id ?? tool.tool_name ?? ""}`}
                    className="text-[13px]"
                  >
                    <code className="text-foreground">{tool.tool_name}</code>
                    {typeof requirement?.member_agent_name === "string" && (
                      <span className="text-muted-foreground">
                        {" "}
                        · pedida pelo membro {requirement.member_agent_name}
                      </span>
                    )}
                    <pre className="text-muted-foreground mt-1 overflow-x-auto text-[12px]">
                      {JSON.stringify(tool.tool_args ?? {}, null, 2)}
                    </pre>
                  </li>
                ))}
              </ul>
              <div className="flex gap-2">
                <Button onClick={() => void decide(true)} variant="strong">
                  Aprovar
                </Button>
                <Button onClick={() => void decide(false)} variant="destructive">
                  Rejeitar
                </Button>
              </div>
            </div>
          )}

          {error && (
            <p className="text-destructive text-[13px]" role="alert">
              {error}
            </p>
          )}

          <div className="flex gap-2">
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && void sendMessage()}
              placeholder={paused ? "Decida a confirmação acima" : "Digite uma mensagem…"}
              aria-label="Mensagem para o agente"
              disabled={isRunning || paused !== null}
              className="border-border text-foreground placeholder:text-muted-foreground focus:border-accent flex-1 rounded border bg-[var(--input)] px-3 py-1.5 text-[13px] transition-colors focus:outline-none disabled:opacity-40"
            />
            {isRunning ? (
              <Button onClick={stop} variant="muted">
                Parar
              </Button>
            ) : (
              <Button
                onClick={() => void sendMessage()}
                disabled={paused !== null || !input.trim()}
                variant="strong"
              >
                Enviar
              </Button>
            )}
            {messages.length > 0 && (
              <Button onClick={clearSession} disabled={isRunning} variant="muted">
                Limpar
              </Button>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
