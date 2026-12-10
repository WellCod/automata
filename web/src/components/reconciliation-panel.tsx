"use client";

import { useQuery } from "@tanstack/react-query";
import client from "@/lib/api/client";
import type { SeriesRange } from "@/components/metrics-charts";
import { costLabel } from "@/lib/analytics-format";
import { formatTotalUsd } from "@/lib/format";

const PROVIDER_LABELS: Record<string, string> = { anthropic: "Anthropic", openai: "OpenAI" };

/** Custo informado pelo provedor e estimado pelo Automata, por dia (ADR-0037). */
export function ReconciliationPanel({ range }: { range?: SeriesRange }) {
  const { data, isError } = useQuery({
    queryKey: ["metrics", "reconciliation", range],
    queryFn: async () => {
      const result = await client.GET("/api/v1/metrics/reconciliation", {
        params: { query: range ?? { days: 14 } },
      });
      if (result.error) throw new Error("Falha ao carregar a conciliação");
      return result.data;
    },
  });
  // sem chave admin de nenhum provedor, a seção não aparece
  const providers = data?.providers ?? [];
  const reported = data?.rows ?? [];
  if (isError)
    return (
      <p role="alert" className="text-destructive text-sm">
        Não foi possível carregar a conciliação.
      </p>
    );
  if (!data || (providers.length === 0 && reported.length === 0)) return null;
  const rows = [...reported].reverse();
  return (
    <section aria-labelledby="conciliacao" className="mb-8 flex flex-col gap-2">
      <h2 id="conciliacao" className="text-foreground text-[13px] font-medium">
        Conciliação com o provedor
      </h2>
      <p className="text-muted-foreground text-[12px]">
        A estimativa cobre o consumo da instância registrado para cada provedor direto no período. O
        valor informado cobre a conta do provedor. O filtro de recurso não se aplica a esta
        comparação. Azure e endpoints externos ficam fora dos totais dos provedores diretos. Se
        houver consumo sem origem registrada, a diferença fica indisponível. O custo do dia em
        aberto pode mudar.
      </p>
      {rows.length === 0 ? (
        <p className="text-muted-foreground text-[13px]">
          Nenhum relatório do provedor para este período.
        </p>
      ) : (
        <div className="max-w-full min-w-0 overflow-x-auto">
          <table className="w-full text-left text-[13px]">
            <thead className="text-muted-foreground text-[12px]">
              <tr>
                <th className="py-1.5 pr-3 font-normal">Dia</th>
                <th className="py-1.5 pr-3 font-normal">Provedor</th>
                <th className="py-1.5 pr-3 font-normal">Informado</th>
                <th className="py-1.5 pr-3 font-normal">Estimado</th>
                <th className="py-1.5 font-normal">Diferença</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => {
                const off =
                  row.closed &&
                  row.diff_percent != null &&
                  Math.abs(row.diff_percent) >= data.alert_percent;
                return (
                  <tr key={`${row.provider}-${row.day}`} className="border-border border-t">
                    <td className="py-1.5 pr-3">
                      {new Date(`${row.day}T12:00:00Z`).toLocaleDateString("pt-BR", {
                        timeZone: "UTC",
                      })}
                      {!row.closed && (
                        <span className="text-muted-foreground block text-[11px]">em aberto</span>
                      )}
                    </td>
                    <td className="py-1.5 pr-3">{PROVIDER_LABELS[row.provider] ?? row.provider}</td>
                    <td className="py-1.5 pr-3 tabular-nums">{formatTotalUsd(row.reported_usd)}</td>
                    <td className="py-1.5 pr-3 tabular-nums">
                      {costLabel(row.estimated_usd, row)}
                    </td>
                    <td
                      className={`py-1.5 tabular-nums ${off ? "text-destructive font-medium" : ""}`}
                    >
                      {row.diff_percent == null
                        ? "—"
                        : `${row.diff_percent > 0 ? "+" : ""}${row.diff_percent.toLocaleString("pt-BR")}%`}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
