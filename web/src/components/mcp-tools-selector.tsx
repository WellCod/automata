"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useId } from "react";
import client from "@/lib/api/client";
import type { components } from "@/lib/api/schema.d.ts";
import { mcpToolStatus } from "@/lib/mcp-tool-status";

export type McpServer = components["schemas"]["McpServerResponse"];
export type McpBinding = {
  server_id: string;
  tools: string[] | null;
  require_confirmation: string[];
};

interface Props {
  value: McpBinding[];
  onChange: (value: McpBinding[]) => void;
}

export function useMcpServers() {
  return useQuery({
    queryKey: ["mcp-servers"],
    queryFn: async () => {
      const result = await client.GET("/api/v1/mcp-servers");
      if (result.error) throw new Error("Falha ao carregar servidores MCP");
      return result.data!;
    },
  });
}

const labelCls = "text-foreground text-[13px]";
const hintCls = "text-muted-foreground text-[11px]";

function ServerBinding({
  server,
  binding,
  onChange,
}: {
  server: McpServer;
  binding: McpBinding | undefined;
  onChange: (binding: McpBinding | undefined) => void;
}) {
  const baseId = useId();
  const tools = server.tools ?? [];
  const changedTools = new Set(mcpToolStatus(server).changed);
  const enabled = binding !== undefined;
  const needsReview = binding?.tools === null;
  const selected = new Set(binding?.tools ?? []);
  const confirm = new Set(binding?.tools ? binding.require_confirmation : []);
  const missing = [...selected].filter((name) => !tools.some((tool) => tool.name === name));

  function update(patch: Partial<McpBinding>) {
    if (!binding) return;
    onChange({ ...binding, ...patch });
  }

  function toggleTool(name: string, checked: boolean) {
    const next = new Set(selected);
    const confirmations = new Set(confirm);
    if (checked) {
      next.add(name);
      confirmations.add(name);
    } else {
      next.delete(name);
      confirmations.delete(name);
    }
    update({ tools: [...next], require_confirmation: [...confirmations] });
  }

  function toggleConfirm(name: string, checked: boolean) {
    const next = new Set(confirm);
    if (checked) next.add(name);
    else next.delete(name);
    update({ require_confirmation: [...next] });
  }

  return (
    <div className="border-border flex flex-col gap-2 rounded border px-3 py-2.5">
      <div className="flex items-center justify-between gap-2">
        <label htmlFor={`${baseId}-use`} className="flex items-center gap-2">
          <input
            id={`${baseId}-use`}
            type="checkbox"
            checked={enabled}
            onChange={(e) =>
              onChange(
                e.target.checked
                  ? {
                      server_id: server.id,
                      tools: [],
                      require_confirmation: [],
                    }
                  : undefined,
              )
            }
          />
          <span className={labelCls}>{server.name}</span>
        </label>
        <span className={hintCls}>
          prefixo <code>{server.slug}_</code>
        </span>
      </div>

      {enabled && (
        <div className="flex flex-col gap-2 pl-6">
          {server.tools === null ? (
            <p className={hintCls}>
              Nenhuma ferramenta liberada até descobrir o catálogo.{" "}
              <Link href="/mcp" className="text-accent underline-offset-2 hover:underline">
                Testar conexão
              </Link>{" "}
              para escolher.
            </p>
          ) : (
            <>
              {needsReview && (
                <p className="text-[11px] text-amber-700 dark:text-amber-400">
                  O vínculo antigo está sem permissões. Selecione as ferramentas que o agente pode
                  usar ou desvincule o servidor.
                </p>
              )}
              {!needsReview && selected.size === 0 && (
                <p className={hintCls}>Marque as ferramentas que o agente pode chamar.</p>
              )}
              {missing.length > 0 && (
                <button
                  type="button"
                  className="text-accent w-fit text-left text-xs hover:underline"
                  onClick={() =>
                    update({
                      tools: [...selected].filter((name) => !missing.includes(name)),
                      require_confirmation: [...confirm].filter((name) => !missing.includes(name)),
                    })
                  }
                >
                  Remover permissões indisponíveis ({missing.length})
                </button>
              )}
              <ul className="flex flex-col gap-1.5" aria-label={`Tools de ${server.name}`}>
                {tools.map((tool) => {
                  const liberada = selected.has(tool.name);
                  return (
                    <li key={tool.name} className="flex items-start justify-between gap-3">
                      <label className="flex min-w-0 items-start gap-2">
                        <input
                          type="checkbox"
                          className="mt-0.5"
                          checked={liberada}
                          onChange={(e) => toggleTool(tool.name, e.target.checked)}
                          aria-label={`Liberar ${tool.name}`}
                        />
                        <span className="min-w-0">
                          <code className="text-foreground text-[12px]">{tool.name}</code>
                          {tool.description && (
                            <span className={`${hintCls} block`}>{tool.description}</span>
                          )}
                          {changedTools.has(tool.name) && (
                            <span className="block text-[11px] text-amber-700 dark:text-amber-400">
                              Mudou no servidor: bloqueada até a revisão em{" "}
                              <Link href="/mcp" className="underline underline-offset-2">
                                Servidores MCP
                              </Link>
                              .
                            </span>
                          )}
                        </span>
                      </label>
                      <label className="flex flex-none items-center gap-1.5">
                        <input
                          type="checkbox"
                          checked={confirm.has(tool.name)}
                          disabled={!liberada}
                          onChange={(e) => toggleConfirm(tool.name, e.target.checked)}
                          aria-label={`Pedir confirmação antes de ${tool.name}`}
                        />
                        <span className={hintCls}>confirmar</span>
                      </label>
                    </li>
                  );
                })}
              </ul>
              {selected.size > 0 && (
                <p className={hintCls}>
                  Mantenha a confirmação para ferramentas que enviam dados ou alteram informações.
                </p>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}

export function McpToolsSelector({ value, onChange }: Props) {
  const { data: servers, isPending, isError } = useMcpServers();

  function setBinding(serverId: string, binding: McpBinding | undefined) {
    const rest = value.filter((existing) => existing.server_id !== serverId);
    onChange(binding ? [...rest, binding] : rest);
  }

  return (
    <fieldset className="border-border flex flex-col gap-3 rounded border px-4 pt-3 pb-4">
      <legend className="text-foreground px-1 text-[13px] font-medium">Ferramentas (MCP)</legend>
      {isPending && <p className={hintCls}>Carregando servidores…</p>}
      {isError && (
        <p className="text-destructive text-[13px]" role="alert">
          Não foi possível carregar os servidores MCP.
        </p>
      )}
      {servers && servers.length === 0 && (
        <p className={hintCls}>
          Nenhum servidor MCP cadastrado.{" "}
          <Link href="/mcp" className="text-accent underline-offset-2 hover:underline">
            Cadastrar servidor
          </Link>
        </p>
      )}
      {servers?.map((server) => (
        <ServerBinding
          key={server.id}
          server={server}
          binding={value.find((binding) => binding.server_id === server.id)}
          onChange={(binding) => setBinding(server.id, binding)}
        />
      ))}
      {servers && (
        <p className={hintCls}>
          Tools marcadas com &quot;confirmar&quot; pausam a execução até alguém aprovar.
        </p>
      )}
    </fieldset>
  );
}
