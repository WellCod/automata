"use client";

import { useState } from "react";
import { useEvalMutations, useEvalSchedule, useSuiteTools } from "@/lib/api/evals";
import { useCan } from "@/lib/api/users";
import { type EvalRunSummary, SCHEDULE_PRESETS } from "@/lib/eval-checks";
import { EvalWebhook } from "@/components/eval-webhook";
import { ModelOption } from "@/components/model-option";
import { Button } from "@/components/ui/button";

const selectCls =
  "rounded border border-border bg-[var(--input)] px-2 py-1 text-[12px] text-foreground focus:border-accent focus:outline-none";

const CUSTOM = "custom";

interface Props {
  configId: string;
  needsJudge: boolean;
  judgeModels: string[];
  // última execução, para mostrar quanto custa cada horário
  lastRun?: EvalRunSummary;
}

function when(iso: string | null | undefined): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleString("pt-BR", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function EvalScheduleSection({ configId, needsJudge, judgeModels, lastRun }: Props) {
  const { data: schedule, isPending } = useEvalSchedule(configId);
  const { saveSchedule, deleteSchedule } = useEvalMutations(configId);
  // edição local por cima do que veio da API; null = ainda não mexeu
  const [preset, setPreset] = useState<string | null>(null);
  const [cron, setCron] = useState<string | null>(null);
  const [judge, setJudge] = useState<string | null>(null);

  const savedCron = schedule?.cron_expr ?? "";
  const savedPreset = SCHEDULE_PRESETS.some((option) => option.cron === savedCron)
    ? savedCron
    : savedCron
      ? CUSTOM
      : (SCHEDULE_PRESETS[1]?.cron ?? "");
  const chosen = preset ?? savedPreset;
  const expr = chosen === CUSTOM ? (cron ?? savedCron) : chosen;
  const judgeModel = judge ?? schedule?.judge_model ?? "";

  // só a agenda exige aceite: ninguém está olhando quando ela roda (ADR-0064)
  const { data: tools, isError: toolsFailed } = useSuiteTools(configId, "current");
  const isOwner = useCan("agent_os:admin");
  const [acceptedList, setAcceptedList] = useState<string | null>(null);
  const writes = tools?.writes ?? [];
  const needsAcceptance =
    writes.length > 0 && (schedule?.accepted_tools ?? []).join() !== writes.join();
  // marcar vale para a lista mostrada: se ela mudar com a tela aberta, a marca cai
  const acceptedNow = acceptedList === writes.join();

  if (isPending) return null;

  return (
    <section aria-label="Agendamento" className="flex flex-col gap-2">
      <h3 className="text-foreground text-[13px] font-medium">Agendamento</h3>
      <p className="text-muted-foreground text-[12px]">
        Roda a suíte sozinha na versão vigente e pega o que muda por fora do prompt: modelo do
        provedor, base reindexada, servidor MCP.
      </p>
      {schedule?.blocked_at && (
        <p className="text-destructive text-[12px]" role="alert">
          A agenda está parada desde {when(schedule.blocked_at)}: falta o aceite do proprietário.
        </p>
      )}
      {toolsFailed && (
        <p className="text-destructive text-[12px]" role="alert">
          Não foi possível conferir quais ferramentas reais a agenda executa.
        </p>
      )}
      {needsAcceptance && (
        <div className="flex flex-col gap-1.5 rounded border border-amber-500/50 px-3 py-2 text-[12px]">
          <p className="text-foreground">
            A cada horário, a suíte chama de verdade ferramentas que podem alterar dados:{" "}
            <strong className="font-medium break-words">{writes.join(", ")}</strong>.
          </p>
          <p className="text-muted-foreground">
            Conta quem o servidor não declara como só de leitura. Se algum nome não alterar nada,
            teste a conexão em Servidores MCP para atualizar a informação.
          </p>
          {isOwner ? (
            <label className="text-foreground flex min-h-6 items-center gap-2">
              <input
                type="checkbox"
                checked={acceptedNow}
                onChange={(e) => setAcceptedList(e.target.checked ? writes.join() : null)}
              />
              Aceito que a agenda execute estas ferramentas
            </label>
          ) : (
            <p className="text-foreground">
              Só o proprietário pode aceitar. Sem ele, simule a resposta delas em todos os casos.
            </p>
          )}
        </div>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <select
          aria-label="Frequência"
          value={chosen}
          onChange={(e) => setPreset(e.target.value)}
          className={selectCls}
        >
          {SCHEDULE_PRESETS.map((option) => (
            <option key={option.cron} value={option.cron}>
              {option.label}
            </option>
          ))}
          <option value={CUSTOM}>Cron personalizado</option>
        </select>
        {chosen === CUSTOM && (
          <input
            aria-label="Expressão cron"
            value={expr}
            onChange={(e) => setCron(e.target.value)}
            placeholder="0 9 * * 1-5"
            className={`${selectCls} w-36 font-mono`}
          />
        )}
        {needsJudge && (
          <select
            aria-label="Modelo do juiz no agendamento"
            value={judgeModel}
            onChange={(e) => setJudge(e.target.value)}
            className={selectCls}
          >
            <option value="">Modelo do juiz</option>
            {judgeModels.map((modelId) => (
              <ModelOption key={modelId} id={modelId} current={judgeModel} />
            ))}
          </select>
        )}
        <Button
          size="sm"
          variant="strong"
          disabled={!expr.trim() || saveSchedule.isPending || (needsAcceptance && !acceptedNow)}
          onClick={() =>
            saveSchedule.mutate({
              cron_expr: expr.trim(),
              timezone: schedule?.timezone ?? "America/Sao_Paulo",
              target: "current",
              judge_model: judgeModel || null,
              enabled: true,
              ...(needsAcceptance ? { accept_tools: writes } : {}),
            })
          }
        >
          {schedule ? "Salvar agendamento" : "Agendar"}
        </Button>
        {schedule && (
          <Button
            size="sm"
            variant="muted"
            disabled={deleteSchedule.isPending}
            onClick={() => deleteSchedule.mutate()}
          >
            Remover
          </Button>
        )}
      </div>
      {saveSchedule.isError && (
        <p className="text-destructive text-[12px]" role="alert">
          {saveSchedule.error.message}
        </p>
      )}
      {schedule && (
        <p className="text-muted-foreground text-[12px]" role="status">
          Próxima execução: {when(schedule.next_run_at)} ({schedule.timezone})
          {schedule.last_attempt_at && ` · último horário: ${when(schedule.last_attempt_at)}`}
        </p>
      )}
      {schedule && <EvalWebhook configId={configId} schedule={schedule} />}
      {schedule?.accepted_tools && schedule.accepted_at && !needsAcceptance && (
        <p className="text-muted-foreground text-[12px]">
          Ferramentas aceitas em {when(schedule.accepted_at)}: {schedule.accepted_tools.join(", ")}.
          Se a lista mudar, a agenda para até um novo aceite.
        </p>
      )}
      {schedule?.last_error && !schedule.blocked_at && (
        <p className="text-destructive text-[12px]">
          O último horário não rodou: {schedule.last_error}.
        </p>
      )}
      {lastRun?.cost != null && (
        <p className="text-muted-foreground text-[11px]">
          Cada execução custa por volta de{" "}
          {lastRun.cost.toLocaleString("pt-BR", {
            style: "currency",
            currency: "USD",
            maximumFractionDigits: 4,
          })}{" "}
          ({lastRun.total_tokens.toLocaleString("pt-BR")} tokens na última).
        </p>
      )}
    </section>
  );
}
