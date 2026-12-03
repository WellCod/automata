import { useMutation, useQueryClient } from "@tanstack/react-query";
import client from "@/lib/api/client";
import { apiErrorMessage } from "@/lib/api/errors";
import type { components } from "@/lib/api/schema.d.ts";

type McpServer = components["schemas"]["McpServerResponse"];

export function mcpToolHistoryKey(serverId: string) {
  return ["mcp-tool-review-history", serverId] as const;
}

export function useDiscoverMcpServer(serverId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      const result = await client.POST("/api/v1/mcp-servers/{server_id}/discover", {
        params: { path: { server_id: serverId } },
      });
      if (!result.data)
        throw new Error(apiErrorMessage(result.error, "Falha ao verificar o servidor MCP."));
      return result.data;
    },
    onSuccess: (server) => {
      queryClient.setQueryData<McpServer[]>(["mcp-servers"], (previous) =>
        previous?.map((item) => (item.id === server.id ? server : item)),
      );
      void queryClient.invalidateQueries({ queryKey: ["mcp-servers"] });
      void queryClient.invalidateQueries({ queryKey: ["version-mcp-check"] });
    },
  });
}
