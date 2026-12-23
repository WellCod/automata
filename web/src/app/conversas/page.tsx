"use client";

import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";
import { TemplateSender } from "@/components/template-sender";
import { Button } from "@/components/ui/button";
import { LimitNotice } from "@/components/ui/limit-notice";
import { Badge } from "@/components/ui/status-badge";
import {
  type ConversationDetail,
  type ConversationStatus,
  KIND_LABEL,
  MAX_CONVERSATIONS,
  MAX_MESSAGES,
  personLabel,
  useConversation,
  useConversationAction,
  useConversationActionPending,
  useConversations,
} from "@/lib/api/channels";
import { useMe } from "@/lib/api/users";
import { cn } from "@/lib/utils";

const TABS: { value: ConversationStatus; label: string }[] = [
  { value: "human", label: "Com atendente" },
  { value: "bot", label: "Com o agente" },
  { value: "closed", label: "Encerradas" },
];

const STATUS_LABEL: Record<string, string> = {
  human: "Com atendente",
  bot: "Com o agente",
  closed: "Encerrada",
};

function when(iso: string): string {
  return new Date(iso).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" });
}

// autor da mensagem na conversa; o atendente aparece pelo nome gravado, quando há
function who(author: string, label: string | null | undefined): string {
  if (author === "customer") return "Cliente";
  if (author === "agent") return "Agente";
  if (author === "system") return "Aviso automático";
  return label ?? "Atendente";
}

function Conversation({
  conversation,
  draft,
  onDraftChange,
  onReplySent,
}: {
  conversation: ConversationDetail;
  draft: string;
  onDraftChange: (text: string) => void;
  onReplySent: (sentText: string) => void;
}) {
  const conversationAction = useConversationAction(conversation.id);
  const actionPending = useConversationActionPending(conversation.id);
  const { data: me } = useMe();
  const human = conversation.status === "human";
  // a API recusa a resposta de quem não está com a conversa: dois não atendem o mesmo cliente
  const withSomeoneElse =
    human && !!me && !!conversation.assigned_to && conversation.assigned_to !== me.id;

  // mutateAsync em vez dos callbacks do mutate: eles não rodam se o atendente trocar de
  // conversa antes da resposta, e o texto já enviado continuaria na caixa
  async function run(args: Parameters<typeof conversationAction.mutate>[0], done?: string) {
    try {
      await conversationAction.mutateAsync(args);
      if (done) toast.success(done);
      if (args.action === "reply") onReplySent(args.text);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Falha na conversa");
    }
  }

  return (
    <section aria-label="Conversa" className="flex min-w-0 flex-1 flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-foreground text-[14px] font-medium">
          {personLabel(conversation.user_id)}
        </span>
        <Badge tone="neutral">
          {KIND_LABEL[conversation.channel_kind] ?? conversation.channel_kind} ·{" "}
          {conversation.channel_name}
        </Badge>
        <Badge tone={human ? "pending" : "neutral"}>{STATUS_LABEL[conversation.status]}</Badge>
        {/* fora do owner, a visão por sessão só mostra as próprias conversas */}
        {me?.role === "owner" && (
          <Link
            href={`/sessoes/${conversation.id}`}
            className="text-accent text-[12px] hover:underline"
          >
            Versão, custo e avaliação
          </Link>
        )}
      </div>
      {/* o id inteiro é o que a página Titulares pede */}
      {personLabel(conversation.user_id) !== conversation.user_id && (
        <p className="text-muted-foreground text-[11px] break-all">Id: {conversation.user_id}</p>
      )}
      {conversation.handoff_reason && (
        <p className="text-muted-foreground text-[12px]">
          Motivo da passagem: {conversation.handoff_reason}
          {conversation.assigned_label ? ` · com ${conversation.assigned_label}` : ""}
        </p>
      )}
      <LimitNotice count={conversation.messages.length} limit={MAX_MESSAGES}>
        Só as {MAX_MESSAGES} mensagens mais recentes aparecem aqui.
      </LimitNotice>
      <ol className="border-border flex max-h-[60vh] flex-col gap-2 overflow-y-auto rounded border p-3">
        {conversation.messages.map((message) => (
          <li
            key={message.id}
            className={cn(
              "flex max-w-[85%] flex-col gap-0.5 rounded px-3 py-2 text-[13px]",
              message.direction === "in" ? "bg-muted self-start" : "bg-accent/10 self-end",
            )}
          >
            <span className="text-muted-foreground text-[11px]">
              {who(message.author, message.author_label)} · {when(message.created_at)}
              {message.from_audio && " · Áudio transcrito"}
              {message.template && ` · Modelo ${message.template}`}
            </span>
            <span className="text-foreground whitespace-pre-wrap">
              {message.text || (message.from_audio ? "(áudio sem texto)" : "(sem texto)")}
            </span>
            {message.status === "review" && (
              <span className="text-[11px] text-amber-600 dark:text-amber-400">
                Resposta à espera de revisão em Aprovações
              </span>
            )}
            {message.status === "sending" && (
              <span className="text-muted-foreground text-[11px]">Envio sem confirmação</span>
            )}
            {message.status === "transcribing" && (
              <span className="text-muted-foreground text-[11px]">Transcrevendo…</span>
            )}
            {(message.status === "failed" || message.status === "ignored") && message.error && (
              <span className="text-destructive text-[11px]">
                {message.direction === "in" ? "Não respondida" : "Não enviada"}: {message.error}
              </span>
            )}
          </li>
        ))}
      </ol>
      <div className="flex flex-wrap gap-2">
        {(!human || withSomeoneElse) && (
          <Button
            size="sm"
            variant="accent"
            onClick={() => void run({ action: "take" }, "Conversa assumida")}
          >
            {withSomeoneElse ? "Assumir no lugar" : "Assumir"}
          </Button>
        )}
        {human && (
          <Button size="sm" onClick={() => void run({ action: "release" }, "Devolvida ao agente")}>
            Devolver ao agente
          </Button>
        )}
        {conversation.status !== "closed" && (
          <Button
            size="sm"
            variant="muted"
            onClick={() => void run({ action: "close" }, "Encerrada")}
          >
            Encerrar
          </Button>
        )}
      </div>
      {withSomeoneElse && (
        <p className="text-muted-foreground text-[12px]">
          {conversation.assigned_label ?? "Outra pessoa"} está atendendo. Para responder, assuma a
          conversa.
        </p>
      )}
      {human && !withSomeoneElse && !conversation.free_text_allowed && (
        <div className="flex flex-col gap-2">
          <p className="text-muted-foreground text-[12px]">
            A janela de 24 horas do WhatsApp fechou. Até a pessoa escrever de novo, a Meta só aceita
            um modelo de mensagem aprovado.
          </p>
          {conversation.templates_available ? (
            <TemplateSender conversationId={conversation.id} />
          ) : (
            <p className="text-muted-foreground text-[12px]">
              Este canal não tem o ID da conta do WhatsApp Business. O owner preenche em Canais.
            </p>
          )}
        </div>
      )}
      {human && !withSomeoneElse && conversation.free_text_allowed && (
        <form
          className="flex flex-col gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            if (draft.trim() && !actionPending) void run({ action: "reply", text: draft });
          }}
        >
          <label className="text-foreground text-[12px] font-medium" htmlFor="resposta">
            Responder pelo canal
          </label>
          {conversation.visitor_reachable === false && (
            <span className="text-[11px] text-amber-600 dark:text-amber-400">
              A sessão do visitante no site terminou. A resposta fica gravada, mas só aparece para
              ele se o site o identificar de novo.
            </span>
          )}
          {conversation.window_closes_at && (
            <span className="text-muted-foreground text-[11px]">
              Texto livre até {when(conversation.window_closes_at)}, pela janela de 24 horas do
              WhatsApp.
            </span>
          )}
          <textarea
            id="resposta"
            rows={3}
            maxLength={4000}
            value={draft}
            onChange={(e) => onDraftChange(e.target.value)}
            className="border-border text-foreground focus:border-accent w-full rounded border bg-[var(--input)] px-3 py-2 text-[13px] focus:outline-none"
          />
          <Button
            size="sm"
            variant="accent"
            type="submit"
            className="self-end"
            disabled={actionPending || !draft.trim()}
          >
            {actionPending ? "Enviando…" : "Enviar"}
          </Button>
        </form>
      )}
    </section>
  );
}

export default function ConversationsPage() {
  const [tab, setTab] = useState<ConversationStatus>("human");
  const [selected, setSelected] = useState<string | null>(null);
  // um rascunho por conversa: numa caixa só, o texto escrito para um cliente ia para outro
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const { data: list = [], isLoading, error } = useConversations(tab);
  const { data: detail } = useConversation(selected);

  return (
    <div className="flex min-h-screen flex-col">
      <header className="border-border bg-background sticky top-0 z-10 flex h-11 flex-none items-center border-b px-6">
        <h1 className="text-foreground text-sm font-medium">Conversas</h1>
      </header>
      <main className="mx-auto flex w-full max-w-6xl flex-col gap-4 px-6 py-6">
        <p className="text-muted-foreground text-[13px]">
          Conversas do WhatsApp, do Slack e do chat do site. As que passaram para uma pessoa esperam
          em &quot;Com atendente&quot;: o agente não responde até alguém devolver a conversa.
        </p>
        <div role="tablist" aria-label="Situação" className="flex flex-wrap gap-2">
          {TABS.map((tabOption) => (
            <Button
              key={tabOption.value}
              role="tab"
              aria-selected={tab === tabOption.value}
              size="sm"
              variant={tab === tabOption.value ? "accent" : "muted"}
              onClick={() => {
                setTab(tabOption.value);
                setSelected(null);
              }}
            >
              {tabOption.label}
            </Button>
          ))}
        </div>
        <div className="flex flex-col gap-4 md:flex-row">
          <div className="w-full md:w-80 md:flex-none">
            <ul aria-label="Fila" className="flex flex-col">
              {isLoading && <li className="text-muted-foreground text-[13px]">Carregando…</li>}
              {error && <li className="text-destructive text-[13px]">{error.message}</li>}
              {!isLoading && !error && list.length === 0 && (
                <li className="text-muted-foreground text-[13px]">Nenhuma conversa aqui.</li>
              )}
              {list.map((conversation) => (
                <li key={conversation.id}>
                  <button
                    type="button"
                    onClick={() => setSelected(conversation.id)}
                    className={cn(
                      "border-border flex w-full flex-col gap-0.5 border-t px-2 py-2 text-left text-[13px]",
                      selected === conversation.id ? "bg-muted" : "hover:bg-muted/50",
                    )}
                  >
                    <span className="text-foreground font-medium">
                      {personLabel(conversation.user_id)}
                      {drafts[conversation.id]?.trim() && (
                        <span className="text-accent ml-2 text-[11px]">Rascunho</span>
                      )}
                    </span>
                    <span className="text-muted-foreground truncate text-[12px]">
                      {conversation.last_message ?? "—"}
                    </span>
                    <span className="text-muted-foreground text-[11px]">
                      {conversation.channel_name} · {when(conversation.last_message_at)}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
            <LimitNotice count={list.length} limit={MAX_CONVERSATIONS}>
              {tab === "human"
                ? `Só as ${MAX_CONVERSATIONS} que esperam há mais tempo aparecem aqui. Encerre as resolvidas para ver as mais novas.`
                : `Só as ${MAX_CONVERSATIONS} conversas mais recentes aparecem aqui.`}
            </LimitNotice>
          </div>
          {detail && selected ? (
            <Conversation
              key={detail.id}
              conversation={detail}
              draft={drafts[detail.id] ?? ""}
              onDraftChange={(text) => setDrafts((current) => ({ ...current, [detail.id]: text }))}
              // o que foi escrito durante o envio fica: só sai o texto que foi enviado
              onReplySent={(sentText) =>
                setDrafts((current) =>
                  current[detail.id] === sentText ? { ...current, [detail.id]: "" } : current,
                )
              }
            />
          ) : (
            <p className="text-muted-foreground text-[13px]">Escolha uma conversa na fila.</p>
          )}
        </div>
      </main>
    </div>
  );
}
