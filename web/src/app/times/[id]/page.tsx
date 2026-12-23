"use client";

import { useWorkspaceTab } from "@/lib/workspace-url";

import { zodResolver } from "@hookform/resolvers/zod";
import {
  Brain,
  Activity,
  ArrowLeft,
  FlaskConical,
  History,
  ListChecks,
  TrendingUp,
} from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useGuardrailFloor } from "@/lib/api/guardrail-floor";
import { useId, useMemo, useState } from "react";
import { Controller, useForm, useWatch } from "react-hook-form";
import { z } from "zod";
import {
  DEFAULT_GUARDRAILS,
  SAFE_NEW_GUARDRAILS,
  type Guardrails,
  GuardrailsEditor,
  withDefaults,
} from "@/components/guardrails-editor";
import { GuardrailSimulator } from "@/components/guardrail-simulator";
import { ConfigLoadError, ConfigLoading } from "@/components/config-load-state";
import { EvalSuitePanel } from "@/components/eval-suite-panel";
import { MemoriesPanel } from "@/components/memories-panel";
import {
  DEFAULT_MEMORY,
  type Memory,
  MemoryEditor,
  withMemoryDefaults,
} from "@/components/memory-editor";
import { KnowledgeSelector } from "@/components/knowledge-selector";
import { McpToolsSelector } from "@/components/mcp-tools-selector";
import { LintPanel } from "@/components/lint-panel";
import { MetricsPanel } from "@/components/metrics-panel";
import { ModelSelector } from "@/components/model-selector";
import {
  DEFAULT_RUN,
  SAFE_NEW_RUN,
  type RunControls,
  RunControlsEditor,
  withRunDefaults,
} from "@/components/run-controls-editor";
import { RunsPanel } from "@/components/runs-panel";
import { TeamMembersPicker, usePublishedAgents } from "@/components/team-members-picker";
import { TestPanel } from "@/components/test-panel";
import { VersionsPanel } from "@/components/versions-panel";
import { type ConfigDetail, type ConfigPayload, useConfigEditor } from "@/lib/use-config-editor";
import { cn } from "@/lib/utils";
import { ConfigLifecycle } from "@/components/config-lifecycle";
import { Button } from "@/components/ui/button";
import { useCan } from "@/lib/api/users";

const MODES = [
  {
    value: "coordinate",
    label: "Coordenar",
    hint: "O líder divide a tarefa, delega a quem precisar e junta as respostas.",
  },
  {
    value: "route",
    label: "Rotear",
    hint: "O líder escolhe um membro e devolve a resposta dele sem reescrever.",
  },
  {
    value: "broadcast",
    label: "Consultar todos",
    hint: "A mesma tarefa vai para todos os membros e o líder consolida.",
  },
  {
    value: "tasks",
    label: "Tarefas",
    hint: "O líder monta uma lista de tarefas e acompanha até concluir.",
  },
] as const;

const schema = z.object({
  name: z.string().min(1, "Nome obrigatório"),
  description: z.string().min(1, "Descrição obrigatória"),
  model_id: z.string().min(1, "Modelo do líder obrigatório"),
  capabilities: z.object({
    extended_thinking: z.boolean(),
    structured_output: z.boolean(),
    vision: z.boolean(),
  }),
  instructions: z.object({
    persona: z.string(),
    situation: z.string(),
    tone: z.string(),
    objective: z.string(),
    guardrails: z.string(),
  }),
  mcp_servers: z.array(
    z.object({
      server_id: z.string(),
      tools: z.array(z.string()).nullable(),
      require_confirmation: z.array(z.string()),
    }),
  ),
  knowledge: z.array(
    z.object({ base_id: z.string(), max_results: z.number().int().min(1).max(20) }),
  ),
  // validado pela API (ADR-0013); o editor só monta o objeto
  guardrails: z.custom<Guardrails>(),
  // limite de tools, retry e reserva do líder (ADR-0027), validados pela API
  run: z.custom<RunControls>(),
  // memória do usuário no time (ADR-0035), validada pela API
  memory: z.custom<Memory>(),
  team: z.object({
    mode: z.enum(["coordinate", "route", "broadcast", "tasks"]),
    members: z
      .array(z.object({ agent_id: z.string(), version_id: z.string().nullable() }))
      .min(1, "Escolha ao menos um membro"),
    max_iterations: z.number().int().min(1).max(50),
    share_member_interactions: z.boolean(),
  }),
});

type FormValues = z.infer<typeof schema>;

const INSTRUCTION_LABELS = {
  persona: "Persona do líder",
  situation: "Situação",
  tone: "Tom",
  objective: "Objetivo",
  guardrails: "Guardrails",
} as const;

const PANEL_TABS = [
  { id: "teste" as const, label: "Teste", icon: FlaskConical },
  { id: "versoes" as const, label: "Versões", icon: History },
  { id: "runs" as const, label: "Execuções", icon: Activity },
  { id: "metricas" as const, label: "Métricas", icon: TrendingUp },
  { id: "suite" as const, label: "Suíte", icon: ListChecks },
  { id: "memoria" as const, label: "Memórias", icon: Brain },
];

const EMPTY_CAPS = { extended_thinking: false, structured_output: false, vision: false };
const inputCls =
  "w-full rounded border border-border bg-[var(--input)] px-3 py-1.5 text-[13px] text-foreground placeholder:text-muted-foreground transition-colors focus:border-accent focus:outline-none";

function toFormValues(detail: ConfigDetail): FormValues {
  const payload = detail.payload;
  // nunca salvo: o formulário abre com as defesas do ADR-0045 ligadas
  const fresh = !detail.current_version && !detail.draft_version;
  return {
    name: detail.name,
    description: detail.description,
    model_id: payload?.model_id ?? "",
    capabilities: payload?.capabilities ?? EMPTY_CAPS,
    instructions: {
      persona: payload?.instructions?.persona ?? "",
      situation: payload?.instructions?.situation ?? "",
      tone: payload?.instructions?.tone ?? "",
      objective: payload?.instructions?.objective ?? "",
      guardrails: payload?.instructions?.guardrails ?? "",
    },
    mcp_servers: (payload?.mcp_servers ?? []).map((binding) => ({
      server_id: binding.server_id,
      tools: binding.tools ?? null,
      require_confirmation: binding.require_confirmation ?? [],
    })),
    knowledge: (payload?.knowledge ?? []).map((source) => ({
      base_id: source.base_id,
      max_results: source.max_results ?? 5,
    })),
    guardrails: fresh ? SAFE_NEW_GUARDRAILS : withDefaults(payload?.guardrails),
    run: fresh ? SAFE_NEW_RUN : withRunDefaults(payload?.run),
    memory: withMemoryDefaults(payload?.memory),
    team: {
      mode: payload?.team?.mode ?? "coordinate",
      members: (payload?.team?.members ?? []).map((member) => ({
        agent_id: member.agent_id,
        version_id: member.version_id ?? null,
      })),
      max_iterations: payload?.team?.max_iterations ?? 10,
      share_member_interactions: payload?.team?.share_member_interactions ?? false,
    },
  };
}

function toPayload(values: FormValues, savedPayload: ConfigDetail["payload"]): ConfigPayload {
  return {
    schema_version: 2,
    model_id: values.model_id,
    instructions: values.instructions,
    mcp_servers: values.mcp_servers,
    capabilities: values.capabilities,
    knowledge: values.knowledge,
    guardrails: values.guardrails,
    metadata: savedPayload?.metadata ?? {},
    run: values.run,
    memory: values.memory,
    // schema do líder só pela API por enquanto: repassa o da versão (ADR-0027)
    output_schema: savedPayload?.output_schema,
    team: values.team,
  };
}

export default function TeamEditPage() {
  const canWrite = useCan("configs:write");
  const canPublish = useCan("configs:publish");
  const canRunSuite = useCan("evals:run");
  // a aba de memórias lê dado pessoal de usuário final: só o owner (memories:admin)
  const canSeeMemories = useCan("memories:admin");
  const canRun = useCan("teams:run");
  const { id } = useParams<{ id: string }>();
  const { data: floor } = useGuardrailFloor(id);
  const fieldId = useId();
  const [activePanel, setActivePanel] = useWorkspaceTab(PANEL_TABS, "teste");
  const [caseFromRun, setCaseFromRun] = useState<string | null>(null);
  const { data: agents } = usePublishedAgents();
  const memberNames = useMemo(
    () => Object.fromEntries((agents ?? []).map((a) => [a.id, a.name])),
    [agents],
  );

  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      name: "",
      description: "",
      model_id: "",
      capabilities: EMPTY_CAPS,
      instructions: { persona: "", situation: "", tone: "", objective: "", guardrails: "" },
      mcp_servers: [],
      knowledge: [],
      guardrails: DEFAULT_GUARDRAILS,
      run: DEFAULT_RUN,
      memory: DEFAULT_MEMORY,
      team: {
        mode: "coordinate",
        members: [],
        max_iterations: 10,
        share_member_interactions: false,
      },
    },
  });
  const mode = useWatch({ control: form.control, name: "team.mode" });
  const [capabilities, mcpServers, knowledge, modelId] = useWatch({
    control: form.control,
    name: ["capabilities", "mcp_servers", "knowledge", "model_id"],
  });

  const { data, isPending, loadFailed, refetch, isDirty, save, conflict, discardAndReload } =
    useConfigEditor({
      configId: id,
      form,
      toFormValues,
      toPayload,
    });

  if (isPending) return <ConfigLoading />;
  if (loadFailed) {
    return (
      <ConfigLoadError
        message="Erro ao carregar o time."
        backHref="/times"
        onRetry={() => void refetch()}
      />
    );
  }

  const errors = form.formState.errors;
  const getPayload = () => {
    const values = form.getValues();
    return values.model_id ? toPayload(values, data?.payload ?? null) : null;
  };

  return (
    <div className="flex min-h-screen flex-col">
      <header className="border-border bg-background sticky top-0 z-10 flex h-11 flex-none items-center justify-between border-b px-6">
        <nav aria-label="Trilha" className="flex items-center gap-2 text-[13px]">
          <Link
            href="/times"
            className="text-muted-foreground hover:text-foreground flex min-h-6 items-center gap-1"
          >
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden />
            Times
          </Link>
          <span className="text-muted-foreground">/</span>
          <h1 className="text-foreground font-medium">{data?.name ?? "Time"}</h1>
        </nav>
        <div className="flex items-center gap-3">
          {save.isError && (
            <span className="text-destructive text-[11px]" role="alert">
              {save.error.message}
            </span>
          )}
          {isDirty && !save.isPending && (
            <span className="hidden text-[11px] text-amber-600 sm:inline dark:text-amber-400">
              Alterações não salvas
            </span>
          )}
          {save.isSuccess && !isDirty && <span className="text-accent text-[11px]">Salvo</span>}
          {canWrite ? (
            <Button type="submit" form="team-form" disabled={save.isPending} variant="strong">
              {save.isPending ? "Salvando…" : "Salvar rascunho"}
            </Button>
          ) : (
            <span className="text-muted-foreground text-[11px]">Somente leitura</span>
          )}
        </div>
      </header>

      {data && (
        <ConfigLifecycle
          config={data}
          basePath="/times"
          canWrite={canWrite}
          conflict={conflict ? discardAndReload : undefined}
        />
      )}

      <div className="flex flex-1 flex-col lg:flex-row">
        <div className="min-w-0 flex-1 px-6 py-6 lg:px-8">
          <form
            id="team-form"
            onSubmit={form.handleSubmit((values) => save.mutate(values))}
            className="mx-auto flex max-w-2xl flex-col gap-5"
          >
            <div className="flex flex-col gap-1">
              <label
                htmlFor={`${fieldId}-name`}
                className="text-foreground text-[13px] font-medium"
              >
                Nome<span className="text-destructive ml-0.5">*</span>
              </label>
              <input id={`${fieldId}-name`} {...form.register("name")} className={inputCls} />
              {errors.name && <p className="text-destructive text-[11px]">{errors.name.message}</p>}
            </div>

            <div className="flex flex-col gap-1">
              <label
                htmlFor={`${fieldId}-desc`}
                className="text-foreground text-[13px] font-medium"
              >
                Descrição<span className="text-destructive ml-0.5">*</span>
              </label>
              <textarea
                id={`${fieldId}-desc`}
                {...form.register("description")}
                rows={2}
                className={`${inputCls} resize-y`}
              />
              {errors.description && (
                <p className="text-destructive text-[11px]">{errors.description.message}</p>
              )}
            </div>

            <fieldset className="border-border flex flex-col gap-2 rounded border px-4 pt-3 pb-4">
              <legend className="text-foreground px-1 text-[13px] font-medium">
                Como o líder coordena
              </legend>
              {MODES.map((mode) => (
                <label key={mode.value} className="flex items-start gap-2">
                  <input
                    type="radio"
                    value={mode.value}
                    {...form.register("team.mode")}
                    className="mt-0.5"
                  />
                  <span>
                    <span className="text-foreground block text-[13px]">{mode.label}</span>
                    <span className="text-muted-foreground block text-[11px]">{mode.hint}</span>
                  </span>
                </label>
              ))}
              <div className="mt-2 flex flex-wrap items-center gap-4">
                <label className="flex items-center gap-2 text-[13px]">
                  <span className="text-foreground">Máximo de iterações</span>
                  <input
                    type="number"
                    min={1}
                    max={50}
                    {...form.register("team.max_iterations", { valueAsNumber: true })}
                    className={`${inputCls} w-20`}
                  />
                </label>
                <label className="flex items-center gap-2 text-[13px]">
                  <input type="checkbox" {...form.register("team.share_member_interactions")} />
                  <span className="text-foreground">Membros veem o que os outros responderam</span>
                </label>
              </div>
              {mode === "route" && (
                <p className="text-muted-foreground text-[11px]">
                  Em roteamento, descrições parecidas entre membros fazem o líder escolher errado.
                </p>
              )}
            </fieldset>

            <Controller
              name="team.members"
              control={form.control}
              render={({ field, fieldState }) => (
                <TeamMembersPicker
                  value={field.value}
                  onChange={field.onChange}
                  error={fieldState.error?.message}
                />
              )}
            />

            <Controller
              name="model_id"
              control={form.control}
              render={({ field, fieldState }) => (
                <ModelSelector
                  value={field.value}
                  capabilities={capabilities}
                  onChange={(modelId, caps) => {
                    field.onChange(modelId);
                    form.setValue("capabilities", caps, { shouldValidate: true });
                  }}
                  error={fieldState.error?.message}
                />
              )}
            />

            <fieldset className="border-border flex flex-col gap-4 rounded border px-4 pt-3 pb-4">
              <legend className="text-foreground px-1 text-[13px] font-medium">
                Instruções do líder
              </legend>
              {(Object.keys(INSTRUCTION_LABELS) as (keyof typeof INSTRUCTION_LABELS)[]).map(
                (key) => (
                  <div key={key} className="flex flex-col gap-1">
                    <label
                      htmlFor={`${fieldId}-${key}`}
                      className="text-foreground text-[13px] font-medium"
                    >
                      {INSTRUCTION_LABELS[key]}
                    </label>
                    <textarea
                      id={`${fieldId}-${key}`}
                      {...form.register(`instructions.${key}`)}
                      rows={3}
                      className={`${inputCls} min-h-24 resize-y`}
                    />
                  </div>
                ),
              )}
            </fieldset>

            <Controller
              name="mcp_servers"
              control={form.control}
              render={({ field }) => (
                <McpToolsSelector value={field.value} onChange={field.onChange} />
              )}
            />

            <Controller
              name="knowledge"
              control={form.control}
              render={({ field }) => (
                <KnowledgeSelector value={field.value} onChange={field.onChange} />
              )}
            />

            <Controller
              name="guardrails"
              control={form.control}
              render={({ field }) => (
                <>
                  <GuardrailsEditor
                    externalResources={mcpServers.length > 0 || knowledge.length > 0}
                    value={field.value}
                    onChange={field.onChange}
                    floor={floor}
                  />
                  <GuardrailSimulator configId={id} guardrails={field.value} />
                </>
              )}
            />

            <Controller
              name="memory"
              control={form.control}
              render={({ field }) => (
                <MemoryEditor value={field.value} onChange={field.onChange} team />
              )}
            />

            <Controller
              name="run"
              control={form.control}
              render={({ field }) => (
                <RunControlsEditor
                  value={field.value}
                  onChange={field.onChange}
                  modelId={modelId}
                  capabilities={capabilities}
                />
              )}
            />
          </form>
          {canWrite && (
            <div className="border-border mx-auto mt-5 max-w-3xl border-t pt-4">
              <LintPanel getPayload={getPayload} />
            </div>
          )}
        </div>

        <aside className="border-border bg-background w-full flex-none border-t lg:sticky lg:top-11 lg:max-h-[calc(100vh-2.75rem)] lg:w-[400px] lg:overflow-y-auto lg:border-t-0 lg:border-l">
          <div className="border-border flex border-b" role="tablist" aria-label="Painéis do time">
            {PANEL_TABS.filter((panelTab) => panelTab.id !== "memoria" || canSeeMemories).map(
              ({ id: pid, label, icon: Icon }) => (
                <button
                  key={pid}
                  type="button"
                  role="tab"
                  aria-selected={activePanel === pid}
                  onClick={() => setActivePanel(pid)}
                  className={cn(
                    "flex flex-1 flex-col items-center gap-1 px-1 py-2.5 text-[11px] font-medium transition-colors",
                    activePanel === pid
                      ? "border-accent text-accent border-b"
                      : "text-muted-foreground hover:text-foreground",
                  )}
                >
                  <Icon className="h-3.5 w-3.5" aria-hidden />
                  {label}
                </button>
              ),
            )}
          </div>
          <div className="p-4" role="tabpanel">
            {/* o teste fica montado: trocar de aba não apaga a conversa */}
            <div hidden={activePanel !== "teste"}>
              {canRun && (
                <TestPanel
                  agentId={id}
                  kind="team"
                  memberNames={memberNames}
                  draftVersionId={data?.draft_version?.id}
                  hasCurrentVersion={Boolean(data?.current_version)}
                  comparison={
                    canWrite && data?.current_version && data.draft_version
                      ? { current: data.current_version, draft: data.draft_version }
                      : undefined
                  }
                  defaultOpen
                />
              )}
            </div>
            {activePanel === "versoes" && (
              <VersionsPanel
                agentId={id}
                suite
                canary
                showPublicationImpact
                comparisonKind={canWrite && canRun ? "teams" : undefined}
                currentVersionId={data?.current_version?.id}
                draftVersionId={data ? (data.draft_version?.id ?? null) : undefined}
                hasUnsavedChanges={isDirty}
                canPublish={canPublish}
                canRunSuite={canRunSuite}
                onMakeCase={(runId) => {
                  setCaseFromRun(runId);
                  setActivePanel("suite");
                }}
              />
            )}
            {activePanel === "runs" && (
              <RunsPanel
                agentId={id}
                onMakeCase={(runId) => {
                  setCaseFromRun(runId);
                  setActivePanel("suite");
                }}
              />
            )}
            {activePanel === "metricas" && <MetricsPanel agentId={id} />}
            {activePanel === "memoria" && <MemoriesPanel agentId={id} />}
            {activePanel === "suite" && (
              <EvalSuitePanel
                configId={id}
                draftVersion={data?.draft_version}
                currentVersion={data?.current_version}
                fromRun={caseFromRun}
                onFromRunDone={() => setCaseFromRun(null)}
              />
            )}
          </div>
        </aside>
      </div>
    </div>
  );
}
