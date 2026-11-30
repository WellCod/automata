import type { components } from "@/lib/api/schema.d.ts";

type Payload = components["schemas"]["ConfigPayload"];

const sections = {
  capabilities: "Capacidades do modelo",
  mcp_servers: "Ferramentas MCP",
  knowledge: "Bases de conhecimento",
  guardrails: "Guardrails",
  conversation: "Histórico da conversa",
  memory: "Memória",
  run: "Controle da execução",
  output_schema: "Formato de saída",
  metadata: "Metadados",
  team: "Configuração do time",
  workflow: "Etapas do workflow",
} satisfies Partial<Record<keyof Payload, string>>;

const instructionLabels = {
  persona: "Persona",
  situation: "Situação",
  tone: "Tom",
  objective: "Objetivo",
  guardrails: "Limites das instruções",
} satisfies Record<keyof NonNullable<Payload["instructions"]>, string>;

function comparable(value: unknown) {
  return JSON.stringify(value ?? null, (_key, item: unknown) => {
    if (item && typeof item === "object" && !Array.isArray(item)) {
      return Object.fromEntries(Object.entries(item).sort(([a], [b]) => a.localeCompare(b)));
    }
    return item;
  });
}

export type VersionChange = { label: string; before: unknown; after: unknown };

export function versionChanges(current: Payload, draft: Payload): VersionChange[] {
  const changes: VersionChange[] = [];
  function add(label: string, before: unknown, after: unknown) {
    if (comparable(before) !== comparable(after)) changes.push({ label, before, after });
  }
  add("Modelo", current.model_id, draft.model_id);
  for (const key of Object.keys(instructionLabels) as (keyof typeof instructionLabels)[]) {
    add(instructionLabels[key], current.instructions?.[key] ?? "", draft.instructions?.[key] ?? "");
  }
  for (const key of Object.keys(sections) as (keyof typeof sections)[]) {
    add(sections[key], current[key], draft[key]);
  }
  return changes;
}
