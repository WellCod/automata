"use client";

import { Loader2 } from "lucide-react";
import { useId, useState } from "react";
import { Button } from "@/components/ui/button";
import { useComparableModels, useModelComparisons, useStartComparison } from "@/lib/api/evals";
import { useModelShutdowns } from "@/lib/api/models";
import { type ModelComparison, RESULT_LABEL } from "@/lib/eval-checks";

const MIN_MODELS = 2;
const MAX_MODELS = 4;

const usd = (value: number) =>
  value.toLocaleString("pt-BR", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 4,
  });

const seconds = (ms: number) =>
  `${(ms / 1000).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} s`;

function outcome({ run }: ModelComparison["models"][number]): string {
  if (run.status === "queued") return "Na fila";
  if (run.status === "running") return "Rodando…";
  if (run.status === "failed") return "Não rodou";
  const skipped = run.not_evaluated ? ` (${run.not_evaluated} ${RESULT_LABEL.not_evaluated})` : "";
  return `${run.passed} de ${run.total}${skipped}`;
}

function ComparisonTable({
  comparison,
  onOpenRun,
}: {
  comparison: ModelComparison;
  onOpenRun: (runId: string) => void;
}) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-120 text-left text-[12px]">
        <caption className="text-muted-foreground pb-1 text-left text-[11px]">
          Versão v{comparison.version_number},{" "}
          {new Date(comparison.created_at).toLocaleString("pt-BR", {
            dateStyle: "short",
            timeStyle: "short",
          })}
        </caption>
        <thead>
          <tr className="text-muted-foreground">
            {["Modelo", "Acerto", "Custo", "Tempo por caso"].map((title) => (
              <th key={title} scope="col" className="py-1 pr-3 font-medium">
                {title}
              </th>
            ))}
            <th scope="col">
              <span className="sr-only">Detalhe</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {comparison.models.map((row) => (
            <tr key={row.model_id} className="border-border border-t">
              <th scope="row" className="text-foreground py-1.5 pr-3 font-medium">
                {row.model_id}
              </th>
              <td className="pr-3">{outcome(row)}</td>
              <td className="pr-3">{row.run.cost != null ? usd(row.run.cost) : "—"}</td>
              <td className="pr-3">
                {row.avg_duration_ms != null ? seconds(row.avg_duration_ms) : "—"}
              </td>
              <td className="text-right">
                <Button
                  size="xs"
                  variant="muted"
                  aria-label={`Ver casos de ${row.model_id}`}
                  onClick={() => onOpenRun(row.run.id)}
                >
                  Ver casos
                </Button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

interface Props {
  configId: string;
  versionId: string;
  // casos vezes repetições do juiz: quanto cada modelo roda
  attempts: number;
  judgeModel: string | null;
  // com caso de juiz e sem modelo escolhido, a API recusaria
  missingJudge: boolean;
  isTeam: boolean;
  canRun: boolean;
  busy: boolean;
  onOpenRun: (runId: string) => void;
}

/** A mesma suíte em até 4 modelos (ADR-0064); não muda o rascunho nem conta para o gate. */
export function EvalModelComparison({
  configId,
  versionId,
  attempts,
  judgeModel,
  missingJudge,
  isTeam,
  canRun,
  busy,
  onOpenRun,
}: Props) {
  const id = useId();
  const { data: models = [] } = useComparableModels();
  const { data: shutdowns } = useModelShutdowns();
  const { data: comparisons = [] } = useModelComparisons(configId);
  const start = useStartComparison(configId);
  const [chosen, setChosen] = useState<string[]>([]);
  const [viewing, setViewing] = useState<string | null>(null);
  const shown = comparisons.find((comparison) => comparison.id === viewing) ?? comparisons[0];
  const toggle = (model: string) =>
    setChosen((current) =>
      current.includes(model) ? current.filter((item) => item !== model) : [...current, model],
    );

  return (
    <section aria-label="Comparar modelos" className="flex flex-col gap-2">
      <h3 className="text-foreground text-[13px] font-medium">Comparar modelos</h3>
      <p id={`${id}-hint`} className="text-muted-foreground text-[12px]">
        Roda a suíte na versão escolhida acima, uma vez por modelo. O rascunho não muda e o
        resultado não libera a publicação.
        {isTeam && " No time, só o líder troca de modelo."}
      </p>
      {canRun && (
        <>
          <fieldset
            aria-describedby={`${id}-hint`}
            className="flex flex-wrap gap-x-4 gap-y-1 text-[12px]"
          >
            <legend className="text-muted-foreground mb-1">
              Escolha de {MIN_MODELS} a {MAX_MODELS} modelos
            </legend>
            {models.map(({ id: model, available }) => {
              const blockedBy = shutdowns?.[model]?.retired
                ? "desligado"
                : available
                  ? null
                  : "sem chave do provedor";
              return (
                <label key={model} className="flex min-h-6 items-center gap-1.5">
                  <input
                    type="checkbox"
                    checked={chosen.includes(model)}
                    disabled={
                      !!blockedBy || (chosen.length >= MAX_MODELS && !chosen.includes(model))
                    }
                    onChange={() => toggle(model)}
                  />
                  {model}
                  {blockedBy && <span className="text-muted-foreground">({blockedBy})</span>}
                </label>
              );
            })}
          </fieldset>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              size="sm"
              variant="strong"
              disabled={
                chosen.length < MIN_MODELS ||
                attempts === 0 ||
                !versionId ||
                missingJudge ||
                busy ||
                start.isPending
              }
              onClick={() =>
                start.mutate(
                  { version_id: versionId, models: chosen, judge_model: judgeModel },
                  { onSuccess: (comparison) => setViewing(comparison.id) },
                )
              }
            >
              {comparisons[0]?.status === "running" && (
                <Loader2 className="animate-spin" aria-hidden />
              )}
              Comparar modelos
            </Button>
            {chosen.length >= MIN_MODELS && attempts > 0 && (
              <span className="text-muted-foreground text-[11px]">
                {(attempts * chosen.length).toLocaleString("pt-BR")} respostas no total, contadas no
                consumo.
              </span>
            )}
          </div>
          {missingJudge && chosen.length >= MIN_MODELS && (
            <p className="text-muted-foreground text-[12px]">
              Escolha o modelo do juiz em Rodar antes de comparar.
            </p>
          )}
          {start.isError && (
            <p className="text-destructive text-[12px]" role="alert">
              {start.error.message}
            </p>
          )}
        </>
      )}
      {comparisons.length > 1 && (
        <select
          aria-label="Comparação exibida"
          value={shown?.id ?? ""}
          onChange={(event) => setViewing(event.target.value)}
          className="border-border text-foreground focus:border-accent w-fit rounded border bg-[var(--input)] px-2 py-1 text-[12px] focus:outline-none"
        >
          {comparisons.map((comparison) => (
            <option key={comparison.id} value={comparison.id}>
              {new Date(comparison.created_at).toLocaleString("pt-BR", {
                dateStyle: "short",
                timeStyle: "short",
              })}{" "}
              · {comparison.models.map((row) => row.model_id).join(", ")}
            </option>
          ))}
        </select>
      )}
      {shown && <ComparisonTable comparison={shown} onOpenRun={onOpenRun} />}
    </section>
  );
}
