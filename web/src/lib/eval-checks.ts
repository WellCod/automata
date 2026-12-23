import type { components } from "@/lib/api/schema";
import { blockLabel } from "@/lib/guardrail-labels";

type Schemas = components["schemas"];
export type TextCheck = Schemas["TextCheck"];
export type ToolsCheck = Schemas["ToolsCheck"];
export type JudgeCheck = Schemas["JudgeCheck"];
export type BlockedCheck = Schemas["BlockedCheck"];
export type StepsCheck = Schemas["StepsCheck"];
export type SchemaCheck = Schemas["SchemaCheck"];
export type EvalCheck =
  TextCheck | ToolsCheck | JudgeCheck | BlockedCheck | StepsCheck | SchemaCheck;
export type SuiteKind = "agent" | "team" | "workflow";
export type BlockRule = NonNullable<BlockedCheck["rule"]>;
export type EvalCase = Schemas["EvalCaseResponse"];
export type EvalCaseInput = Schemas["EvalCaseInput"];
export type EvalRunSummary = Schemas["EvalRunSummary"];
export type EvalRunDetail = Schemas["EvalRunDetail"];
export type EvalResult = Schemas["EvalResultResponse"];
export type EvalSettings = Schemas["EvalSettings"];
export type EvalComparison = Schemas["EvalComparison"];
export type ModelComparison = Schemas["ModelComparison"];
export type SuiteTool = Schemas["SuiteTool"];
export type SuiteToolsReport = Schemas["SuiteToolsReport"];

// uma vez que o caso rodou, quando o juiz repete (ADR-0064)
export type JudgeAttempt = {
  status: EvalResult["status"];
  passed: boolean | null;
  score: number | null;
  reason: string | null;
  duration_ms: number | null;
};

// mesmos limites de app/schemas/eval.py: a API valida de novo na escrita
export const MAX_CHECKS = 5;
export const MAX_CONTEXT = 5;
export const MAX_TOOL_RESPONSES = 10;
export const MAX_JUDGE_REPEATS = 5;

export const TEXT_KINDS: { value: TextCheck["kind"]; label: string; needsValue: boolean }[] = [
  { value: "contains", label: "contém", needsValue: true },
  { value: "not_contains", label: "não contém", needsValue: true },
  { value: "starts_with", label: "começa com", needsValue: true },
  { value: "empty", label: "está vazia", needsValue: false },
  { value: "not_empty", label: "não está vazia", needsValue: false },
];

export const CHECK_LABEL: Record<EvalCheck["type"], string> = {
  text: "Texto da resposta",
  tools: "Tools chamadas",
  judge: "Critério do juiz",
  blocked: "Bloqueio do guardrail",
  steps: "Etapas que rodaram",
  schema: "Resposta no schema",
};

export function checkExpectation(check: EvalResult["checks"][number]): string {
  switch (check.type) {
    case "text": {
      const rules =
        (check.rules as { kind: string; value: string; passed?: boolean; step?: string }[]) ?? [];
      return rules
        .filter((rule) => rule.passed !== true)
        .map(({ kind, value, step }) => {
          const option = TEXT_KINDS.find((item) => item.value === kind);
          const condition = option
            ? option.label + (option.needsValue ? " “" + value + "”" : "")
            : kind;
          return step ? step + " · " + condition : condition;
        })
        .join("\n");
    }
    case "tools": {
      const expected = ((check.expected as string[]) ?? []).join(", ");
      return expected && check.allow_additional === false ? "Apenas " + expected : expected;
    }
    case "steps": {
      const expected = ((check.expected as string[]) ?? []).join(" → ");
      return expected && check.exclusive ? "Apenas " + expected : expected;
    }
    case "judge":
      return String(check.criteria ?? "");
    case "blocked":
      return check.rule ? blockLabel(String(check.rule)) : "Bloqueio por qualquer regra";
    case "schema":
      return "Resposta válida segundo o schema do rascunho.";
    default:
      return "";
  }
}

export function checkSummary(check: EvalResult["checks"][number]): string {
  const type = String(check.type) as keyof typeof CHECK_LABEL;
  if (type === "text") {
    const rules = (check.rules as { kind: string; value: string; passed?: boolean }[]) ?? [];
    return rules
      .map((rule) => `${rule.passed === false ? "✗" : "✓"} ${rule.kind} "${rule.value}"`)
      .join(" · ");
  }
  if (type === "tools") return `esperadas: ${((check.expected as string[]) ?? []).join(", ")}`;
  if (type === "steps") {
    const missing = (check.missing as string[] | undefined) ?? [];
    const extra = (check.extra as string[] | undefined) ?? [];
    const ran = (check.ran as string[] | undefined) ?? [];
    const parts = [`rodou: ${ran.length ? ran.join(" → ") : "nenhuma"}`];
    if (missing.length) parts.push(`faltou: ${missing.join(", ")}`);
    if (extra.length) parts.push(`fora da lista: ${extra.join(", ")}`);
    return parts.join(" · ");
  }
  if (type === "schema") {
    if (check.reason) return String(check.reason);
    const errors = (check.errors as string[] | undefined) ?? [];
    if (errors.length) return errors.join(" · ");
    return check.passed === false
      ? "A resposta está fora do schema."
      : "a resposta valida contra o schema";
  }
  if (type === "blocked") {
    const expected = check.rule ? blockLabel(String(check.rule)) : "qualquer regra";
    return check.blocked_by
      ? `esperado: ${expected} · barrou: ${blockLabel(String(check.blocked_by))}`
      : `esperado: ${expected} · respondeu sem bloquear`;
  }
  const attempts = judgeAttempts(check);
  if (attempts.length > 0) {
    const passed = attempts.filter((attempt) => attempt.status === "passed").length;
    return `passou em ${passed} de ${attempts.length} vezes; precisa de mais da metade`;
  }
  const score = check.score != null ? `nota ${String(check.score)}` : "";
  return [String(check.reason ?? ""), score].filter(Boolean).join(" · ");
}

// só o juiz repetido traz as tentativas; caso de uma vez só fica sem a lista
export function judgeAttempts(check: EvalResult["checks"][number]): JudgeAttempt[] {
  return (check.attempts as JudgeAttempt[] | undefined) ?? [];
}

// mesmo recorte de CHECKS_BY_KIND em app/schemas/eval.py: tools e bloqueio são de
// cada etapa do workflow, e etapas só existem nele (ADR-0022)
const TYPES_BY_KIND: Record<SuiteKind, EvalCheck["type"][]> = {
  agent: ["text", "tools", "judge", "blocked", "schema"],
  team: ["text", "tools", "judge", "blocked", "schema"],
  workflow: ["text", "judge", "steps"],
};

// regras que um caso pode esperar (ADR-0022); orçamento não entra, não é comportamento
export const BLOCK_RULES: BlockRule[] = [
  "pii_detected",
  "prompt_injection",
  "off_topic",
  "input_too_long",
  "moderation",
  "classifier",
  "output_not_allowed",
  // classificador na resposta (ADR-0034): a API aceita desde a Fase 37
  "output_classifier",
];

// checagem nova com os valores iniciais do formulário; o juiz começa binário com nota 7
export function newCheck(type: EvalCheck["type"]): EvalCheck {
  if (type === "text") return { type, kind: "contains", value: "" };
  if (type === "tools") return { type, tools: [], allow_additional: true };
  if (type === "blocked") return { type, rule: null };
  if (type === "steps") return { type, steps: [], exclusive: false };
  if (type === "schema") return { type };
  return { type, criteria: "", mode: "binary", threshold: 7, repeat: 1 };
}

export function textNeedsValue(kind: TextCheck["kind"]): boolean {
  return TEXT_KINDS.find((option) => option.value === kind)?.needsValue ?? false;
}

// tipos que ainda cabem: o Case do Agno tem um campo de tools e um de critério, e o
// caso que espera bloqueio não leva outra checagem (run barrado não tem resposta)
export function availableTypes(
  checks: EvalCheck[],
  kind: SuiteKind = "agent",
): EvalCheck["type"][] {
  if (checks.length >= MAX_CHECKS || checks.some((check) => check.type === "blocked")) return [];
  return TYPES_BY_KIND[kind].filter((candidate) => {
    if (candidate === "blocked") return checks.length === 0;
    // texto pode repetir (contém X e não contém Y); os outros tipos entram uma vez
    return candidate === "text" || !checks.some((check) => check.type === candidate);
  });
}

// mesmas regras que a API aplica na escrita, para avisar antes de salvar
export function caseErrors(input: EvalCaseInput): string[] {
  const errors: string[] = [];
  if (!input.name.trim()) errors.push("Dê um nome ao caso.");
  if (!input.input.trim()) errors.push("Escreva a mensagem de entrada.");
  if ((input.context ?? []).some((message) => !message.trim()))
    errors.push("Preencha ou remova a mensagem anterior vazia.");
  if (Object.values(input.tool_responses ?? {}).some((response) => !response.trim()))
    errors.push("Preencha ou remova a resposta simulada vazia.");
  if (input.checks.length === 0) errors.push("Adicione ao menos uma checagem.");
  if (input.checks.length > 1 && input.checks.some((check) => check.type === "blocked"))
    errors.push("Caso que espera bloqueio não leva outras checagens.");
  for (const check of input.checks) {
    if (check.type === "text" && textNeedsValue(check.kind) && !check.value?.trim())
      errors.push("Preencha o texto da regra.");
    if (check.type === "tools" && check.tools.length === 0) errors.push("Liste ao menos uma tool.");
    if (check.type === "steps" && check.steps.length === 0)
      errors.push("Liste ao menos uma etapa.");
    if (check.type === "judge" && check.criteria.trim().length < 10)
      errors.push("O critério do juiz precisa de ao menos 10 caracteres.");
  }
  return [...new Set(errors)];
}

export function hasJudge(cases: EvalCase[]): boolean {
  return cases.some((evalCase) => evalCase.checks.some((check) => check.type === "judge"));
}

// quantas vezes a suíte roda o agente: um caso com juiz repetido conta mais de uma
export function totalAttempts(cases: EvalCase[]): number {
  return cases.reduce((total, evalCase) => {
    const judge = evalCase.checks.find((check) => check.type === "judge");
    return total + (judge?.type === "judge" ? judge.repeat : 1);
  }, 0);
}

export const RESULT_LABEL: Record<EvalResult["status"], string> = {
  passed: "passou",
  failed: "falhou",
  error: "erro",
  not_evaluated: "não avaliado",
};

export const CHANGE_LABEL: Record<EvalComparison["cases"][number]["change"], string> = {
  regression: "regressão",
  fix: "corrigido",
  same: "igual",
  new: "novo",
  removed: "removido",
};

export function runActive(run: Pick<EvalRunSummary, "status"> | undefined): boolean {
  return run?.status === "queued" || run?.status === "running";
}

export type EvalSchedule = Schemas["EvalScheduleResponse"];
export type EvalScheduleInput = Schemas["EvalScheduleInput"];
export type EvalSuiteStatus = Schemas["EvalSuiteStatus"];

export const TRIGGER_LABEL: Record<EvalRunSummary["trigger"], string> = {
  manual: "manual",
  integration: "integração",
  schedule: "agendada",
};

export const SUITE_STATE_LABEL: Record<EvalSuiteStatus["state"], string> = {
  running: "Suíte rodando",
  passing: "Suíte verde",
  failing: "Suíte falhando",
  regressed: "Suíte regrediu",
};

// frequências prontas; o cron livre fica como avançado. Intervalo mínimo da API: 1 hora
export const SCHEDULE_PRESETS: { label: string; cron: string }[] = [
  { label: "A cada 6 horas", cron: "0 */6 * * *" },
  { label: "Todo dia às 8h", cron: "0 8 * * *" },
  { label: "Dias úteis às 8h", cron: "0 8 * * 1-5" },
  { label: "Toda segunda às 8h", cron: "0 8 * * 1" },
];

export type EvalCaseSuggestion = Schemas["EvalCaseSuggestion"];
