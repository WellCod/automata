"use client";

import { setWorkspaceParam, useWorkspaceParam, useWorkspaceTab } from "@/lib/workspace-url";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Brain,
  Activity,
  ArrowLeft,
  ArrowRight,
  FlaskConical,
  History,
  ListChecks,
  Network,
  Settings2,
  TrendingUp,
} from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useGuardrailFloor } from "@/lib/api/guardrail-floor";
import { useEffect, useRef, useState } from "react";
import { Controller, useForm, useWatch } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";
import { AgentPromptEditor } from "@/components/agent-prompt-editor";
import { CostPanel } from "@/components/cost-panel";
import { DependenciesPanel } from "@/components/dependencies-panel";
import { EvalSuitePanel } from "@/components/eval-suite-panel";
import { LintPanel } from "@/components/lint-panel";
import {
  DEFAULT_GUARDRAILS,
  SAFE_NEW_GUARDRAILS,
  type Guardrails,
  GuardrailsEditor,
  withDefaults,
} from "@/components/guardrails-editor";
import {
  type Conversation,
  ConversationEditor,
  DEFAULT_CONVERSATION,
  withConversationDefaults,
} from "@/components/conversation-editor";
import { KnowledgeSelector } from "@/components/knowledge-selector";
import { McpToolsSelector } from "@/components/mcp-tools-selector";
import { MemoriesPanel } from "@/components/memories-panel";
import {
  DEFAULT_MEMORY,
  type Memory,
  MemoryEditor,
  withMemoryDefaults,
} from "@/components/memory-editor";
import { type OutputSchema, OutputSchemaEditor } from "@/components/output-schema-editor";
import {
  DEFAULT_RUN,
  SAFE_NEW_RUN,
  type RunControls,
  RunControlsEditor,
  withRunDefaults,
} from "@/components/run-controls-editor";
import { MetricsPanel } from "@/components/metrics-panel";
import { ModelSelector } from "@/components/model-selector";
import { RunsPanel } from "@/components/runs-panel";
import { TestPanel } from "@/components/test-panel";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/status-badge";
import { Field, FieldDescription, FieldError, FieldGroup, FieldLabel } from "@/components/ui/field";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { VersionsPanel } from "@/components/versions-panel";
import client from "@/lib/api/client";
import { apiErrorMessage } from "@/lib/api/errors";
import { useUnsavedChangesWarning } from "@/lib/use-unsaved-changes";
import type { components } from "@/lib/api/schema.d.ts";
import { useCan } from "@/lib/api/users";

type AgentConfigDetail = components["schemas"]["AgentConfigDetail"];

const instructionSchema = z.object({
  persona: z.string(),
  situation: z.string(),
  tone: z.string(),
  objective: z.string(),
  guardrails: z.string(),
});

const schema = z.object({
  name: z.string().min(1, "Nome obrigatório"),
  description: z.string().trim().min(1, "Descrição obrigatória"),
  model_id: z.string().min(1, "Modelo obrigatório"),
  capabilities: z.object({
    extended_thinking: z.boolean(),
    structured_output: z.boolean(),
    vision: z.boolean(),
  }),
  instructions: instructionSchema,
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
  // compactação de conversa (ADR-0019), validada pela API
  conversation: z.custom<Conversation>(),
  // memória do usuário (ADR-0025), validada pela API
  memory: z.custom<Memory>(),
  // controle do run e saída estruturada (ADR-0027), validados pela API
  run: z.custom<RunControls>(),
  output_schema: z.custom<OutputSchema | null>(),
});

type FormValues = z.infer<typeof schema>;

const CONFIG_SECTIONS = [
  { id: "basico", label: "Básico" },
  { id: "prompt", label: "Prompt" },
  { id: "recursos", label: "Recursos" },
  { id: "avancado", label: "Avançado" },
] as const;

type ConfigSection = (typeof CONFIG_SECTIONS)[number]["id"];

const sectionCard =
  "border-border bg-card flex min-w-0 flex-col gap-5 rounded-lg border p-4 sm:p-6";

const EMPTY_CAPS = { extended_thinking: false, structured_output: false, vision: false };

const PAGE_TABS = [
  { id: "config" as const, label: "Configuração", icon: Settings2 },
  { id: "dependencias" as const, label: "Dependências", icon: Network },
  { id: "runs" as const, label: "Execuções", icon: Activity },
  { id: "desempenho" as const, label: "Desempenho", icon: TrendingUp },
  { id: "testes" as const, label: "Testes", icon: ListChecks },
  { id: "versoes" as const, label: "Versões", icon: History },
  { id: "memoria" as const, label: "Memória", icon: Brain },
];

const inputCls =
  "w-full rounded border border-border bg-[var(--input)] px-3 py-1.5 text-[13px] text-foreground placeholder:text-muted-foreground transition-colors focus:border-accent focus:outline-none";
const textareaCls = `${inputCls} min-h-18 resize-y`;

// publicada com rascunho por cima, só publicada, só rascunho ou nunca salva
function StatusBadge({ data }: { data: AgentConfigDetail | undefined }) {
  if (!data) return null;
  if (data.current_version && data.draft_version) {
    return <Badge tone="pending">Rascunho pendente</Badge>;
  }
  if (data.current_version) {
    return <Badge tone="active">v{data.current_version.version_number} ativa</Badge>;
  }
  if (data.draft_version) {
    return <Badge tone="pending">Rascunho</Badge>;
  }
  return <Badge tone="neutral">Sem versão</Badge>;
}

export default function AgentEditPage() {
  const { id } = useParams<{ id: string }>();
  const { data: floor } = useGuardrailFloor(id);
  const [tab, setTab] = useWorkspaceTab(PAGE_TABS, "config");
  const sectionParam = useWorkspaceParam("secao");
  const section = CONFIG_SECTIONS.find(({ id }) => id === sectionParam)?.id ?? "basico";
  const setSection = (next: ConfigSection) =>
    setWorkspaceParam("secao", next === "basico" ? null : next);
  const invalidField = useRef<"name" | "description" | "model_id" | null>(null);
  // run escolhido em "Virar caso de teste": a aba Testes abre o caso preenchido
  const [caseFromRun, setCaseFromRun] = useState<string | null>(null);
  // viewer não vê salvar nem o chat de teste, que a API recusaria (UX-06)
  const canWrite = useCan("configs:write");
  const canPublish = useCan("configs:publish");
  const canRunSuite = useCan("evals:run");
  const canRun = useCan("agents:run");
  // a aba de memórias lê dado pessoal de usuário final: só o owner (memories:admin)
  const canSeeMemories = useCan("memories:admin");
  const testSection = useRef<HTMLElement>(null);
  const queryClient = useQueryClient();

  const {
    data,
    isPending: isLoading,
    isError,
    refetch,
  } = useQuery({
    queryKey: ["config", id],
    queryFn: async () => {
      const result = await client.GET("/api/v1/configs/{config_id}", {
        params: { path: { config_id: id } },
      });
      if (result.error) throw new Error("Falha ao carregar agente");
      return result.data!;
    },
  });

  const agentReady = Boolean(data);
  useEffect(() => {
    if (!agentReady || !canRun) return;
    const { hash, search } = window.location;
    if (hash === "#testar" || new URLSearchParams(search).get("tab") === "test") {
      testSection.current?.focus({ preventScroll: true });
      testSection.current?.scrollIntoView?.({ block: "start" });
    }
  }, [id, agentReady, canRun]);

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
      conversation: DEFAULT_CONVERSATION,
      memory: DEFAULT_MEMORY,
      run: DEFAULT_RUN,
      output_schema: null,
    },
  });

  const [capabilities, modelId, instructions, mcpServers, knowledge] = useWatch({
    control: form.control,
    name: ["capabilities", "model_id", "instructions", "mcp_servers", "knowledge"],
  });
  const { reset, setFocus } = form;
  useEffect(() => {
    if (tab === "config" && section === "basico" && invalidField.current) {
      setFocus(invalidField.current);
      invalidField.current = null;
    }
  }, [tab, section, setFocus]);
  const isDirty = form.formState.isDirty;
  useUnsavedChangesWarning(isDirty);

  // refetch (foco na janela, invalidação) não pode apagar o que ainda não foi salvo
  const dirtyRef = useRef(isDirty);
  useEffect(() => {
    dirtyRef.current = isDirty;
  }, [isDirty]);

  useEffect(() => {
    if (!data || dirtyRef.current) return;
    // nunca salvo: o formulário abre com as defesas do ADR-0045 ligadas
    const fresh = !data.current_version && !data.draft_version;
    reset({
      name: data.name,
      description: data.description ?? "",
      model_id: data.payload?.model_id ?? "",
      capabilities: data.payload?.capabilities ?? EMPTY_CAPS,
      instructions: {
        persona: data.payload?.instructions?.persona ?? "",
        situation: data.payload?.instructions?.situation ?? "",
        tone: data.payload?.instructions?.tone ?? "",
        objective: data.payload?.instructions?.objective ?? "",
        guardrails: data.payload?.instructions?.guardrails ?? "",
      },
      mcp_servers: (data.payload?.mcp_servers ?? []).map((binding) => ({
        server_id: binding.server_id,
        tools: binding.tools ?? null,
        require_confirmation: binding.require_confirmation ?? [],
      })),
      knowledge: (data.payload?.knowledge ?? []).map((source) => ({
        base_id: source.base_id,
        max_results: source.max_results ?? 5,
      })),
      guardrails: fresh ? SAFE_NEW_GUARDRAILS : withDefaults(data.payload?.guardrails),
      conversation: withConversationDefaults(data.payload?.conversation),
      memory: withMemoryDefaults(data.payload?.memory),
      run: fresh ? SAFE_NEW_RUN : withRunDefaults(data.payload?.run),
      output_schema: (data.payload?.output_schema as OutputSchema | null | undefined) ?? null,
    });
  }, [data, reset]);

  // salvar grava o rascunho; publicar é outra ação, na aba de versões
  const mutation = useMutation({
    mutationFn: async (values: FormValues) => {
      const result = await client.PUT("/api/v1/configs/{config_id}/draft", {
        params: { path: { config_id: id } },
        body: {
          name: values.name,
          description: values.description ?? "",
          payload: {
            schema_version: 2,
            model_id: values.model_id,
            instructions: values.instructions,
            mcp_servers: values.mcp_servers,
            capabilities: values.capabilities,
            knowledge: values.knowledge,
            guardrails: values.guardrails,
            conversation: values.conversation,
            memory: values.memory,
            run: values.run,
            output_schema: values.output_schema,
            metadata: data?.payload?.metadata ?? {},
          },
        },
      });
      // a validação das seções avançadas é da API: a mensagem dela diz o que corrigir (UX-04)
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao salvar rascunho"));
      return result.data!;
    },
    onSuccess: (_, values) => {
      // limpo antes do reset, para o refetch da invalidação abaixo poder repor o formulário
      dirtyRef.current = false;
      reset(values);
      void queryClient.invalidateQueries({ queryKey: ["configs"] });
      void queryClient.invalidateQueries({ queryKey: ["config", id] });
      toast.success("Rascunho salvo");
    },
  });

  if (isLoading) {
    return (
      <div className="border-border bg-background flex h-11 items-center border-b px-6">
        <span className="sr-only">Carregando…</span>
        <div className="bg-muted h-3.5 w-48 animate-pulse rounded" />
      </div>
    );
  }

  if (isError) {
    return (
      <div className="flex flex-col items-start gap-3 px-6 py-6">
        <p className="text-destructive text-[13px]">Erro ao carregar o agente.</p>
        <div className="flex gap-2">
          <Button onClick={() => void refetch()}>Tentar de novo</Button>
          <Link
            href="/"
            className="border-border text-muted-foreground hover:text-foreground inline-flex h-7 items-center rounded border px-3 text-[11px] font-medium transition-colors"
          >
            Voltar
          </Link>
        </div>
      </div>
    );
  }

  const getPayload = () => {
    const values = form.getValues();
    if (!values.model_id) return null;
    return {
      schema_version: 2 as const,
      model_id: values.model_id,
      instructions: values.instructions,
      mcp_servers: values.mcp_servers,
      capabilities: values.capabilities,
      knowledge: values.knowledge,
      guardrails: values.guardrails,
      conversation: values.conversation,
      memory: values.memory,
      run: values.run,
      output_schema: values.output_schema,
      metadata: data?.payload?.metadata ?? {},
    };
  };

  return (
    <main className="flex min-h-screen flex-col">
      <header className="border-border bg-card sticky top-0 z-10 flex min-h-14 flex-none items-center justify-between gap-3 border-b px-4 md:px-6">
        <div className="flex min-w-0 items-center gap-3">
          <Link
            href="/"
            className="text-muted-foreground hover:border-border hover:text-foreground rounded border border-transparent p-1 transition-colors"
            aria-label="Voltar"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
          </Link>
          <h1 className="text-foreground truncate text-base font-semibold">
            {data?.name ?? "Agente"}
          </h1>
          <span className="hidden sm:contents">
            <StatusBadge data={data} />
          </span>
        </div>
        <div className="flex flex-none items-center gap-3">
          {canRun && (
            <a
              href="#testar"
              aria-label="Ir para o painel de teste"
              className="text-muted-foreground hover:text-accent focus-visible:ring-ring flex size-9 items-center justify-center rounded-md focus-visible:ring-2 focus-visible:outline-none xl:hidden"
            >
              <FlaskConical className="size-4" aria-hidden />
            </a>
          )}
          {isDirty && !mutation.isPending && (
            <span className="hidden text-[11px] text-amber-600 sm:inline dark:text-amber-400">
              Alterações não salvas
            </span>
          )}
          {canWrite ? (
            <Button type="submit" form="agent-form" variant="strong" disabled={mutation.isPending}>
              {mutation.isPending ? "Salvando…" : "Salvar rascunho"}
            </Button>
          ) : (
            <span className="text-muted-foreground text-[11px]">Somente leitura</span>
          )}
        </div>
      </header>

      {mutation.isError && (
        <p
          role="alert"
          className="border-destructive/35 bg-card text-destructive mx-4 mt-3 rounded-md border px-4 py-3 text-sm md:mx-6"
        >
          {mutation.error.message}
        </p>
      )}
      <div className="flex flex-1 flex-col xl:flex-row">
        <Tabs value={tab} onValueChange={setTab} className="min-w-0 flex-1 px-4 pt-2 pb-6 md:px-8">
          <TabsList className="overflow-x-auto">
            {PAGE_TABS.filter((pageTab) => pageTab.id !== "memoria" || canSeeMemories).map(
              ({ id: tid, label, icon: Icon }) => (
                <TabsTrigger key={tid} value={tid}>
                  <Icon />
                  {label}
                </TabsTrigger>
              ),
            )}
          </TabsList>

          {/* sempre montada: o botão do cabeçalho submete o form de qualquer aba */}
          <TabsContent value="config" keepMounted className="pt-4 sm:pt-5">
            <form
              id="agent-form"
              onSubmit={(event) => {
                void form.handleSubmit(
                  (values) => {
                    if (canWrite) mutation.mutate(values);
                  },
                  (errors) => {
                    const target = errors.name
                      ? "name"
                      : errors.description
                        ? "description"
                        : errors.model_id
                          ? "model_id"
                          : null;
                    if (!target) return;
                    if (tab === "config" && section === "basico") {
                      setFocus(target);
                      return;
                    }
                    invalidField.current = target;
                    setTab("config");
                    setSection("basico");
                  },
                )(event);
              }}
              className="mx-auto flex max-w-3xl flex-col gap-4"
            >
              <Tabs
                value={section}
                onValueChange={(next) => {
                  const found = CONFIG_SECTIONS.find(({ id }) => id === next);
                  if (found) setSection(found.id);
                }}
              >
                <TabsList aria-label="Seções da configuração" className="overflow-x-auto">
                  {CONFIG_SECTIONS.map(({ id: key, label }) => (
                    <TabsTrigger key={key} value={key} className="h-10 px-0.5">
                      {label}
                    </TabsTrigger>
                  ))}
                </TabsList>

                <TabsContent value="basico" keepMounted className="pt-4">
                  <section className={sectionCard} aria-labelledby="agent-basics-heading">
                    <div>
                      <h2
                        id="agent-basics-heading"
                        className="text-foreground text-base font-semibold"
                      >
                        Identidade e modelo
                      </h2>
                      <p className="text-muted-foreground mt-1 text-sm">
                        Dê um nome ao agente, descreva para que ele serve e escolha o modelo que vai
                        responder.
                      </p>
                    </div>
                    <fieldset disabled={!canWrite} className="flex min-w-0 flex-col gap-5">
                      <FieldGroup>
                        <Field data-invalid={!!form.formState.errors.name}>
                          <FieldLabel htmlFor="agent-name" className="gap-0.5">
                            Nome<span className="text-destructive">*</span>
                          </FieldLabel>
                          <input
                            id="agent-name"
                            {...form.register("name")}
                            aria-required
                            aria-invalid={!!form.formState.errors.name}
                            aria-describedby={
                              form.formState.errors.name ? "agent-name-error" : undefined
                            }
                            className={inputCls}
                          />
                          <FieldError id="agent-name-error">
                            {form.formState.errors.name?.message}
                          </FieldError>
                        </Field>

                        <Field data-invalid={!!form.formState.errors.description}>
                          <FieldLabel htmlFor="agent-description" className="gap-0.5">
                            Descrição<span className="text-destructive">*</span>
                          </FieldLabel>
                          <FieldDescription id="agent-description-help" className="m-0 text-xs">
                            Diga em uma frase quando usar este agente. A descrição aparece no
                            catálogo e ajuda os times a decidir quando delegar para ele.
                          </FieldDescription>
                          <textarea
                            id="agent-description"
                            {...form.register("description")}
                            aria-required
                            aria-invalid={!!form.formState.errors.description}
                            aria-describedby={
                              form.formState.errors.description
                                ? "agent-description-help agent-description-error"
                                : "agent-description-help"
                            }
                            placeholder="Responde dúvidas sobre pedidos, entregas e trocas."
                            className={textareaCls}
                            rows={2}
                          />
                          <FieldError id="agent-description-error">
                            {form.formState.errors.description?.message}
                          </FieldError>
                        </Field>
                      </FieldGroup>

                      <Controller
                        name="model_id"
                        control={form.control}
                        render={({ field, fieldState }) => (
                          <ModelSelector
                            value={field.value}
                            inputRef={field.ref}
                            capabilities={capabilities}
                            onChange={(modelId, caps) => {
                              field.onChange(modelId);
                              form.setValue("capabilities", caps, { shouldValidate: true });
                              // sem a capability, o schema seria recusado na escrita (ADR-0027)
                              if (
                                !caps.structured_output &&
                                form.getValues("output_schema") != null
                              )
                                form.setValue("output_schema", null, { shouldDirty: true });
                            }}
                            error={fieldState.error?.message}
                          />
                        )}
                      />
                    </fieldset>
                    <div className="border-border flex justify-end border-t pt-4">
                      <Button
                        type="button"
                        variant="muted"
                        onClick={() => {
                          setSection("prompt");
                          requestAnimationFrame(() =>
                            document.getElementById("agent-prompt-heading")?.focus(),
                          );
                        }}
                      >
                        Ir para o prompt <ArrowRight aria-hidden />
                      </Button>
                    </div>
                  </section>
                </TabsContent>

                <TabsContent value="prompt" keepMounted className="pt-4">
                  <section className={sectionCard} aria-labelledby="agent-prompt-heading">
                    <div>
                      <h2
                        id="agent-prompt-heading"
                        tabIndex={-1}
                        className="text-foreground text-base font-semibold"
                      >
                        Instruções do agente
                      </h2>
                      <p className="text-muted-foreground mt-1 text-sm">
                        Comece pelo objetivo e pela persona. Acrescente contexto, tom e limites
                        quando ajudarem a orientar a resposta.
                      </p>
                    </div>
                    <AgentPromptEditor
                      instructions={instructions}
                      registerField={(key) => form.register(`instructions.${key}`)}
                      readOnly={!canWrite}
                    />
                    {canWrite && (
                      <div className="border-border border-t pt-4">
                        <LintPanel getPayload={getPayload} />
                      </div>
                    )}
                  </section>
                </TabsContent>

                <TabsContent value="recursos" keepMounted className="pt-4">
                  <section className={sectionCard} aria-labelledby="agent-resources-heading">
                    <div>
                      <h2
                        id="agent-resources-heading"
                        className="text-foreground text-base font-semibold"
                      >
                        Fontes e ferramentas
                      </h2>
                      <p className="text-muted-foreground mt-1 text-sm">
                        Vincule bases para consultar informações e ferramentas para executar ações.
                        Esta etapa é opcional.
                      </p>
                    </div>
                    <fieldset disabled={!canWrite} className="flex min-w-0 flex-col gap-5">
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
                    </fieldset>
                  </section>
                </TabsContent>

                <TabsContent value="avancado" keepMounted className="pt-4">
                  <section className={sectionCard} aria-labelledby="agent-advanced-heading">
                    <div>
                      <h2
                        id="agent-advanced-heading"
                        className="text-foreground text-base font-semibold"
                      >
                        Comportamento em execução
                      </h2>
                      <p className="text-muted-foreground mt-1 text-sm">
                        Ajuste as regras aplicadas pelo sistema, a memória e o formato da saída
                        quando precisar.
                      </p>
                    </div>
                    <fieldset disabled={!canWrite} className="flex flex-col gap-6">
                      <Controller
                        name="guardrails"
                        control={form.control}
                        render={({ field }) => (
                          <GuardrailsEditor
                            externalResources={mcpServers.length > 0 || knowledge.length > 0}
                            value={field.value}
                            onChange={field.onChange}
                            floor={floor}
                          />
                        )}
                      />

                      <Controller
                        name="conversation"
                        control={form.control}
                        render={({ field }) => (
                          <ConversationEditor value={field.value} onChange={field.onChange} />
                        )}
                      />

                      <Controller
                        name="memory"
                        control={form.control}
                        render={({ field }) => (
                          <MemoryEditor value={field.value} onChange={field.onChange} />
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

                      <Controller
                        name="output_schema"
                        control={form.control}
                        render={({ field }) => (
                          <OutputSchemaEditor
                            value={field.value}
                            modelId={modelId}
                            onChange={(schema) => {
                              field.onChange(schema);
                              // o schema é o que dá sentido à capability (ADR-0027)
                              form.setValue(
                                "capabilities",
                                {
                                  ...form.getValues("capabilities"),
                                  structured_output: schema != null,
                                },
                                { shouldDirty: true },
                              );
                            }}
                          />
                        )}
                      />
                    </fieldset>
                  </section>
                </TabsContent>
              </Tabs>
            </form>
          </TabsContent>

          <TabsContent value="runs" className="pt-5">
            <div className="mx-auto max-w-3xl">
              <RunsPanel
                agentId={id}
                onMakeCase={(runId) => {
                  setCaseFromRun(runId);
                  setTab("testes");
                }}
              />
            </div>
          </TabsContent>

          <TabsContent value="desempenho" className="pt-5">
            <div className="mx-auto flex max-w-3xl flex-col gap-6">
              <MetricsPanel agentId={id} />
              <CostPanel agentId={id} />
            </div>
          </TabsContent>

          <TabsContent value="testes" className="pt-5">
            <div className="mx-auto max-w-3xl">
              <EvalSuitePanel
                configId={id}
                draftVersion={data?.draft_version}
                currentVersion={data?.current_version}
                fromRun={caseFromRun}
                onFromRunDone={() => setCaseFromRun(null)}
              />
            </div>
          </TabsContent>

          <TabsContent value="versoes" className="pt-5">
            <div className="mx-auto max-w-3xl">
              <VersionsPanel
                suite
                canary
                showPublicationImpact
                comparisonKind={canWrite && canRun ? "agents" : undefined}
                agentId={id}
                currentVersionId={data?.current_version?.id}
                draftVersionId={data ? (data.draft_version?.id ?? null) : undefined}
                hasUnsavedChanges={isDirty}
                canPublish={canPublish}
                canRunSuite={canRunSuite}
              />
            </div>
          </TabsContent>
          <TabsContent value="dependencias" className="pt-5">
            <div className="mx-auto max-w-3xl">
              <DependenciesPanel id={id} resource="agent" />
            </div>
          </TabsContent>

          <TabsContent value="memoria" className="pt-5">
            <div className="mx-auto max-w-3xl">
              <MemoriesPanel agentId={id} />
            </div>
          </TabsContent>
        </Tabs>

        {canRun && (
          <aside
            ref={testSection}
            id="testar"
            aria-label="Testar"
            tabIndex={-1}
            className="border-border bg-card focus-visible:ring-ring w-full flex-none scroll-mt-14 border-t focus-visible:ring-2 focus-visible:outline-none focus-visible:ring-inset xl:sticky xl:top-14 xl:max-h-[calc(100vh-3.5rem)] xl:w-[360px] xl:self-start xl:overflow-y-auto xl:border-t-0 xl:border-l 2xl:w-[400px]"
          >
            <div className="border-border flex h-11 items-center gap-2 border-b px-4">
              <FlaskConical className="text-muted-foreground size-4" aria-hidden />
              <h2 className="text-foreground text-sm font-semibold">Testar agente</h2>
            </div>
            <div className="p-4">
              {!data?.draft_version && !data?.current_version ? (
                <p className="text-muted-foreground text-sm leading-relaxed">
                  Salve um rascunho para testar uma resposta. A publicação fica na aba Versões.
                </p>
              ) : (
                <>
                  {isDirty && (
                    <p className="border-border bg-muted text-muted-foreground mb-4 rounded-md border px-3 py-2 text-xs leading-relaxed">
                      O teste usa versões salvas. Salve as alterações para incluí-las no próximo
                      teste.
                    </p>
                  )}
                  <TestPanel
                    agentId={id}
                    draftVersionId={data?.draft_version?.id}
                    hasCurrentVersion={Boolean(data?.current_version)}
                    comparison={
                      canWrite && data?.current_version && data.draft_version
                        ? { current: data.current_version, draft: data.draft_version }
                        : undefined
                    }
                    defaultOpen
                  />
                </>
              )}
            </div>
          </aside>
        )}
      </div>
    </main>
  );
}
