"use client";

import { useQuery } from "@tanstack/react-query";
import client from "@/lib/api/client";
import type { components } from "@/lib/api/schema.d.ts";
import { useMe } from "@/lib/api/users";

export type InstancePart = components["schemas"]["InstancePart"];
export type InstanceBudget = components["schemas"]["InstanceBudgetResponse"];
export type SetupStep = components["schemas"]["SetupStep"];

/** O que falta na implantação; só pergunta quando quem está logado é owner. */
export function useSetupSteps() {
  const { data: me } = useMe();
  return useQuery({
    queryKey: ["instance", "setup"],
    enabled: me?.role === "owner",
    queryFn: async () => {
      const result = await client.GET("/api/v1/instance/setup");
      if (!result.data) throw new Error("Falha ao carregar a lista de implantação");
      return result.data;
    },
  });
}
