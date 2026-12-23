"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useId, useState } from "react";
import { toast } from "sonner";
import {
  ReceiptActions,
  RetryButton,
  type RetryRequest,
  splitIds,
  SubjectIdNeededError,
} from "@/components/data-subject-request-actions";
import { LimitNotice } from "@/components/ui/limit-notice";
import { Button } from "@/components/ui/button";
import client from "@/lib/api/client";
import { apiErrorMessage } from "@/lib/api/errors";
import type { components } from "@/lib/api/schema.d.ts";

export type SubjectInventory = components["schemas"]["SubjectInventory"];
export type DataSubjectRequest = components["schemas"]["DataSubjectRequestResponse"];

export const COUNT_LABELS: Record<string, string> = {
  sessions: "Conversas",
  runs: "Runs da conversa",
  memories: "Memórias",
  approvals: "Aprovações",
  tool_results: "Resultados de tool",
  traces: "Traces",
  spans: "Spans",
  transcripts: "Transcrições",
  compactions: "Compactações",
  jobs: "Jobs da fila",
  eval_runs: "Runs de suíte",
  learnings: "Aprendizados",
  metrics: "Métricas do Agno",
  agent_runs: "Runs registrados",
  run_feedback: "Avaliações de respostas",
  knowledge_gaps: "Perguntas sem resposta",
  usage_events: "Eventos de consumo",
  usage_periods: "Meses de consumo",
  eval_cases_unlinked: "Casos de teste desligados",
  caller_budget: "Orçamento por quem chama",
  user_sessions: "Sessões no painel",
  share_visitors: "Visitas a links de teste",
  widget_visitors: "Sessões do chat do site",
  goals: "Metas",
  aggregate_metrics: "Métricas diárias",
  component_metrics: "Métricas por componente",
  channel_messages: "Mensagens de canal",
  channel_conversations: "Conversas de canal",
  integration_deliveries: "Avisos a integrações",
  otlp_batches: "Traces na fila de envio",
  audit_events: "Linhas da trilha",
};

const STATUS_LABELS: Record<string, string> = {
  pending: "Na fila",
  running: "Rodando",
  done: "Pronto",
  failed: "Falhou",
  expired: "Arquivo vencido",
};

const ITEM_STATUS_LABELS: Record<string, string> = {
  pending: "na fila",
  running: "rodando",
  done: "pronto",
  failed: "falhou",
  expired: "vencido",
};

export const SOURCE_LABELS: Record<string, string> = {
  panel: "Owner",
  integration: "Integração",
  self: "O próprio usuário",
  // palavra de saída escrita pelo cliente no WhatsApp ou Slack (ADR-0045)
  channel: "Canal",
};

/** Pedido ainda sem resposta depois do prazo legal (ADR-0036). */
export function isOverdue(r: DataSubjectRequest, now: Date = new Date()): boolean {
  return (
    (r.status === "pending" || r.status === "running") && !!r.due_at && new Date(r.due_at) < now
  );
}

const REQUESTS = ["data-subject-requests"];
const inputCls =
  "w-full rounded border border-border bg-[var(--input)] px-3 py-1.5 text-[13px] text-foreground placeholder:text-muted-foreground focus:border-accent focus:outline-none";

function when(value: string | null): string {
  return value ? new Date(value).toLocaleString("pt-BR") : "—";
}

export function useDataSubjectRequests() {
  return useQuery({
    queryKey: REQUESTS,
    queryFn: async () => {
      const result = await client.GET("/api/v1/data-subject-requests");
      if (result.error) throw new Error("Falha ao carregar os pedidos. Apenas owners têm acesso.");
      return result.data;
    },
    // pedido em background: atualiza até terminar
    refetchInterval: (query) =>
      query.state.data?.some(
        (request) => request.status === "pending" || request.status === "running",
      )
        ? 2000
        : false,
  });
}

export function InventoryView({ inventory }: { inventory: SubjectInventory }) {
  if (inventory.total === 0)
    return (
      <p role="status" className="text-muted-foreground text-[13px]">
        Nada guardado para {inventory.user_id}.
      </p>
    );
  const rows = Object.entries(inventory.counts).filter(([, n]) => n > 0);
  return (
    <dl className="grid grid-cols-1 gap-x-6 sm:grid-cols-2">
      {rows.map(([key, n]) => (
        <div key={key} className="flex items-baseline justify-between gap-4 py-1 text-[13px]">
          <dt className="text-muted-foreground">{COUNT_LABELS[key] ?? key}</dt>
          <dd className="text-foreground tabular-nums">{n.toLocaleString("pt-BR")}</dd>
        </div>
      ))}
    </dl>
  );
}

export function SubjectActions({
  userIds,
  onErase,
}: {
  userIds: string[];
  onErase: (requestId: string) => void;
}) {
  const id = useId();
  const queryClient = useQueryClient();
  const [confirming, setConfirming] = useState(false);
  const [typed, setTyped] = useState("");
  const typedIds = splitIds(typed);
  const confirmed =
    userIds.every((userId) => typedIds.includes(userId)) &&
    typedIds.every((typedId) => userIds.includes(typedId));

  const exportData = useMutation({
    mutationFn: async () => {
      const result = await client.POST("/api/v1/data-subject-requests", {
        body: { kind: "export", user_ids: userIds },
      });
      if (result.error)
        throw new Error(apiErrorMessage(result.error, "Falha ao pedir a exportação"));
    },
    onSuccess: () => {
      toast.success("Exportação pedida. O arquivo aparece nos pedidos abaixo.");
      void queryClient.invalidateQueries({ queryKey: REQUESTS });
    },
    onError: (e) => toast.error(e.message),
  });

  const erase = useMutation({
    mutationFn: async () => {
      const result = await client.POST("/api/v1/data-subject-requests", {
        body: { kind: "erase", user_ids: userIds, confirm: typedIds },
      });
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao pedir a exclusão"));
      return result.data.id;
    },
    onSuccess: (requestId) => {
      toast.success("Exclusão pedida.");
      setConfirming(false);
      setTyped("");
      void queryClient.invalidateQueries({ queryKey: REQUESTS });
      onErase(requestId);
    },
    onError: (e) => toast.error(e.message),
  });

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap gap-2">
        <Button onClick={() => exportData.mutate()} disabled={exportData.isPending}>
          Exportar os dados
        </Button>
        {!confirming && (
          <Button variant="subtleDestructive" onClick={() => setConfirming(true)}>
            Apagar os dados
          </Button>
        )}
      </div>
      {confirming && (
        <div className="border-destructive/40 flex flex-col gap-2 rounded border px-4 py-3">
          <p className="text-foreground text-[13px]">
            Apaga as conversas, memórias, aprovações, traces e mensagens de canal desta pessoa. No
            consumo e nos runs registrados, o id vira um pseudônimo. Se for alguém com conta no
            painel, a trilha de auditoria mantém o autor até a conta ser removida. Não tem volta.
            Não alcança: documentos das bases de conhecimento, logs do servidor, backups (saem no
            prazo de retenção deles), e-mails e mensagens já entregues e o que os provedores de
            modelo guardam.
          </p>
          <label htmlFor={`${id}-confirm`} className="text-muted-foreground text-[12px]">
            {userIds.length === 1
              ? `Digite ${userIds[0]} para confirmar`
              : `Digite os ${userIds.length} ids, um por linha, para confirmar`}
          </label>
          <textarea
            id={`${id}-confirm`}
            className={inputCls}
            rows={userIds.length}
            value={typed}
            autoComplete="off"
            onChange={(e) => setTyped(e.target.value)}
          />
          <div className="flex gap-2">
            <Button
              variant="destructive"
              disabled={!confirmed || erase.isPending}
              onClick={() => erase.mutate()}
            >
              Apagar definitivamente
            </Button>
            <Button
              variant="muted"
              onClick={() => {
                setConfirming(false);
                setTyped("");
              }}
            >
              Cancelar
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}

// teto da API para a lista de pedidos
const MAX_REQUESTS = 100;

function requestTotal(r: DataSubjectRequest): number {
  return Object.values(r.counts ?? {}).reduce<number>(
    (sum, n) => sum + (typeof n === "number" ? n : 0),
    0,
  );
}

/** Os ids do pedido; com mais de um, cada um traz a própria situação. */
function RequestSubjects({ request }: { request: DataSubjectRequest }) {
  const subjects = request.subjects;
  return (
    <ul className="flex flex-col gap-0.5">
      {subjects.map((subject) => (
        <li key={subject.subject_hash} className="break-all">
          {subject.subject ?? (
            <span
              className="text-muted-foreground font-mono text-[12px]"
              title={subject.subject_hash}
            >
              hash {subject.subject_hash.slice(0, 12)}
            </span>
          )}
          {subjects.length > 1 && (
            <span
              className={`text-[11px] ${subject.status === "failed" ? "text-destructive" : "text-muted-foreground"}`}
            >
              {" "}
              · {ITEM_STATUS_LABELS[subject.status] ?? subject.status}
            </span>
          )}
        </li>
      ))}
    </ul>
  );
}

export function RequestsTable({
  requests,
  fileBase = "/api/api/v1/data-subject-requests",
  retry,
  showRequester = true,
}: {
  requests: DataSubjectRequest[];
  /** Rota dos arquivos do pedido: a do owner ou a do próprio usuário. */
  fileBase?: string;
  retry?: RetryRequest;
  showRequester?: boolean;
}) {
  if (requests.length === 0)
    return <p className="text-muted-foreground text-[13px]">Nenhum pedido ainda.</p>;
  return (
    <div className="max-w-full min-w-0 overflow-x-auto">
      <table className="w-full text-left text-[13px]">
        <thead className="text-muted-foreground text-[12px]">
          <tr>
            <th className="py-1.5 pr-3 font-normal">Pedido</th>
            <th className="py-1.5 pr-3 font-normal">Titular</th>
            <th className="py-1.5 pr-3 font-normal">Situação</th>
            {showRequester && (
              <th className="hidden py-1.5 pr-3 font-normal sm:table-cell">Quem pediu</th>
            )}
            <th className="py-1.5 pr-3 font-normal">Quando</th>
            <th className="hidden py-1.5 pr-3 font-normal md:table-cell">Prazo</th>
            <th className="py-1.5 font-normal">
              <span className="sr-only">Arquivo</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {requests.map((request) => (
            <tr key={request.id} className="border-border border-t align-top">
              <td className="py-1.5 pr-3">
                {request.kind === "erase" ? "Exclusão" : "Exportação"}
                <span
                  className="text-muted-foreground block font-mono text-[11px]"
                  title={request.id}
                >
                  {request.id.slice(0, 8)}
                </span>
                {request.retry_of_id && (
                  <span className="text-muted-foreground block text-[11px]">
                    refaz {request.retry_of_id.slice(0, 8)}
                  </span>
                )}
              </td>
              <td className="py-1.5 pr-3">
                <RequestSubjects request={request} />
              </td>
              <td className="py-1.5 pr-3">
                {STATUS_LABELS[request.status] ?? request.status}
                {request.retried_by_id && (
                  <span className="text-muted-foreground">
                    {" "}
                    · refeito em {request.retried_by_id.slice(0, 8)}
                  </span>
                )}
                {request.status === "done" && request.counts && (
                  <span className="text-muted-foreground">
                    {" "}
                    · {requestTotal(request).toLocaleString("pt-BR")}{" "}
                    {requestTotal(request) === 1 ? "linha" : "linhas"}
                  </span>
                )}
                {request.error && (
                  <span className="text-destructive block text-[12px]">{request.error}</span>
                )}
              </td>
              {showRequester && (
                <td className="hidden py-1.5 pr-3 break-all sm:table-cell">
                  {request.requested_by}
                  <span className="text-muted-foreground block text-[11px]">
                    {SOURCE_LABELS[request.source] ?? request.source}
                  </span>
                </td>
              )}
              <td className="py-1.5 pr-3">{when(request.created_at)}</td>
              <td
                className={`hidden py-1.5 pr-3 md:table-cell ${isOverdue(request) ? "text-destructive font-medium" : ""}`}
              >
                {request.due_at ? new Date(request.due_at).toLocaleDateString("pt-BR") : "—"}
                {isOverdue(request) && <span className="block text-[11px]">vencido</span>}
              </td>
              <td className="py-1.5">
                {request.kind === "export" && request.status === "done" && (
                  <a
                    className="text-accent underline"
                    href={`${fileBase}/${request.id}/download`}
                    title={`Vale até ${when(request.expires_at)}`}
                  >
                    Baixar
                  </a>
                )}
                {request.kind === "erase" && request.status === "done" && (
                  <ReceiptActions request={request} href={`${fileBase}/${request.id}/receipt`} />
                )}
                {retry && request.can_retry && <RetryButton request={request} retry={retry} />}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <LimitNotice count={requests.length} limit={MAX_REQUESTS}>
        Só os {MAX_REQUESTS} pedidos mais recentes aparecem aqui.
      </LimitNotice>
    </div>
  );
}

// teto da API para os ids de um pedido
const MAX_SUBJECT_IDS = 10;

export function DataSubjectsPanel() {
  const id = useId();
  const queryClient = useQueryClient();
  const [typedIds, setTypedIds] = useState([""]);
  const [userIds, setUserIds] = useState<string[]>([]);
  const inventory = useQuery({
    queryKey: ["data-subject", userIds],
    enabled: userIds.length > 0,
    queryFn: async () => {
      const result = await client.POST("/api/v1/data-subjects/inventory", {
        body: { user_ids: userIds },
      });
      if (result.error)
        throw new Error(
          apiErrorMessage(result.error, "Falha ao consultar o titular. Apenas owners têm acesso."),
        );
      return result.data;
    },
  });
  const requests = useDataSubjectRequests();
  // a exclusão roda em background: a contagem só muda quando o pedido termina
  const [erasing, setErasing] = useState<string | null>(null);
  const finished = requests.data?.find(
    (request) =>
      request.id === erasing && (request.status === "done" || request.status === "failed"),
  );
  const { refetch } = inventory;
  useEffect(() => {
    if (finished) void refetch();
  }, [finished, refetch]);

  const retry: RetryRequest = async (requestId, retryIds) => {
    const result = await client.POST("/api/v1/data-subject-requests/{request_id}/retry", {
      params: { path: { request_id: requestId } },
      body: { user_ids: retryIds },
    });
    if (result.error) {
      const message = apiErrorMessage(result.error, "Falha ao refazer o pedido");
      throw result.response.status === 422 ? new SubjectIdNeededError(message) : new Error(message);
    }
    await queryClient.invalidateQueries({ queryKey: REQUESTS });
  };

  return (
    <div className="flex flex-col gap-4">
      <form
        className="flex flex-col gap-1.5"
        onSubmit={(e) => {
          e.preventDefault();
          const filled = typedIds.map((value) => value.trim()).filter(Boolean);
          if (filled.length > 0) setUserIds([...new Set(filled)]);
        }}
      >
        {typedIds.map((typedId, index) => (
          <div key={index} className="flex flex-col gap-1.5">
            <label htmlFor={`${id}-user-${index}`} className="text-foreground text-[13px]">
              {index === 0 ? "Id do titular" : `Outro id da mesma pessoa (${index + 1})`}
            </label>
            <div className="flex gap-2">
              <input
                id={`${id}-user-${index}`}
                className={inputCls}
                value={typedId}
                placeholder={index === 0 ? "ana@cliente.com" : "whatsapp:5511999990000"}
                autoComplete="off"
                onChange={(e) =>
                  setTypedIds(
                    typedIds.map((value, position) =>
                      position === index ? e.target.value : value,
                    ),
                  )
                }
              />
              {index > 0 && (
                <Button
                  type="button"
                  aria-label={`Remover o id ${index + 1}`}
                  onClick={() => setTypedIds(typedIds.filter((_, position) => position !== index))}
                >
                  Remover
                </Button>
              )}
            </div>
          </div>
        ))}
        <div className="flex flex-wrap gap-2">
          <Button
            type="submit"
            variant="strong"
            disabled={typedIds.every((value) => !value.trim())}
          >
            Consultar
          </Button>
          <Button
            type="button"
            disabled={typedIds.length >= MAX_SUBJECT_IDS}
            onClick={() => setTypedIds([...typedIds, ""])}
          >
            Adicionar outro id
          </Button>
        </div>
      </form>

      {userIds.length > 0 && (
        <section
          aria-labelledby={`${id}-found`}
          className="border-border flex flex-col gap-3 rounded border px-4 py-3"
        >
          <h2 id={`${id}-found`} className="text-foreground text-sm font-medium break-all">
            {userIds.length === 1 ? userIds[0] : `${userIds.length} ids da mesma pessoa`}
          </h2>
          {inventory.isLoading && <p className="text-muted-foreground text-[13px]">Consultando…</p>}
          {inventory.error && (
            <p role="alert" className="text-destructive text-[13px]">
              {inventory.error.message}
            </p>
          )}
          {inventory.data?.subjects.map((subject) => (
            <div key={subject.user_id} className="flex flex-col gap-1">
              {userIds.length > 1 && subject.total > 0 && (
                <h3 className="text-foreground text-[13px] font-medium break-all">
                  {subject.user_id}
                </h3>
              )}
              <InventoryView inventory={subject} />
            </div>
          ))}
          {inventory.data && inventory.data.total > 0 && (
            <SubjectActions
              // outra pessoa consultada não herda a confirmação digitada
              key={userIds.join("\n")}
              userIds={userIds}
              onErase={setErasing}
            />
          )}
        </section>
      )}

      <section aria-labelledby={`${id}-requests`} className="flex min-w-0 flex-col gap-2">
        <h2 id={`${id}-requests`} className="text-foreground text-sm font-medium">
          Pedidos
        </h2>
        <p className="text-muted-foreground text-[12px]">
          O arquivo exportado fica 7 dias e depois sai do banco junto com o id em claro. A exclusão
          nunca guarda o id, só o hash. Pedido que falhou e arquivo vencido podem ser refeitos.
        </p>
        {requests.error && <p className="text-destructive text-[13px]">{requests.error.message}</p>}
        {requests.data && <RequestsTable requests={requests.data} retry={retry} />}
      </section>
    </div>
  );
}
