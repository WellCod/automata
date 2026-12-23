import { useQuery } from "@tanstack/react-query";
import client from "@/lib/api/client";
import type { components } from "@/lib/api/schema.d.ts";

export type ModelShutdown = components["schemas"]["ModelShutdown"];

/** Modelos com data de desligamento no provedor. Sem a resposta, os seletores seguem iguais. */
export function useModelShutdowns() {
  return useQuery({
    queryKey: ["models:shutdowns"],
    staleTime: 300_000,
    queryFn: async () => {
      const result = await client.GET("/api/v1/models/shutdowns");
      if (!result.data) throw new Error("Falha ao carregar os desligamentos");
      return result.data;
    },
  });
}

// a data vem sem hora: passar por Date mudaria o dia no fuso do Brasil
export function shutdownDate(shutdown: ModelShutdown): string {
  return shutdown.shutdown_on.split("-").reverse().join("/");
}
