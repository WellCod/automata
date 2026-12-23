import client from "@/lib/api/client";
import type { components, operations } from "@/lib/api/schema.d.ts";

type ConfigSummary = components["schemas"]["AgentConfigPage"]["items"][number];
type ConfigFilters = Pick<
  NonNullable<operations["list_configs_api_v1_configs_get"]["parameters"]["query"]>,
  "kind" | "status" | "archived"
>;

// teto da API por página
const PAGE_SIZE = 100;

/**
 * Todos os configs do filtro, página por página. Para telas e seletores sem paginação própria:
 * pedir só a primeira página escondia o que passava de 100 sem avisar.
 */
export async function fetchAllConfigs(
  filters: ConfigFilters,
  errorMessage: string,
): Promise<ConfigSummary[]> {
  // por id: um config salvo entre duas páginas muda de posição e viria repetido
  const configsById = new Map<string, ConfigSummary>();
  for (let page = 1; ; page += 1) {
    const result = await client.GET("/api/v1/configs", {
      params: { query: { ...filters, page, page_size: PAGE_SIZE } },
    });
    if (result.error) throw new Error(errorMessage);
    const { items } = result.data!;
    items.forEach((config) => configsById.set(config.id, config));
    // página incompleta é a última: não depende do total, que muda se alguém criar outro
    if (items.length < PAGE_SIZE) return [...configsById.values()];
  }
}
