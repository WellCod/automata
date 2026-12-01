"use client";

import { useWorkspaceTab } from "@/lib/workspace-url";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, ArrowLeft, FlaskConical, History, ListChecks } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useId } from "react";
import { Controller, useForm } from "react-hook-form";
import { z } from "zod";
import { EvalSuitePanel } from "@/components/eval-suite-panel";
import { RunsPanel } from "@/components/runs-panel";
import { VersionsPanel } from "@/components/versions-panel";
import { WorkflowEditor } from "@/components/workflow-editor";
import { WorkflowTestPanel } from "@/components/workflow-test-panel";
import client from "@/lib/api/client";
import { apiErrorMessage } from "@/lib/api/errors";
import { useUnsavedChangesWarning } from "@/lib/use-unsaved-changes";
import { cn } from "@/lib/utils";
import { structureErrors, type WorkflowNode } from "@/lib/workflow-tree";
import { Button } from "@/components/ui/button";
import { useCan } from "@/lib/api/users";

const schema = z.object({
  name: z.string().min(1, "Nome obrigatório"),
  description: z.string().min(1, "Descrição obrigatória"),
  // estrutura conferida por structureErrors e de novo pela API
  steps: z.custom<WorkflowNode[]>(),
  // últimos runs levados às etapas (ADR-0038); 0 desliga
  history_runs: z.number().int().min(0).max(5),
});

type FormValues = z.infer<typeof schema>;

const PANEL_TABS = [
  { id: "teste" as const, label: "Teste", icon: FlaskConical },
  { id: "versoes" as const, label: "Versões", icon: History },
  { id: "runs" as const, label: "Execuções", icon: Activity },
  { id: "suite" as const, label: "Suíte", icon: ListChecks },
];

const inputCls =
  "w-full rounded border border-border bg-[var(--input)] px-3 py-1.5 text-[13px] text-foreground placeholder:text-muted-foreground transition-colors focus:border-accent focus:outline-none";

export default function WorkflowEditPage() {
  const canWrite = useCan("configs:write");
  const canPublish = useCan("configs:publish");
  const canRunSuite = useCan("evals:run");
  const canRun = useCan("workflows:run");
  const { id } = useParams<{ id: string }>();
  const fieldId = useId();
  const queryClient = useQueryClient();
  const [activePanel, setActivePanel] = useWorkspaceTab(PANEL_TABS, "teste");

  const { data, isPending } = useQuery({
    queryKey: ["config", id],
    queryFn: async () => {
      const result = await client.GET("/api/v1/configs/{config_id}", {
        params: { path: { config_id: id } },
      });
      if (result.error) throw new Error("Falha ao carregar workflow");
      return result.data!;
    },
  });

  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: { name: "", description: "", steps: [], history_runs: 0 },
  });
  const { reset } = form;
  const isDirty = form.formState.isDirty;
  useUnsavedChangesWarning(isDirty);

  useEffect(() => {
    if (!data) return;
    reset({
      name: data.name,
      description: data.description,
      steps: data.payload?.workflow?.steps ?? [],
      history_runs: data.payload?.workflow?.history_runs ?? 0,
    });
  }, [data, reset]);

  const save = useMutation({
    mutationFn: async (values: FormValues) => {
      const pendencias = structureErrors(values.steps);
      if (pendencias.length > 0) throw new Error(pendencias[0]);
      const result = await client.PUT("/api/v1/configs/{config_id}/draft", {
        params: { path: { config_id: id } },
        body: {
          name: values.name,
          description: values.description,
          payload: {
            schema_version: 2,
            model_id: null,
            metadata: data?.payload?.metadata ?? {},
            workflow: { steps: values.steps, history_runs: values.history_runs },
          },
        },
      });
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao salvar rascunho"));
      return result.data!;
    },
    onSuccess: (_, values) => {
      reset(values);
      void queryClient.invalidateQueries({ queryKey: ["configs"] });
      void queryClient.invalidateQueries({ queryKey: ["config", id] });
      void queryClient.invalidateQueries({ queryKey: ["versions", id] });
    },
  });

  if (isPending) {
    return (
      <div className="border-border bg-background flex h-11 items-center border-b px-6">
        <span className="sr-only">Carregando…</span>
        <div className="bg-muted h-3.5 w-48 animate-pulse rounded" />
      </div>
    );
  }

  const errors = form.formState.errors;

  return (
    <div className="flex min-h-screen flex-col">
      <header className="border-border bg-background sticky top-0 z-10 flex h-11 flex-none items-center justify-between border-b px-6">
        <nav aria-label="Trilha" className="flex items-center gap-2 text-[13px]">
          <Link
            href="/workflows"
            className="text-muted-foreground hover:text-foreground flex min-h-6 items-center gap-1"
          >
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden />
            Workflows
          </Link>
          <span className="text-muted-foreground">/</span>
          <h1 className="text-foreground font-medium">{data?.name ?? "Workflow"}</h1>
        </nav>
        <div className="flex items-center gap-3">
          {save.isError && (
            <span className="text-destructive text-[11px]" role="alert">
              {save.error.message}
            </span>
          )}
          {save.isSuccess && !isDirty && <span className="text-accent text-[11px]">Salvo</span>}
          {canWrite ? (
            <Button type="submit" form="workflow-form" disabled={save.isPending} variant="strong">
              {save.isPending ? "Salvando…" : "Salvar rascunho"}
            </Button>
          ) : (
            <span className="text-muted-foreground text-[11px]">Somente leitura</span>
          )}
        </div>
      </header>

      <div className="flex flex-1 flex-col lg:flex-row">
        <div className="min-w-0 flex-1 px-6 py-6 lg:px-8">
          <form
            id="workflow-form"
            onSubmit={form.handleSubmit((values) => save.mutate(values))}
            className="mx-auto flex max-w-3xl flex-col gap-5"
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

            <Controller
              name="steps"
              control={form.control}
              render={({ field }) => (
                <WorkflowEditor value={field.value} onChange={field.onChange} />
              )}
            />

            <div className="flex flex-col gap-1">
              <label className="text-foreground flex flex-wrap items-center gap-2 text-[13px]">
                Histórico da conversa nas etapas
                <select
                  aria-label="Conversas anteriores levadas às etapas"
                  {...form.register("history_runs", { valueAsNumber: true })}
                  // o inputCls desta página é w-full: aqui o select fica do tamanho da opção
                  className={inputCls.replace("w-full", "w-auto")}
                >
                  {[0, 1, 2, 3, 4, 5].map((runCount) => (
                    <option key={runCount} value={runCount}>
                      {runCount === 0
                        ? "Sem histórico"
                        : runCount === 1
                          ? "Última troca"
                          : `Últimas ${runCount} trocas`}
                    </option>
                  ))}
                </select>
              </label>
              <p className="text-muted-foreground text-[11px]">
                Com histórico, as etapas lembram o que foi dito antes na mesma sessão, e a suíte
                aceita casos com turnos anteriores. Aumenta o contexto e o custo de cada run.
              </p>
            </div>
          </form>
        </div>

        <aside className="border-border bg-background w-full flex-none border-t lg:sticky lg:top-11 lg:max-h-[calc(100vh-2.75rem)] lg:w-[400px] lg:overflow-y-auto lg:border-t-0 lg:border-l">
          <div
            className="border-border flex border-b"
            role="tablist"
            aria-label="Painéis do workflow"
          >
            {PANEL_TABS.map(({ id: pid, label, icon: Icon }) => (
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
            ))}
          </div>
          <div className="p-4" role="tabpanel">
            {/* o teste fica montado: trocar de aba não apaga o progresso */}
            <div hidden={activePanel !== "teste"}>
              {canRun && (
                <WorkflowTestPanel
                  workflowId={id}
                  draftVersionId={data?.draft_version?.id}
                  hasCurrentVersion={Boolean(data?.current_version)}
                  comparison={
                    canWrite && data?.current_version && data.draft_version
                      ? { current: data.current_version, draft: data.draft_version }
                      : undefined
                  }
                />
              )}
            </div>
            {activePanel === "versoes" && (
              <VersionsPanel
                agentId={id}
                comparisonKind={canWrite && canRun ? "workflows" : undefined}
                currentVersionId={data?.current_version?.id}
                draftVersionId={data ? (data.draft_version?.id ?? null) : undefined}
                hasUnsavedChanges={isDirty}
                canPublish={canPublish}
                canRunSuite={canRunSuite}
                suite
              />
            )}
            {activePanel === "runs" && <RunsPanel agentId={id} />}
            {activePanel === "suite" && (
              <EvalSuitePanel
                configId={id}
                kind="workflow"
                draftVersion={data?.draft_version}
                currentVersion={data?.current_version}
              />
            )}
          </div>
        </aside>
      </div>
    </div>
  );
}
