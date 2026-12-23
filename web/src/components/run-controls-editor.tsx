"use client";

import { useQuery } from "@tanstack/react-query";
import { ModelOption } from "@/components/model-option";
import client from "@/lib/api/client";
import type { components } from "@/lib/api/schema.d.ts";
import { ApproverEditor } from "@/components/approver-editor";
import type { CapabilityFlags } from "@/components/model-selector";

export type RunControls = components["schemas"]["RunControls"];
export type ToolCompression = components["schemas"]["ToolCompression"];

export const DEFAULT_COMPRESSION: ToolCompression = {
  after_results: 3,
  token_limit: null,
  model_id: null,
};

export const DEFAULT_RUN: RunControls = {
  tool_call_limit: null,
  provider_retries: 0,
  fallback_models: [],
  compress_tool_results: null,
  max_cost_usd: null,
  background_retries: 0,
  approval_timeout_hours: 72,
  approvers: null,
};

// ADR-0045: limite de chamadas de tool no agente novo
export const SAFE_NEW_RUN: RunControls = { ...DEFAULT_RUN, tool_call_limit: 15 };

export function withRunDefaults(value: Partial<RunControls> | undefined): RunControls {
  return { ...DEFAULT_RUN, ...(value ?? {}) };
}

const CAP_NAMES: Record<keyof CapabilityFlags, string> = {
  extended_thinking: "pensamento estendido",
  structured_output: "saída estruturada",
  vision: "visão",
};

// mesma regra de ConfigService._fallback_errors: a reserva faz tudo o que o agente liga
export function missingCapabilities(
  candidate: CapabilityFlags | undefined,
  wanted: CapabilityFlags,
): string[] {
  if (!candidate) return [];
  return (Object.keys(CAP_NAMES) as (keyof CapabilityFlags)[])
    .filter((capability) => wanted[capability] && !candidate[capability])
    .map((capability) => CAP_NAMES[capability]);
}

const inputCls =
  "rounded border border-border bg-[var(--input)] px-2 py-1 text-[13px] text-foreground focus:border-accent focus:outline-none";

export function RunControlsEditor({
  value,
  onChange,
  modelId,
  capabilities,
}: {
  value: RunControls;
  onChange: (v: RunControls) => void;
  modelId: string;
  capabilities: CapabilityFlags;
}) {
  const { data: models } = useQuery({
    queryKey: ["models:capabilities"],
    queryFn: async () => {
      const result = await client.GET("/api/v1/models/capabilities");
      if (result.error) throw new Error("Falha ao carregar modelos");
      return result.data as Record<string, CapabilityFlags>;
    },
  });
  const fallbacks = value.fallback_models ?? [];
  const limited = value.tool_call_limit != null;
  const capped = value.max_cost_usd != null;
  const approvalExpires = value.approval_timeout_hours != null;
  const compression = value.compress_tool_results ?? null;

  function setCompression(patch: Partial<ToolCompression>) {
    onChange({
      ...value,
      compress_tool_results: { ...DEFAULT_COMPRESSION, ...(compression ?? {}), ...patch },
    });
  }

  function setFallback(i: number, modelId: string) {
    const next = [...fallbacks];
    if (modelId) next[i] = modelId;
    else next.splice(i, 1);
    onChange({ ...value, fallback_models: next.filter(Boolean) });
  }

  return (
    <fieldset className="border-border flex flex-col gap-3 rounded border px-4 pt-3 pb-4">
      <legend className="px-1 text-[13px] font-medium">Controle do run</legend>

      <div className="flex flex-col gap-1">
        <label className="text-foreground flex flex-wrap items-center gap-2 text-[13px]">
          <input
            type="checkbox"
            checked={limited}
            onChange={(e) => onChange({ ...value, tool_call_limit: e.target.checked ? 10 : null })}
          />
          Limitar chamadas de tool por run
          {limited && (
            <input
              type="number"
              aria-label="Máximo de chamadas de tool"
              min={1}
              max={100}
              value={value.tool_call_limit ?? 10}
              onChange={(e) => onChange({ ...value, tool_call_limit: Number(e.target.value) })}
              className={`${inputCls} w-16`}
            />
          )}
        </label>
        <p className="text-muted-foreground text-[12px]">
          Corta o laço de um modelo que chama a mesma tool sem parar. Passado o limite, a tool não
          roda e o modelo responde com o que já tem.
        </p>
      </div>

      <div className="flex flex-col gap-1">
        <label className="text-foreground flex flex-wrap items-center gap-2 text-[13px]">
          Repetir sozinho o run em background que falhar
          <select
            aria-label="Repetições do run em background"
            value={value.background_retries ?? 0}
            onChange={(e) => onChange({ ...value, background_retries: Number(e.target.value) })}
            className={`${inputCls} w-auto`}
          >
            <option value={0}>Não</option>
            <option value={1}>1 vez</option>
            <option value={2}>2 vezes</option>
          </select>
        </label>
        {(value.background_retries ?? 0) > 0 ? (
          <p className="text-[12px] text-amber-600 dark:text-amber-400">
            Repete o run inteiro, inclusive as tools. Ligue só se repetir for seguro: consulta sim,
            pagamento ou envio de mensagem não.
          </p>
        ) : (
          <p className="text-muted-foreground text-[12px]">
            Sem repetição, o run que falha em background fica na fila como falha e gera aviso.
          </p>
        )}
      </div>

      <div className="flex flex-col gap-1">
        <label className="text-foreground flex flex-wrap items-center gap-2 text-[13px]">
          <input
            type="checkbox"
            checked={capped}
            onChange={(e) => onChange({ ...value, max_cost_usd: e.target.checked ? 0.5 : null })}
          />
          Limitar o custo de cada resposta
          {capped && (
            <>
              <span>US$</span>
              <input
                type="number"
                aria-label="Teto de custo por resposta em dólar"
                min={0.01}
                max={100}
                step={0.01}
                value={value.max_cost_usd ?? 0.5}
                onChange={(e) => onChange({ ...value, max_cost_usd: Number(e.target.value) })}
                className={`${inputCls} w-20`}
              />
            </>
          )}
        </label>
        <p className="text-muted-foreground text-[12px]">
          Conferido antes de cada tool, somando as chamadas ao modelo da resposta. Passou do teto, a
          resposta é encerrada com um aviso, sem erro. Classificador, busca da base e membros de
          time ficam de fora do teto e entram no orçamento do mês.
        </p>
      </div>

      <div className="flex flex-col gap-1">
        <label className="text-foreground flex flex-wrap items-center gap-2 text-[13px]">
          <input
            type="checkbox"
            checked={approvalExpires}
            onChange={(e) =>
              onChange({ ...value, approval_timeout_hours: e.target.checked ? 72 : null })
            }
          />
          Vencer a aprovação de ferramenta sem decisão
          {approvalExpires && (
            <>
              <span>em</span>
              <input
                type="number"
                aria-label="Horas até a aprovação vencer"
                min={1}
                max={720}
                value={value.approval_timeout_hours ?? 72}
                onChange={(e) =>
                  onChange({ ...value, approval_timeout_hours: Number(e.target.value) })
                }
                className={`${inputCls} w-16`}
              />
              <span>horas</span>
            </>
          )}
        </label>
        <p className="text-muted-foreground text-[12px]">
          Vencido o prazo, a execução é cancelada e a ferramenta não roda. Em time, vale também para
          as ferramentas dos membros. Desligado, a aprovação espera para sempre.
        </p>
      </div>

      <ApproverEditor
        value={value.approvers ?? null}
        onChange={(approvers) => onChange({ ...value, approvers })}
      />

      <div className="flex flex-col gap-1">
        <label className="text-foreground flex flex-wrap items-center gap-2 text-[13px]">
          Repetir a chamada ao provedor quando ele falhar
          <select
            aria-label="Tentativas extras no provedor"
            value={value.provider_retries ?? 0}
            onChange={(e) => onChange({ ...value, provider_retries: Number(e.target.value) })}
            className={inputCls}
          >
            <option value={0}>não repetir</option>
            <option value={1}>1 vez</option>
            <option value={2}>2 vezes</option>
            <option value={3}>3 vezes</option>
          </select>
        </label>
        <p className="text-muted-foreground text-[12px]">
          Vale para erro 5xx, 429 e falha de rede, com espera de 1, 2 e 4 s. Só a chamada ao modelo
          se repete: tool que já rodou não roda de novo.
        </p>
      </div>

      <div className="flex flex-col gap-1.5">
        <span className="text-foreground text-[13px]">Modelos reserva</span>
        {[0, 1].map((i) => {
          if (i > fallbacks.length) return null;
          const current = fallbacks[i] ?? "";
          return (
            <select
              key={i}
              aria-label={`Modelo reserva ${i + 1}`}
              value={current}
              onChange={(e) => setFallback(i, e.target.value)}
              className={`${inputCls} max-w-full min-w-0 sm:w-72`}
            >
              <option value="">{i === 0 ? "Sem reserva" : "Sem segunda reserva"}</option>
              {Object.entries(models ?? {})
                .filter(([id]) => id !== modelId)
                .map(([id, caps]) => {
                  const missing = missingCapabilities(caps, capabilities);
                  const taken = fallbacks.includes(id) && id !== current;
                  return (
                    <ModelOption
                      key={id}
                      id={id}
                      current={current}
                      blockedBy={missing.length > 0 ? `sem ${missing.join(", ")}` : undefined}
                      disabled={missing.length > 0 || taken}
                    />
                  );
                })}
            </select>
          );
        })}
        <p className="text-muted-foreground text-[12px]">
          Usados em ordem quando o modelo principal falha de vez ou responde 429. Credencial errada
          (401, 403) não troca de modelo. A reserva é cobrada pelo preço dela.
        </p>
      </div>

      <div className="flex flex-col gap-1.5">
        <label className="text-foreground flex items-center gap-2 text-[13px]">
          <input
            type="checkbox"
            checked={compression != null}
            onChange={(e) =>
              onChange({
                ...value,
                compress_tool_results: e.target.checked ? { ...DEFAULT_COMPRESSION } : null,
              })
            }
          />
          Comprimir o resultado das tools
        </label>
        {compression && (
          <div className="flex flex-col gap-2 pl-6">
            <label className="text-foreground flex flex-wrap items-center gap-2 text-[13px]">
              Depois de
              <input
                type="number"
                aria-label="Resultados antes de comprimir"
                min={1}
                max={10}
                value={compression.after_results ?? 3}
                onChange={(e) => setCompression({ after_results: Number(e.target.value) })}
                className={`${inputCls} w-16`}
              />
              resultados inteiros no contexto
            </label>
            <label className="text-foreground flex flex-wrap items-center gap-2 text-[13px]">
              ou acima de
              <input
                type="number"
                aria-label="Tokens no contexto antes de comprimir"
                min={2000}
                max={200000}
                step={1000}
                placeholder="sem teto"
                value={compression.token_limit ?? ""}
                onChange={(e) =>
                  setCompression({ token_limit: e.target.value ? Number(e.target.value) : null })
                }
                className={`${inputCls} w-28`}
              />
              tokens
            </label>
            <label className="text-foreground flex flex-wrap items-center gap-2 text-[13px]">
              Modelo que resume
              <select
                aria-label="Modelo da compressão"
                value={compression.model_id ?? ""}
                onChange={(e) => setCompression({ model_id: e.target.value || null })}
                className={`${inputCls} max-w-full min-w-0 sm:w-72`}
              >
                <option value="">O do próprio agente</option>
                {Object.keys(models ?? {}).map((id) => (
                  <ModelOption key={id} id={id} current={compression.model_id} />
                ))}
              </select>
            </label>
          </div>
        )}
        <p className="text-muted-foreground text-[12px]">
          Um modelo resume o que as tools devolveram antes de seguir no contexto, mantendo números,
          valores, datas e identificadores. Economiza tokens quando as tools devolvem muito texto,
          mas o resumo pode perder um detalhe. A chamada de compressão entra no custo do run.
        </p>
      </div>
    </fieldset>
  );
}
