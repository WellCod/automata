import client from "@/lib/api/client";
import { blockLabel, CHECK_ERROR_TYPES } from "@/lib/guardrail-labels";
import { failureText } from "@/lib/run-failure";
import { reportSessionExpired } from "@/lib/session";
import { readSse } from "@/lib/sse";

export type ComparisonKind = "agents" | "teams" | "workflows";
export type ComparisonVersion = { id: string; version_number: number };
export type ComparisonResult = {
  status: "done" | "paused" | "blocked" | "error" | "cancelled";
  response: string;
  tools: string[];
  duration: number | null;
  observedTime: boolean;
  cost: number | null;
  detail?: string;
};

const string = (value: unknown) => (typeof value === "string" ? value : undefined);

function content(value: unknown): string {
  return string(value) ?? (value == null ? "" : JSON.stringify(value, null, 2));
}

export async function compareVersion({
  configId,
  kind,
  version,
  message,
  signal,
  onRunId,
}: {
  configId: string;
  kind: ComparisonKind;
  version: ComparisonVersion;
  message: string;
  signal: AbortSignal;
  onRunId: (id: string) => void;
}): Promise<ComparisonResult> {
  const form = new FormData();
  form.set("message", message);
  form.set("stream", "true");
  // Sem session_id: o AgentOS cria uma sessão nova para cada versão.
  form.set("factory_input", JSON.stringify({ version_id: version.id, comparison: true }));

  const started = performance.now();
  const result: ComparisonResult = {
    status: "error",
    response: "",
    tools: [],
    duration: null,
    observedTime: false,
    cost: null,
  };
  const prefix = kind === "teams" ? "TeamRun" : kind === "workflows" ? "Workflow" : "Run";
  const seenTools = new Set<string>();
  let runId: string | undefined;
  let terminal = false;
  try {
    const response = await fetch(`/api/${kind}/${configId}/runs`, {
      method: "POST",
      body: form,
      signal,
    });
    // sem refazer depois do login: a espera entraria no tempo medido da comparação
    if (response.status === 401) reportSessionExpired();
    if (!response.ok) throw new Error(await failureText(response));
    if (!response.body) throw new Error("A execução não enviou dados.");
    for await (const { event, data } of readSse(response.body)) {
      if (signal.aborted) break;
      const toolEvent = /^(?:Team)?ToolCall(Started|Completed)$/.exec(event);
      if (toolEvent) {
        const tool = data.tool as { tool_name?: unknown; tool_call_id?: unknown } | undefined;
        const name = string(tool?.tool_name);
        const id = string(tool?.tool_call_id);
        if (name && (id ? !seenTools.has(id) : toolEvent[1] === "Started")) {
          if (id) seenTools.add(id);
          const context =
            string(data.step_name) ?? (kind === "teams" ? string(data.agent_name) : undefined);
          result.tools.push(context ? `${context} · ${name}` : name);
        }
        continue;
      }
      if (!event.startsWith(prefix) || (kind === "teams" && typeof data.agent_id === "string"))
        continue;
      const id = string(data.run_id);
      if (id && !runId) {
        runId = id;
        onRunId(id);
      }
      switch (event.slice(prefix.length)) {
        case "Content":
          result.response += string(data.content) ?? "";
          break;
        case "Completed":
          if (result.status === "blocked") break;
          result.response = content(data.content) || result.response;
          result.status = "done";
          terminal = true;
          break;
        case "Paused":
          result.status = "paused";
          result.detail = "A execução aguarda revisão em Aprovações.";
          terminal = true;
          break;
        case "Cancelled":
          result.status = "cancelled";
          result.detail = "Execução cancelada.";
          terminal = true;
          break;
        case "Error": {
          const type = string(data.error_type);
          if (type && CHECK_ERROR_TYPES.has(type)) {
            const extra = data.additional_data as { rule?: unknown } | undefined;
            const rule = string(extra?.rule) ?? string(data.error_id);
            result.response = content(data.content);
            result.status = "blocked";
            result.detail = rule ? blockLabel(rule) : "Bloqueada por uma regra do agente.";
          } else {
            result.status = "error";
            result.detail = string(data.error) ?? string(data.content) ?? "Falha na execução.";
          }
          terminal = true;
          break;
        }
      }
    }
    result.duration = Math.round(performance.now() - started);
    result.observedTime = true;
    if (runId && !signal.aborted) {
      // O tracking grava após o último evento e antes do stream fechar.
      const metrics = await client
        .GET("/api/v1/configs/{config_id}/runs/{run_id}/metrics", {
          params: { path: { config_id: configId, run_id: runId } },
          signal,
        })
        .then(({ data }) => data)
        .catch(() => undefined);
      if (metrics) {
        result.cost = metrics.cost;
        if (metrics.duration_ms != null) {
          result.duration = metrics.duration_ms;
          result.observedTime = false;
        }
        if (!terminal && metrics.status === "success") {
          result.status = "done";
          terminal = true;
        }
      }
    }
    if (!terminal) result.detail = "A execução terminou sem confirmar o resultado.";
  } catch (error) {
    result.detail = error instanceof Error ? error.message : "Falha na execução.";
  }
  if (signal.aborted) {
    result.status = "cancelled";
    result.detail = "Comparação interrompida.";
  }
  return result;
}
