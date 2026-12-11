"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { McpContractDiff } from "@/components/mcp-contract-diff";
import { Button } from "@/components/ui/button";
import client from "@/lib/api/client";
import { apiErrorMessage } from "@/lib/api/errors";
import { mcpToolHistoryKey, useDiscoverMcpServer } from "@/lib/api/mcp-servers";
import type { components } from "@/lib/api/schema.d.ts";
import { useMe } from "@/lib/api/users";
import { resourceLink } from "@/lib/workspace-url";

class ToolApprovalError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

export function McpToolReview({
  serverId,
  change,
}: {
  serverId: string;
  change: components["schemas"]["McpToolChange"];
}) {
  const [open, setOpen] = useState(false);
  const [showContracts, setShowContracts] = useState(false);
  const { data: me } = useMe();
  const queryClient = useQueryClient();
  const path = { server_id: serverId };
  const recheck = useDiscoverMcpServer(serverId);
  const impact = useQuery({
    queryKey: ["mcp-tool-impact", serverId, change.name, change.revision],
    enabled: open,
    queryFn: async () => {
      const result = await client.GET("/api/v1/mcp-servers/{server_id}/tool-impact", {
        params: { path, query: { tool: change.name } },
      });
      if (!result.data) throw new Error("Não foi possível consultar os recursos afetados.");
      return result.data;
    },
  });
  const approve = useMutation({
    mutationFn: async (revision: string) => {
      const result = await client.POST("/api/v1/mcp-servers/{server_id}/approve-tool-change", {
        params: { path },
        body: { name: change.name, revision },
      });
      if (result.error) {
        throw new ToolApprovalError(
          apiErrorMessage(result.error, "Não foi possível aprovar a alteração."),
          result.response.status,
        );
      }
      return result.data;
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["mcp-servers"] });
      void queryClient.invalidateQueries({ queryKey: ["version-mcp-check"] });
      void queryClient.invalidateQueries({ queryKey: mcpToolHistoryKey(serverId) });
    },
  });
  const approvalError = approve.variables === change.revision ? approve.error : null;
  const blocked = approvalError instanceof ToolApprovalError && approvalError.status === 409;
  const contracts = [
    ["Contrato aprovado", change.approved],
    ["Contrato descoberto", change.observed],
  ] as const;
  return (
    <details
      className="border-border bg-background rounded border p-3 text-sm"
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary className="text-foreground cursor-pointer font-medium">
        {change.approved ? "Ferramenta alterada" : "Nova ferramenta"} · {change.name}
      </summary>
      {open && (
        <div className="mt-3 space-y-3">
          <p className="text-muted-foreground text-xs">Aguarda aprovação do novo contrato.</p>
          <McpContractDiff approved={change.approved} observed={change.observed} />
          <details onToggle={(event) => setShowContracts(event.currentTarget.open)}>
            <summary className="text-muted-foreground hover:text-foreground cursor-pointer text-xs">
              Ver contratos completos
            </summary>
            {showContracts && (
              <div className="mt-2 grid gap-3 sm:grid-cols-2">
                {contracts.map(([label, contract]) => (
                  <div key={label} className="border-border min-w-0 space-y-2 rounded border p-2">
                    <h3 className="text-foreground text-xs font-medium">{label}</h3>
                    <p className="text-muted-foreground text-xs break-words whitespace-pre-wrap">
                      {contract ? contract.description || "Sem descrição" : "Ainda sem aprovação"}
                    </p>
                    <pre className="text-foreground max-h-60 overflow-auto text-xs break-all whitespace-pre-wrap">
                      {contract && JSON.stringify(contract.input_schema, null, 2)}
                    </pre>
                  </div>
                ))}
              </div>
            )}
          </details>
          <div>
            <h3 className="text-foreground text-xs font-medium">Recursos afetados</h3>
            {impact.isPending && <p className="text-muted-foreground text-xs">Consultando…</p>}
            {impact.isError && (
              <p role="alert" className="text-destructive text-xs">
                {impact.error.message}
              </p>
            )}
            {impact.data?.length === 0 && (
              <p className="text-muted-foreground text-xs">Nenhum vínculo encontrado.</p>
            )}
            {!!impact.data?.length && (
              <ul className="mt-1 space-y-1 text-xs">
                {impact.data.map((item) => (
                  <li key={item.id}>
                    <Link
                      className="text-accent hover:underline"
                      href={resourceLink(item.kind, item.id)}
                    >
                      {item.name}
                    </Link>{" "}
                    <span className="text-muted-foreground">
                      ·{" "}
                      {item.kind === "workflow"
                        ? "Workflow"
                        : item.kind === "team"
                          ? "Time"
                          : "Agente"}
                      {" · "}
                      {item.versions.map((version) => "v" + version).join(", ")}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>
          {approvalError && (
            <div className="border-border space-y-2 rounded border p-2">
              <p role="alert" className="text-destructive text-xs">
                {approvalError.message}
              </p>
              {blocked && (
                <Button
                  type="button"
                  size="xs"
                  disabled={recheck.isPending}
                  onClick={() => recheck.mutate(undefined, { onSuccess: () => approve.reset() })}
                >
                  {recheck.isPending ? "Consultando…" : "Verificar novamente"}
                </Button>
              )}
              {recheck.isError && (
                <p role="alert" className="text-destructive text-xs">
                  {recheck.error.message}
                </p>
              )}
            </div>
          )}
          {me?.role === "owner" && (
            <Button
              size="sm"
              disabled={blocked || recheck.isPending || approve.isPending || approve.isSuccess}
              onClick={() => approve.mutate(change.revision)}
            >
              {approve.isPending ? "Verificando…" : "Aprovar novo contrato"}
            </Button>
          )}
        </div>
      )}
    </details>
  );
}
