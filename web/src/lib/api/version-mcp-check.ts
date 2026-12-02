import { useQuery } from "@tanstack/react-query";
import client from "@/lib/api/client";
import { apiErrorMessage } from "@/lib/api/errors";

export function useVersionMcpCheck(configId: string, versionId?: string) {
  return useQuery({
    queryKey: ["version-mcp-check", configId, versionId],
    enabled: versionId !== undefined,
    retry: false,
    queryFn: async ({ signal }) => {
      const result = await client.GET(
        "/api/v1/configs/{config_id}/versions/{version_id}/mcp-check",
        {
          params: { path: { config_id: configId, version_id: versionId! } },
          signal,
          cache: "no-store",
        },
      );
      if (result.error) {
        throw new Error(
          apiErrorMessage(result.error, "Não foi possível verificar as ferramentas MCP."),
        );
      }
      return result.data!;
    },
  });
}
