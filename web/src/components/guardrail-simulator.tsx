"use client";

import { useMutation } from "@tanstack/react-query";
import { useId, useState } from "react";
import type { Guardrails } from "@/components/guardrails-editor";
import { Button } from "@/components/ui/button";
import client from "@/lib/api/client";
import { apiErrorMessage } from "@/lib/api/errors";
import type { components } from "@/lib/api/schema.d.ts";
import { useCan } from "@/lib/api/users";
import { blockLabel } from "@/lib/guardrail-labels";

type SimulationInput = components["schemas"]["SimulationInput"];
type SimulatedRule = components["schemas"]["SimulatedRuleResponse"];
type Stage = NonNullable<SimulationInput["stage"]>;

const STAGE_LABELS: Record<Stage, string> = {
  input: "Mensagem de quem conversa",
  tool_result: "Resultado de ferramenta",
  output: "Resposta do agente",
};

// o que a regra faria; em observação, o mesmo resultado não muda o run
function outcomeText(rule: SimulatedRule): string {
  if (rule.mode === "off") return "Desligada";
  const observed = rule.mode === "observed";
  switch (rule.outcome) {
    case "passed":
      return "Deixa passar";
    case "masked":
      return "Mascara e segue";
    case "blocked":
      return observed ? "Barraria (em observação: só registra)" : "Barra";
    case "removed":
      return "Retira o resultado";
    case "unavailable":
      return "Não respondeu";
    case "not_run":
      return "Não examinada";
  }
}

function outcomeColor(rule: SimulatedRule): string {
  if (rule.mode === "off" || rule.outcome === "not_run") return "text-muted-foreground";
  if (rule.outcome === "passed") return "text-green-700 dark:text-green-500";
  if (rule.mode === "enforced" && (rule.outcome === "blocked" || rule.outcome === "removed"))
    return "text-destructive";
  return "text-amber-600 dark:text-amber-400";
}

const inputCls =
  "w-full rounded border border-border bg-[var(--input)] px-3 py-1.5 text-[13px] text-foreground placeholder:text-muted-foreground transition-colors focus:border-accent focus:outline-none";
const hintCls = "text-muted-foreground text-[11px]";

/** Testa um texto contra as regras do editor, salvas ou não, sem chamar o agente (ADR-0063). */
export function GuardrailSimulator({
  configId,
  guardrails,
}: {
  configId: string;
  guardrails: Guardrails;
}) {
  const id = useId();
  const canSimulate = useCan("configs:write");
  const [stage, setStage] = useState<Stage>("input");
  const [text, setText] = useState("");
  const [externalChecks, setExternalChecks] = useState(false);
  const simulation = useMutation({
    mutationFn: async () => {
      const result = await client.POST("/api/v1/configs/{config_id}/guardrails/simulate", {
        params: { path: { config_id: configId } },
        body: { text, stage, guardrails, external_checks: externalChecks },
      });
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao simular"));
      return result.data.rules;
    },
  });
  if (!canSimulate) return null;

  // o resultado mostrado é o do texto e do ponto de entrada enviados
  const reset = () => simulation.reset();
  return (
    <section
      aria-labelledby={`${id}-title`}
      className="border-border flex flex-col gap-3 rounded border px-4 py-3"
    >
      <div className="flex flex-col gap-1">
        <h3 id={`${id}-title`} className="text-foreground text-[13px] font-medium">
          Simular guardrails
        </h3>
        <p className={hintCls}>
          Mostra o que cada regra acima faria com um texto, junto do piso da instância, mesmo antes
          de salvar. Bases e servidores MCP contam como na versão salva. O agente não é chamado e o
          texto não é gravado.
        </p>
      </div>
      <div className="flex flex-col gap-1">
        <label htmlFor={`${id}-stage`} className="text-foreground text-[13px]">
          Ponto de entrada
        </label>
        <select
          id={`${id}-stage`}
          value={stage}
          onChange={(event) => {
            setStage(event.target.value as Stage);
            reset();
          }}
          className={inputCls}
        >
          {Object.entries(STAGE_LABELS).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
      </div>
      <div className="flex flex-col gap-1">
        <label htmlFor={`${id}-text`} className="text-foreground text-[13px]">
          Texto para simular
        </label>
        <textarea
          id={`${id}-text`}
          rows={4}
          maxLength={100_000}
          value={text}
          onChange={(event) => {
            setText(event.target.value);
            reset();
          }}
          className={`${inputCls} resize-y`}
        />
      </div>
      <label className="text-foreground flex items-start gap-2 text-[13px]">
        <input
          type="checkbox"
          className="mt-0.5 h-3.5 w-3.5 accent-[var(--accent)]"
          checked={externalChecks}
          onChange={(event) => {
            setExternalChecks(event.target.checked);
            reset();
          }}
        />
        <span className="flex flex-col gap-0.5">
          Rodar também o classificador e a moderação
          <span className={hintCls}>
            O texto vai para o provedor do modelo, e o classificador entra no consumo do agente.
          </span>
        </span>
      </label>
      <div>
        <Button
          type="button"
          size="sm"
          variant="muted"
          disabled={!text.trim() || simulation.isPending}
          onClick={() => simulation.mutate()}
        >
          {simulation.isPending ? "Simulando…" : "Simular"}
        </Button>
      </div>
      {simulation.isError && (
        <p role="alert" className="text-destructive text-[12px]">
          {simulation.error.message}
        </p>
      )}
      {simulation.data && (
        <ul aria-label="Resultado da simulação" className="flex flex-col gap-1.5">
          {simulation.data.map((rule) => (
            <li
              key={`${rule.rule}-${rule.mode}`}
              className="border-border flex flex-col gap-0.5 rounded border px-3 py-2 text-[12px]"
            >
              <span className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-foreground font-medium">{blockLabel(rule.rule)}</span>
                <span className={outcomeColor(rule)}>{outcomeText(rule)}</span>
              </span>
              {rule.detail && <span className="text-muted-foreground">{rule.detail}</span>}
              {rule.excerpt && (
                <q className="text-foreground font-mono text-[11px] break-words">{rule.excerpt}</q>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
