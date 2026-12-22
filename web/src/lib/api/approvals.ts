import { fetchWithSession } from "@/lib/session";
import { useQuery } from "@tanstack/react-query";
import client from "@/lib/api/client";

export function usePendingApprovals() {
  return useQuery({
    queryKey: ["approvals"],
    queryFn: async () => {
      const result = await client.GET("/api/v1/approvals");
      if (result.error) throw new Error("Falha ao carregar aprovações");
      return result.data!;
    },
    refetchInterval: 10_000,
  });
}

// ToolExecution do Agno, como chega no evento RunPaused e em Aprovações, e volta no continue
export interface PendingToolExecution {
  tool_call_id?: string | null;
  tool_name?: string | null;
  tool_args?: Record<string, unknown> | null;
  requires_confirmation?: boolean | null;
  confirmed?: boolean | null;
  [key: string]: unknown;
}

/** Chamada à espera de decisão; em time, com o requisito que diz qual membro parou. */
export interface PendingToolCall {
  execution: PendingToolExecution;
  requirement?: Record<string, unknown>;
}

/**
 * Põe a decisão no form do continue do AgentOS, uma para todas as ferramentas.
 *
 * A rota de agentes lê `tools`; a de times lê `requirements` e ignora `tools`: a decisão
 * mandada no campo errado não vale, e o time pausa de novo sem avisar.
 */
export function appendToolDecisions(
  form: FormData,
  kind: string,
  calls: PendingToolCall[],
  approve: boolean,
): void {
  const decided = calls.map(({ execution }) => ({ ...execution, confirmed: approve }));
  if (kind !== "team") {
    form.append("tools", JSON.stringify(decided));
    return;
  }
  form.append(
    "requirements",
    JSON.stringify(
      calls.map(({ requirement }, i) => ({
        ...requirement,
        confirmation: approve,
        tool_execution: decided[i],
      })),
    ),
  );
}

export interface StepDecision {
  approve: boolean;
  // na recusa com "refaz com o motivo", vai para a etapa na nova tentativa
  feedback?: string;
  // aprovação com a saída corrigida: segue no lugar da original (ADR-0028)
  edited?: string;
}

/**
 * Decide a etapa do workflow pausada (ADR-0023), pelo continue do AgentOS.
 *
 * O continue substitui a lista de requisitos do run, e o ativo é o último: lê a
 * lista do run, marca o último e devolve a lista inteira.
 */
export async function decideWorkflowStep(
  workflowId: string,
  runId: string,
  sessionId: string | null | undefined,
  decision: StepDecision,
): Promise<Record<string, unknown>> {
  const query = sessionId ? `?session_id=${encodeURIComponent(sessionId)}` : "";
  const runResponse = await fetchWithSession(`/api/workflows/${workflowId}/runs/${runId}${query}`);
  if (!runResponse.ok) throw new Error(`Falha ao ler a execução (HTTP ${runResponse.status})`);
  const runBody = (await runResponse.json()) as {
    step_requirements?: Record<string, unknown>[] | null;
  };
  const requirements = runBody.step_requirements ?? [];
  if (requirements.length === 0) throw new Error("A execução não tem etapa esperando revisão");
  // edited_output só vale na aprovação e rejection_feedback só na recusa: o Agno lê
  // cada um no seu caminho, e o campo vazio não deve chegar ao continue
  const active = {
    ...requirements[requirements.length - 1],
    confirmed: decision.approve,
    ...(decision.approve && decision.edited != null ? { edited_output: decision.edited } : {}),
    ...(!decision.approve && decision.feedback?.trim()
      ? { rejection_feedback: decision.feedback.trim() }
      : {}),
  };
  const form = new FormData();
  form.append("step_requirements", JSON.stringify([...requirements.slice(0, -1), active]));
  form.append("session_id", sessionId ?? "");
  form.append("stream", "false");
  const continueResponse = await fetchWithSession(
    `/api/workflows/${workflowId}/runs/${runId}/continue`,
    {
      method: "POST",
      body: form,
    },
  );
  if (!continueResponse.ok)
    throw new Error(`Falha ao registrar a decisão (HTTP ${continueResponse.status})`);
  return (await continueResponse.json()) as Record<string, unknown>;
}
