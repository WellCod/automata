import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import client from "@/lib/api/client";
import { apiErrorMessage } from "@/lib/api/errors";

function useRefreshConfig() {
  const queryClient = useQueryClient();
  return (configId: string) => {
    void queryClient.invalidateQueries({ queryKey: ["configs"] });
    void queryClient.invalidateQueries({ queryKey: ["config", configId] });
    void queryClient.invalidateQueries({ queryKey: ["canary", configId] });
    void queryClient.invalidateQueries({ queryKey: ["audit"] });
  };
}

/** O erro fica em `error`: a recusa lista quem ainda usa o config. */
export function useArchiveConfig() {
  const refresh = useRefreshConfig();
  return useMutation({
    mutationFn: async (configId: string) => {
      const result = await client.POST("/api/v1/configs/{config_id}/archive", {
        params: { path: { config_id: configId } },
      });
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao arquivar"));
    },
    onSuccess: (_result, configId) => {
      toast.success("Arquivado");
      refresh(configId);
    },
  });
}

export function useUnarchiveConfig() {
  const refresh = useRefreshConfig();
  return useMutation({
    mutationFn: async (configId: string) => {
      const result = await client.DELETE("/api/v1/configs/{config_id}/archive", {
        params: { path: { config_id: configId } },
      });
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao desarquivar"));
    },
    onSuccess: (_result, configId) => {
      toast.success("De volta à circulação");
      refresh(configId);
    },
    onError: (error) => toast.error(error.message),
  });
}
