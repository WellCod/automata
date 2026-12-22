import type { components } from "@/lib/api/schema.d.ts";

type McpServer = components["schemas"]["McpServerResponse"];

/**
 * Ferramentas do servidor por situação.
 *
 * `tools` traz as que já foram aprovadas e continuam no servidor, inclusive as que mudaram
 * depois; as novas só existem em `tool_changes`, sem contrato aprovado.
 */
export function mcpToolStatus(server: McpServer) {
  const known = server.tools?.length ?? 0;
  const changes = server.tool_changes ?? [];
  const added = changes.filter((change) => !change.approved).map((change) => change.name);
  const changed = changes.filter((change) => change.approved).map((change) => change.name);
  return { found: known + added.length, approved: known - changed.length, added, changed };
}

export function toolCountSummary({ found, approved }: { found: number; approved: number }): string {
  const foundText = found === 1 ? "1 ferramenta encontrada" : `${found} ferramentas encontradas`;
  return `${foundText}, ${approved} ${approved === 1 ? "aprovada" : "aprovadas"}`;
}

/** Só o contrato alterado tira do ar uma ferramenta que já estava em uso. */
export function changedToolsWarning(count: number): string {
  return count === 1
    ? "1 ferramenta mudou no servidor e está bloqueada até a revisão."
    : `${count} ferramentas mudaram no servidor e estão bloqueadas até a revisão.`;
}
