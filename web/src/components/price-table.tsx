"use client";

import { useQuery } from "@tanstack/react-query";
import client from "@/lib/api/client";
import type { components } from "@/lib/api/schema.d.ts";

type PriceRow = components["schemas"]["ModelPriceRow"];

const SOURCE: Record<NonNullable<PriceRow["source"]>, string> = {
  table: "tabela do Automata",
  extra_models: "EXTRA_MODELS",
  model_prices: "MODEL_PRICES",
};

function price(value: number | null): string {
  if (value === null) return "—";
  return value.toLocaleString("pt-BR", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 4,
  });
}

/** Preço que o custo estimado usa em cada modelo; os em uso sem preço vêm primeiro (ADR-0065). */
export function PriceTableSection() {
  const { data, isError } = useQuery({
    queryKey: ["models", "price-table"],
    queryFn: async (): Promise<PriceRow[]> => {
      const result = await client.GET("/api/v1/models/price-table");
      if (!result.data) throw new Error("Falha ao carregar os preços");
      return result.data;
    },
  });
  if (isError)
    return (
      <p role="alert" className="text-destructive text-sm">
        Não foi possível carregar a tabela de preços.
      </p>
    );
  if (!data) return null;
  const problems = data.filter((row) => row.in_use && !row.priced);
  // sem preço e em uso, depois os em uso, depois o resto; o sort preserva a ordem por nome
  const rank = (row: PriceRow) => (row.in_use ? (row.priced ? 1 : 0) : 2);
  const rows = [...data].sort((first, second) => rank(first) - rank(second));

  return (
    <section
      aria-labelledby="price-table-title"
      className="border-border bg-card flex flex-col gap-3 rounded-lg border px-4 py-3"
    >
      <div>
        <h2 id="price-table-title" className="text-sm font-semibold">
          Preços em uso
        </h2>
        <p className="text-muted-foreground text-xs">
          Dólar por milhão de tokens, usado no custo estimado e nos limites de gasto. Troque pelo
          <code> MODEL_PRICES</code>, ou pelo próprio <code>EXTRA_MODELS</code>, no ambiente da API.
        </p>
      </div>
      {problems.length > 0 && (
        <p role="status" className="text-xs text-amber-600 dark:text-amber-400">
          Em uso sem preço: {problems.map((row) => row.model_id).join(", ")}. O custo desses modelos
          não é contado.
        </p>
      )}
      <div className="overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead className="text-muted-foreground">
            <tr>
              <th scope="col" className="py-1 pr-3 font-medium">
                Modelo
              </th>
              <th scope="col" className="py-1 pr-3 text-right font-medium">
                Entrada
              </th>
              <th scope="col" className="py-1 pr-3 text-right font-medium">
                Saída
              </th>
              <th scope="col" className="py-1 pr-3 font-medium">
                Origem
              </th>
              <th scope="col" className="py-1 font-medium">
                Em uso
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.model_id} className="border-border border-t">
                <th scope="row" className="py-1.5 pr-3 font-normal">
                  <code>{row.model_id}</code>
                </th>
                <td className="py-1.5 pr-3 text-right tabular-nums">{price(row.input)}</td>
                <td className="py-1.5 pr-3 text-right tabular-nums">{price(row.output)}</td>
                <td className="text-muted-foreground py-1.5 pr-3">
                  {row.source && row.priced ? SOURCE[row.source] : "sem preço"}
                </td>
                <td className="py-1.5">{row.in_use ? "sim" : "não"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
