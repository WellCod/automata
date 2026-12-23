"use client";

import { useSuiteTools } from "@/lib/api/evals";
import type { SuiteToolsReport } from "@/lib/eval-checks";

const count = (total: number, one: string, many: string) => `${total} ${total === 1 ? one : many}`;

/** Frase com as ferramentas MCP que a suíte chama de verdade nesta versão (ADR-0064). */
export function realToolsSummary(report: SuiteToolsReport): string | null {
  if (report.total_cases === 0 || report.tools.length === 0) return null;
  if (report.real.length === 0)
    return "Nenhuma ferramenta MCP é chamada de verdade: as respostas são simuladas ou a chamada para na aprovação.";
  const real = count(report.real.length, "ferramenta real", "ferramentas reais");
  const writes =
    report.writes.length === 0
      ? "todas só de leitura"
      : `${report.writes.length} ${report.writes.length === 1 ? "pode" : "podem"} alterar dados`;
  return `Vai executar ${real} (${writes}): ${report.real.join(", ")}.`;
}

/** Aviso ao lado do botão Rodar: o servidor MCP recebe as chamadas que nenhum caso simula. */
export function RealToolsNotice({
  configId,
  target,
}: {
  configId: string;
  target: "draft" | "current";
}) {
  const { data: report, isError } = useSuiteTools(configId, target);
  if (isError)
    return (
      <p className="text-destructive text-[12px]" role="alert">
        Não foi possível conferir quais ferramentas reais a suíte executa.
      </p>
    );
  const summary = report ? realToolsSummary(report) : null;
  if (!report || !summary) return null;
  return (
    <div className="flex flex-col gap-1 text-[12px]">
      <p
        className={
          report.writes.length > 0 ? "text-amber-700 dark:text-amber-400" : "text-muted-foreground"
        }
      >
        {summary}
        {report.writes.length > 0 &&
          " Para não alterar nada, simule a resposta delas em todos os casos."}
      </p>
      {report.unmatched.length > 0 && (
        <p className="text-amber-700 dark:text-amber-400">
          Há casos que simulam ferramentas que esta versão não usa: {report.unmatched.join(", ")}.
        </p>
      )}
    </div>
  );
}
