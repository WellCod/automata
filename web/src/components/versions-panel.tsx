"use client";

import { Dialog } from "@base-ui/react/dialog";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";
import { AuditLog } from "@/components/audit-log";
import { CanaryPanel, useCanary } from "@/components/canary-panel";
import { PublishPreview } from "@/components/publish-preview";
import { ShareLinks } from "@/components/share-links";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/status-badge";
import client from "@/lib/api/client";
import { apiErrorMessage } from "@/lib/api/errors";
import { useVersionMcpCheck } from "@/lib/api/version-mcp-check";
import { useEvalCases, useEvalSettings, useStartEvalRun } from "@/lib/api/evals";
import { useMe } from "@/lib/api/users";
import type { components } from "@/lib/api/schema.d.ts";
import type { ComparisonKind } from "@/lib/run-comparison";

type AgentConfigVersionDetail = components["schemas"]["AgentConfigVersionDetail"];
type ConfigPayload = components["schemas"]["ConfigPayload"];

interface Props {
  agentId: string;
  // versão em produção vem do detalhe do agente: depois de um rollback ela não é a publicada mais recente
  currentVersionId?: string | null;
  // rascunho de verdade do config: versões antigas seguem com status draft depois de publicadas
  draftVersionId?: string | null;
  hasUnsavedChanges?: boolean;
  canPublish?: boolean;
  canRunSuite?: boolean;
  showPublicationImpact?: boolean;
  comparisonKind?: ComparisonKind;
  suite?: boolean;
  // liberação gradual (ADR-0040): agente e time
  canary?: boolean;
  // comentário de um link de teste levado à suíte; workflow ainda não tem
  onMakeCase?: (runId: string) => void;
}

function OwnerHistory({ configId }: { configId: string }) {
  const { data: me } = useMe();
  if (me?.role !== "owner") return null;
  return (
    <section aria-label="Histórico de ações" className="flex flex-col gap-1 pt-2">
      <h3 className="text-foreground text-[13px] font-medium">Histórico de ações</h3>
      <AuditLog configId={configId} />
    </section>
  );
}

type PublishInput = components["schemas"]["PublishInput"];
type Rollback = { versionId: string; versionNumber: number; needsMcpCheck: boolean };

const STATUS_LABELS: Record<string, string> = {
  draft: "Rascunho",
  published: "Publicado",
};

const STATUS_CLS: Record<string, string> = {
  draft: "text-amber-600 dark:text-amber-400",
  published: "text-accent",
};

function compressionText(
  compression: NonNullable<ConfigPayload["run"]>["compress_tool_results"] | undefined,
): string {
  if (!compression) return "desligada";
  const parts = [`após ${compression.after_results ?? 3}`];
  if (compression.token_limit) parts.push(`${compression.token_limit} tokens`);
  if (compression.model_id) parts.push(compression.model_id);
  return parts.join(", ");
}

/** Campos que mudam do payload vigente para o do rascunho, em frases curtas para a lista de versões. */
function diffPayload(current: ConfigPayload, draft: ConfigPayload): string[] {
  const diffs: string[] = [];
  if (current.model_id !== draft.model_id)
    diffs.push(`modelo: ${current.model_id} → ${draft.model_id}`);
  const instrKeys = ["persona", "situation", "tone", "objective", "guardrails"] as const;
  for (const key of instrKeys) {
    if ((current.instructions?.[key] ?? "") !== (draft.instructions?.[key] ?? ""))
      diffs.push(`instruções.${key}`);
  }
  const capKeys = ["extended_thinking", "structured_output", "vision"] as const;
  for (const key of capKeys) {
    if ((current.capabilities?.[key] ?? false) !== (draft.capabilities?.[key] ?? false)) {
      diffs.push(`capabilities.${key}`);
    }
  }
  // controle do run e schema (ADR-0027): mudar o schema muda o contrato de quem integra
  const runA: Partial<NonNullable<ConfigPayload["run"]>> = current.run ?? {};
  const runB: Partial<NonNullable<ConfigPayload["run"]>> = draft.run ?? {};
  // campo ausente em versão antiga vale o padrão da API; `null` é sem prazo
  const deadline = (run: { approval_timeout_hours?: number | null }) =>
    run.approval_timeout_hours === undefined ? 72 : run.approval_timeout_hours;
  if (deadline(runA) !== deadline(runB)) {
    const label = (hours: number | null) => (hours === null ? "sem" : `${hours} h`);
    diffs.push(`prazo da aprovação: ${label(deadline(runA))} → ${label(deadline(runB))}`);
  }
  if (JSON.stringify(runA.approvers ?? null) !== JSON.stringify(runB.approvers ?? null))
    diffs.push("quem aprova as ferramentas");
  if ((runA.tool_call_limit ?? null) !== (runB.tool_call_limit ?? null))
    diffs.push(
      `limite de tools: ${runA.tool_call_limit ?? "sem"} → ${runB.tool_call_limit ?? "sem"}`,
    );
  if ((runA.provider_retries ?? 0) !== (runB.provider_retries ?? 0))
    diffs.push(`retry do provedor: ${runA.provider_retries ?? 0} → ${runB.provider_retries ?? 0}`);
  const fallA = (runA.fallback_models ?? []).join(", ") || "nenhum";
  const fallB = (runB.fallback_models ?? []).join(", ") || "nenhum";
  if (fallA !== fallB) diffs.push(`modelos reserva: ${fallA} → ${fallB}`);
  const compA = compressionText(runA.compress_tool_results);
  const compB = compressionText(runB.compress_tool_results);
  if (compA !== compB) diffs.push(`compressão de tool: ${compA} → ${compB}`);
  if ((runA.max_cost_usd ?? null) !== (runB.max_cost_usd ?? null))
    diffs.push(
      `teto de custo por resposta: ${runA.max_cost_usd ?? "sem"} → ${runB.max_cost_usd ?? "sem"}`,
    );
  const schemaA = current.output_schema ? JSON.stringify(current.output_schema) : null;
  const schemaB = draft.output_schema ? JSON.stringify(draft.output_schema) : null;
  if (schemaA !== schemaB)
    diffs.push(
      schemaA === null
        ? "schema de saída ligado"
        : schemaB === null
          ? "schema de saída desligado"
          : "schema de saída alterado",
    );
  return diffs;
}

export function VersionsPanel({
  agentId,
  currentVersionId,
  draftVersionId,
  hasUnsavedChanges = false,
  canPublish = true,
  canRunSuite = false,
  showPublicationImpact = false,
  comparisonKind,
  suite = false,
  canary = false,
  onMakeCase,
}: Props) {
  const queryClient = useQueryClient();
  const [preview, setPreview] = useState<PublishInput | null>(null);
  const [comparisonRunning, setComparisonRunning] = useState(false);
  const [clearConfirmationOpen, setClearConfirmationOpen] = useState(false);
  const [rollback, setRollback] = useState<Rollback | null>(null);
  const evalSettings = useEvalSettings(agentId, suite && (canary || preview !== null));
  const { data: settings } = evalSettings;
  const evalCases = useEvalCases(agentId, suite && preview !== null);
  const startSuite = useStartEvalRun(agentId);
  const blocked = suite && !!settings?.require_passing_evals && !settings.can_publish;
  const { data: canaryState } = useCanary(agentId, canary);
  const canaryOn = !!canaryState?.active;
  const canaryVersionId = canaryState?.canary?.version_id;

  const {
    data: versions,
    isPending,
    isError,
  } = useQuery<AgentConfigVersionDetail[]>({
    queryKey: ["versions", agentId],
    queryFn: async () => {
      const result = await client.GET("/api/v1/configs/{config_id}/versions", {
        params: { path: { config_id: agentId } },
      });
      if (result.error) throw new Error("Falha ao carregar versões");
      return result.data!;
    },
  });

  const publishMutation = useMutation({
    mutationFn: async (body: PublishInput) => {
      const result = await client.POST("/api/v1/configs/{config_id}/publish", {
        params: { path: { config_id: agentId } },
        body,
      });
      // o 409 do gate explica por que não publicou
      if (result.error) {
        if (result.response?.status === 409) {
          void queryClient.invalidateQueries({ queryKey: ["config", agentId] });
          void queryClient.invalidateQueries({ queryKey: ["versions", agentId] });
          void queryClient.invalidateQueries({ queryKey: ["eval-settings", agentId] });
        }
        throw new Error(apiErrorMessage(result.error, "Erro ao publicar. Tente novamente."));
      }
      return result.data!;
    },
    onSuccess: (version) => {
      setPreview(null);
      toast.success(`v${version.version_number} publicada`);
      void queryClient.invalidateQueries({ queryKey: ["versions", agentId] });
      void queryClient.invalidateQueries({ queryKey: ["config", agentId] });
      void queryClient.invalidateQueries({ queryKey: ["configs"] });
      void queryClient.invalidateQueries({ queryKey: ["eval-settings", agentId] });
      void queryClient.invalidateQueries({ queryKey: ["canary", agentId] });
      void queryClient.invalidateQueries({ queryKey: ["audit"] });
    },
  });

  const rollbackCheck = useVersionMcpCheck(
    agentId,
    rollback?.needsMcpCheck ? rollback.versionId : undefined,
  );

  const rollbackMutation = useMutation({
    mutationFn: async (versionId: string) => {
      const result = await client.POST("/api/v1/configs/{config_id}/rollback", {
        params: { path: { config_id: agentId } },
        body: { version_id: versionId },
      });
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao reverter."));
      return result.data!;
    },
    onSuccess: (version) => {
      setRollback(null);
      toast.success(`v${version.version_number} ativa de novo`);
      void queryClient.invalidateQueries({ queryKey: ["versions", agentId] });
      void queryClient.invalidateQueries({ queryKey: ["config", agentId] });
      void queryClient.invalidateQueries({ queryKey: ["configs"] });
      void queryClient.invalidateQueries({ queryKey: ["canary", agentId] });
      void queryClient.invalidateQueries({ queryKey: ["audit"] });
    },
  });

  const draft =
    draftVersionId === undefined
      ? versions?.find((version) => version.status === "draft")
      : versions?.find((version) => version.id === draftVersionId);
  const current = versions?.find((version) => version.id === currentVersionId);
  const busy = publishMutation.isPending || rollbackMutation.isPending;
  const rollbackIssues = rollbackCheck.data?.issues ?? [];
  const checkingRollback = rollback?.needsMcpCheck === true && rollbackCheck.isFetching;
  const rollbackError = rollbackMutation.error ?? rollbackCheck.error;
  const rollbackBlocked =
    rollbackMutation.isPending ||
    rollbackError !== null ||
    (rollback?.needsMcpCheck === true &&
      (checkingRollback || !rollbackCheck.isSuccess || rollbackIssues.length > 0));
  const previewDraft = versions?.find((version) => version.id === preview?.draft_version_id);
  const previewCurrent = versions?.find((version) => version.id === preview?.current_version_id);
  const stale =
    preview !== null &&
    (preview.draft_version_id !== draft?.id ||
      preview.current_version_id !== (currentVersionId ?? null));
  const matchingSettings = settings?.draft_version_id === previewDraft?.id ? settings : undefined;
  const waiting =
    suite &&
    !evalSettings.isError &&
    (evalSettings.isPending || (!!settings && !matchingSettings && evalSettings.isFetching));

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center justify-between">
        <h2 className="text-foreground text-[13px] font-medium">Versões</h2>
        <Dialog.Root
          open={preview !== null}
          disablePointerDismissal={clearConfirmationOpen}
          onOpenChange={(open, event) => {
            if (publishMutation.isPending || comparisonRunning || startSuite.isPending) {
              event.cancel();
              return;
            }
            if (open && draft) {
              publishMutation.reset();
              startSuite.reset();
              setPreview({
                draft_version_id: draft.id,
                current_version_id: currentVersionId ?? null,
              });
              if (suite) void evalSettings.refetch();
            } else {
              setPreview(null);
            }
          }}
        >
          {canPublish && draft && (
            <Dialog.Trigger
              render={<Button variant="accent" disabled={busy || rollback !== null} />}
            >
              Prévia de publicação
            </Dialog.Trigger>
          )}
          {preview && previewDraft && (
            <PublishPreview
              configId={agentId}
              draft={previewDraft}
              current={previewCurrent}
              impactConfigId={showPublicationImpact ? agentId : undefined}
              comparison={comparisonKind ? { configId: agentId, kind: comparisonKind } : undefined}
              comparisonRunning={comparisonRunning}
              onComparisonRunningChange={setComparisonRunning}
              onClearConfirmationOpenChange={setClearConfirmationOpen}
              suite={suite}
              waiting={waiting}
              settings={matchingSettings}
              caseCount={evalCases.data?.length}
              suiteAction={
                suite && canRunSuite
                  ? {
                      cases: evalCases.data,
                      casesError: evalCases.isError,
                      retryCases: () => {
                        void evalCases.refetch();
                      },
                      starting: startSuite.isPending,
                      error: startSuite.error?.message,
                      start: (judgeModel) =>
                        startSuite.mutate({
                          version_id: previewDraft.id,
                          judge_model: judgeModel,
                        }),
                    }
                  : undefined
              }
              canaryOn={canaryOn}
              hasUnsavedChanges={hasUnsavedChanges}
              stale={stale || (preview.current_version_id !== null && !previewCurrent)}
              busy={publishMutation.isPending}
              error={publishMutation.error?.message}
              onConfirm={(label) => publishMutation.mutate({ ...preview, ...(label && { label }) })}
            />
          )}
        </Dialog.Root>
      </div>

      {rollback && (
        <div
          role="alertdialog"
          aria-label="Confirmar"
          className="border-border bg-card flex flex-col gap-2 rounded border px-3 py-2"
        >
          <p className="text-foreground text-[13px]">
            Reverter para v{rollback.versionNumber}? Ela volta a responder em produção.
          </p>
          {canaryOn && (
            <p className="text-[11px] text-amber-600 dark:text-amber-400">
              O canário em andamento é desligado.
            </p>
          )}
          {checkingRollback && (
            <p className="text-muted-foreground text-xs" role="status">
              Verificando ferramentas MCP…
            </p>
          )}
          {rollbackError && (
            <p className="text-destructive text-xs wrap-anywhere" role="alert">
              {rollbackError.message}
            </p>
          )}
          {rollbackIssues.length > 0 && !checkingRollback && !rollbackError && (
            <div
              className="text-foreground border-border rounded border px-3 py-2 text-xs"
              role="alert"
            >
              <p className="font-medium">Esta versão tem permissões MCP indisponíveis.</p>
              <ul className="text-muted-foreground mt-1 list-disc pl-4 wrap-anywhere">
                {rollbackIssues.map((issue) => (
                  <li key={issue}>{issue}</li>
                ))}
              </ul>
            </div>
          )}
          <div className="flex flex-wrap justify-end gap-2">
            <Button
              size="sm"
              disabled={rollbackMutation.isPending}
              onClick={() => setRollback(null)}
            >
              Cancelar
            </Button>
            <Button
              variant="accent"
              size="sm"
              disabled={rollbackBlocked}
              onClick={() => rollbackMutation.mutate(rollback.versionId)}
            >
              {rollbackMutation.isPending ? "Revertendo…" : "Confirmar reversão"}
            </Button>
          </div>
        </div>
      )}

      {canary && versions && (
        <CanaryPanel
          configId={agentId}
          versions={versions}
          currentVersionId={currentVersionId}
          draftVersionId={draft?.id ?? null}
          draftBlocked={blocked}
        />
      )}

      {isPending && <p className="text-muted-foreground text-[13px]">Carregando…</p>}
      {isError && <p className="text-destructive text-[13px]">Erro ao carregar versões.</p>}

      {!isPending && !isError && versions && versions.length === 0 && (
        <p className="text-muted-foreground text-[13px]">Nenhuma versão salva.</p>
      )}

      {!isPending && !isError && versions && versions.length > 0 && (
        <ul className="flex flex-col gap-1">
          {versions.map((version) => {
            const diffs =
              version.status === "draft" && current
                ? [
                    ...(current.name !== version.name ? ["nome"] : []),
                    ...(current.description !== version.description ? ["descrição"] : []),
                    ...diffPayload(current.payload, version.payload),
                  ]
                : [];

            return (
              <li
                key={version.id}
                className="border-border bg-card flex flex-col gap-1 rounded border px-3 py-2"
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="text-foreground text-[13px] font-medium">
                      v{version.version_number}
                    </span>
                    <span
                      className={`text-[11px] font-medium ${STATUS_CLS[version.status] ?? "text-muted-foreground"}`}
                    >
                      {STATUS_LABELS[version.status] ?? version.status}
                    </span>
                    <span className="text-muted-foreground text-[11px]">{version.author}</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="text-muted-foreground text-[11px]">
                      {new Date(version.created_at).toLocaleDateString("pt-BR")}
                    </span>
                    {version.id === currentVersionId && <Badge tone="active">Ativa</Badge>}
                    {version.id === canaryVersionId && (
                      <Badge tone="pending">Canário {canaryState?.percent}%</Badge>
                    )}
                    {canPublish &&
                      version.status === "published" &&
                      version.id !== currentVersionId &&
                      version.id !== canaryVersionId && (
                        <Button
                          size="xs"
                          onClick={() => {
                            rollbackMutation.reset();
                            setRollback({
                              versionId: version.id,
                              versionNumber: version.version_number,
                              needsMcpCheck:
                                version.payload.mcp_servers?.some(
                                  (binding) => (binding.tools?.length ?? 0) > 0,
                                ) ?? false,
                            });
                          }}
                          disabled={busy || rollback !== null}
                        >
                          Reverter
                        </Button>
                      )}
                  </div>
                </div>
                {version.label && (
                  <p className="text-foreground text-xs wrap-anywhere">{version.label}</p>
                )}
                {diffs.length > 0 && (
                  <p className="text-muted-foreground text-[11px]">Alterado: {diffs.join(", ")}</p>
                )}
              </li>
            );
          })}
        </ul>
      )}

      {versions && (
        <ShareLinks
          configId={agentId}
          versions={versions}
          suggestedVersionId={draft?.id ?? currentVersionId}
          onMakeCase={onMakeCase}
        />
      )}

      {/* a trilha é só do owner (ADR-0041) */}
      {canary && <OwnerHistory configId={agentId} />}
    </div>
  );
}
