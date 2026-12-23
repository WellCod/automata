"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState, useSyncExternalStore } from "react";
import { REASON_LABEL } from "@/components/run-feedback";
import { Button } from "@/components/ui/button";
import { PasswordInput } from "@/components/ui/password-input";
import type { components } from "@/lib/api/schema.d.ts";
import { formatDateTime } from "@/lib/format";

type Conversation = components["schemas"]["VisitorConversation"];
type Turn = components["schemas"]["VisitorTurn"];
type Reply = components["schemas"]["VisitorReply"];
type Feedback = components["schemas"]["VisitorFeedbackInput"];

const MAX_MESSAGE = 8000;
const MAX_COMMENT = 500;
const inputCls =
  "w-full rounded border border-border bg-[var(--input)] px-3 py-1.5 text-[13px] text-foreground placeholder:text-muted-foreground transition-colors focus:border-accent focus:outline-none";

/** Recusa da API, com o código que decide o que a tela mostra. */
class ShareError extends Error {
  constructor(
    readonly code: string,
    message: string,
  ) {
    super(message);
  }
}

// fora do cliente tipado de propósito: ele aponta para o proxy do painel, que exige sessão
async function call<T>(linkId: string, path: string, method: string, body?: unknown): Promise<T> {
  const response = await fetch(`/api/share/${encodeURIComponent(linkId)}/${path}`, {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  }).catch(() => null);
  if (response?.status === 204) return undefined as T;
  const answer: unknown = await response?.json().catch(() => null);
  if (response?.ok && answer) return answer as T;
  const detail = (answer as { detail?: { code?: string; message?: string } } | null)?.detail;
  throw new ShareError(
    detail?.code ?? "offline",
    detail?.message ?? "Sem resposta. Confira a conexão e tente de novo.",
  );
}

function subscribeToHash(listener: () => void) {
  window.addEventListener("hashchange", listener);
  return () => window.removeEventListener("hashchange", listener);
}

/** Segredo do link: a parte depois do #, que o navegador não manda ao servidor. */
function useSecret(): string {
  return useSyncExternalStore(
    subscribeToHash,
    () => window.location.hash.slice(1),
    () => "",
  );
}

const isShareError = (error: Error | null, ...codes: string[]) =>
  error instanceof ShareError && codes.includes(error.code);

/** Página do visitante do link de teste (ADR-0059). */
export function ShareChat({ linkId }: { linkId: string }) {
  const conversationKey = ["share", linkId];
  const conversation = useQuery({
    queryKey: conversationKey,
    queryFn: () => call<Conversation>(linkId, "conversation", "GET"),
    retry: false,
    refetchOnWindowFocus: false,
    staleTime: Infinity,
  });
  const { data, error, isPending } = conversation;

  return (
    <main className="mx-auto flex min-h-screen w-full max-w-2xl flex-col gap-4 px-4 py-6">
      <h1 className="text-foreground text-lg font-medium break-words">
        {data?.title ?? "Conversa de teste"}
      </h1>
      <TestNotice />
      {isPending && (
        <p role="status" className="text-muted-foreground text-[13px]">
          Carregando…
        </p>
      )}
      {data ? (
        <Conversation linkId={linkId} conversation={data} queryKey={conversationKey} />
      ) : isShareError(error, "open_again") ? (
        <Entrance linkId={linkId} queryKey={conversationKey} />
      ) : (
        error && (
          <div className="flex flex-col items-start gap-2">
            <p role="alert" className="text-foreground text-[13px]">
              {error.message}
            </p>
            {!isShareError(error, "unavailable") && (
              <Button size="sm" variant="muted" onClick={() => void conversation.refetch()}>
                Tentar de novo
              </Button>
            )}
          </div>
        )
      )}
    </main>
  );
}

function TestNotice() {
  return (
    <aside
      aria-label="Aviso de teste"
      className="border-border bg-card text-foreground flex flex-col gap-1 rounded border px-4 py-3 text-[13px]"
    >
      <p className="font-medium">Isto é um teste de um assistente de inteligência artificial.</p>
      <p className="text-muted-foreground">
        As mensagens e os comentários são guardados e serão lidos por quem enviou o link. As
        respostas podem estar erradas. Não escreva senha, documento, dado de saúde nem informação de
        outras pessoas.
      </p>
    </aside>
  );
}

function Entrance({ linkId, queryKey }: { linkId: string; queryKey: string[] }) {
  const queryClient = useQueryClient();
  const secret = useSecret();
  const [password, setPassword] = useState("");
  const enter = useMutation({
    mutationFn: () =>
      call<Conversation>(linkId, "open", "POST", { secret, password: password || null }),
    onSuccess: (opened) => queryClient.setQueryData(queryKey, opened),
  });
  // depois de pedida, a senha continua na tela enquanto a pessoa tenta de novo
  const [askPassword, setAskPassword] = useState(false);
  if (!askPassword && isShareError(enter.error, "password_required")) setAskPassword(true);

  if (!secret) {
    return (
      <p className="text-muted-foreground text-[13px]">
        Link incompleto. Abra de novo o endereço inteiro que você recebeu.
      </p>
    );
  }
  if (isShareError(enter.error, "unavailable")) {
    return (
      <p role="alert" className="text-foreground text-[13px]">
        {enter.error?.message}
      </p>
    );
  }
  return (
    <form
      className="flex max-w-sm flex-col gap-3"
      onSubmit={(event) => {
        event.preventDefault();
        enter.mutate();
      }}
    >
      {askPassword && (
        <>
          <label htmlFor="share-password" className="text-foreground text-[13px]">
            Senha do link
          </label>
          <PasswordInput
            id="share-password"
            required
            autoFocus
            autoComplete="off"
            maxLength={128}
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            className={inputCls}
          />
        </>
      )}
      {enter.error && (!askPassword || password) && (
        <p role="alert" className="text-destructive text-[13px]">
          {enter.error.message}
        </p>
      )}
      <Button type="submit" variant="strong" className="self-start" disabled={enter.isPending}>
        {enter.isPending ? "Abrindo…" : "Começar a conversa"}
      </Button>
    </form>
  );
}

function Conversation({
  linkId,
  conversation,
  queryKey,
}: {
  linkId: string;
  conversation: Conversation;
  queryKey: string[];
}) {
  const queryClient = useQueryClient();
  const [text, setText] = useState("");
  const send = useMutation({
    mutationFn: (message: string) =>
      call<Reply>(linkId, "messages", "POST", { text: message }).then((reply) => ({
        ...reply,
        message,
        feedback: null,
      })),
    onSuccess: (turn: Turn) => {
      queryClient.setQueryData<Conversation>(
        queryKey,
        (before) =>
          before && {
            ...before,
            messages_left: Math.max(before.messages_left - 1, 0),
            turns: [...before.turns, turn],
          },
      );
      setText("");
    },
    onError: (error) => {
      // link cortado ou credencial apagada: recarregar leva à tela certa
      if (isShareError(error, "open_again", "unavailable"))
        void queryClient.resetQueries({ queryKey });
    },
  });
  const message = text.trim();
  const finished = conversation.messages_left === 0 || isShareError(send.error, "limit_reached");

  function submit() {
    if (message && !send.isPending && !finished) send.mutate(message);
  }

  return (
    <>
      <ol aria-label="Conversa" aria-live="polite" className="flex flex-1 flex-col gap-5">
        {conversation.turns.map((turn) => (
          <li key={turn.run_id} className="flex flex-col gap-2">
            <Bubble own text={turn.message} />
            <Bubble text={turn.text} />
            {turn.status === "answered" && <AnswerComment linkId={linkId} turn={turn} />}
          </li>
        ))}
        {send.isPending && (
          <li className="flex flex-col gap-2">
            <Bubble own text={send.variables} />
            <p role="status" className="text-muted-foreground text-[13px]">
              Respondendo…
            </p>
          </li>
        )}
      </ol>
      {send.error && !finished && (
        <p role="alert" className="text-destructive text-[13px]">
          {send.error.message}
        </p>
      )}
      {finished ? (
        <p role="status" className="text-foreground text-[13px]">
          O limite deste teste acabou. Você ainda pode comentar as respostas.
        </p>
      ) : (
        <form
          className="flex flex-col gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            submit();
          }}
        >
          <label htmlFor="share-message" className="text-foreground text-[13px]">
            Mensagem
          </label>
          <textarea
            id="share-message"
            rows={3}
            maxLength={MAX_MESSAGE}
            value={text}
            onChange={(event) => setText(event.target.value)}
            onKeyDown={(event) => {
              // isComposing: Enter que confirma o acento ou a sugestão do teclado não envia
              if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
                event.preventDefault();
                submit();
              }
            }}
            className={inputCls}
          />
          <Button
            type="submit"
            variant="strong"
            className="self-end"
            disabled={!message || send.isPending}
          >
            Enviar
          </Button>
        </form>
      )}
      <footer className="text-muted-foreground flex flex-col gap-1 text-xs">
        <p>
          {conversation.messages_left === 1
            ? "Resta 1 mensagem"
            : `Restam ${conversation.messages_left} mensagens`}{" "}
          neste link, que vale até {formatDateTime(conversation.expires_at)}.
        </p>
        <p>
          Para pedir a cópia ou a exclusão desta conversa, informe a quem enviou o link o código{" "}
          <code className="break-all">{conversation.code}</code>
        </p>
      </footer>
    </>
  );
}

/** Aplica o **negrito** da resposta do modelo; o resto da marcação fica como texto. */
function withBold(text: string) {
  // o grupo capturado cai nas posições ímpares do split
  return text
    .split(/\*\*([^*\n]+)\*\*/)
    .map((part, index) => (index % 2 ? <strong key={index}>{part}</strong> : part));
}

function Bubble({ text, own = false }: { text: string; own?: boolean }) {
  return (
    <div
      className={`max-w-[85%] rounded border px-3 py-2 text-[13px] break-words whitespace-pre-wrap ${
        own ? "border-accent self-end" : "border-border bg-card self-start"
      }`}
    >
      <span className="sr-only">{own ? "Você: " : "Resposta: "}</span>
      {own ? text : withBold(text)}
    </div>
  );
}

/** Nota e comentário da resposta; o novo troca o anterior. */
function AnswerComment({ linkId, turn }: { linkId: string; turn: Turn }) {
  const fieldId = useId();
  const [rating, setRating] = useState<Feedback["rating"] | null>(turn.feedback?.rating ?? null);
  const [reason, setReason] = useState<NonNullable<Feedback["reason"]> | "">(
    turn.feedback?.reason ?? "",
  );
  const [comment, setComment] = useState(turn.feedback?.comment ?? "");
  const [open, setOpen] = useState(false);
  const save = useMutation({
    mutationFn: (body: Feedback) =>
      call<void>(linkId, `messages/${turn.run_id}/feedback`, "PUT", body),
    onSuccess: () => setOpen(false),
  });

  return (
    <div className="flex flex-col gap-2">
      <div role="group" aria-label="Avaliar esta resposta" className="flex items-center gap-2">
        {(["good", "bad"] as const).map((value) => (
          <Button
            key={value}
            size="xs"
            variant={rating === value ? "accent" : "muted"}
            aria-pressed={rating === value}
            onClick={() => {
              setRating(value);
              setOpen(true);
              save.reset();
            }}
          >
            {value === "good" ? "Boa resposta" : "Resposta ruim"}
          </Button>
        ))}
        {save.isSuccess && (
          <span role="status" className="text-muted-foreground text-xs">
            Comentário enviado
          </span>
        )}
      </div>
      {open && rating && (
        <form
          className="flex max-w-md flex-col gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            save.mutate({
              rating,
              reason: rating === "bad" ? reason || null : null,
              comment: comment.trim() || null,
            });
          }}
        >
          {rating === "bad" && (
            <>
              <label htmlFor={`${fieldId}-reason`} className="text-[13px]">
                O que faltou? (opcional)
              </label>
              <select
                id={`${fieldId}-reason`}
                value={reason}
                onChange={(event) => setReason(event.target.value as typeof reason)}
                className={inputCls}
              >
                <option value="">Sem motivo</option>
                {Object.entries(REASON_LABEL).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </>
          )}
          <label htmlFor={`${fieldId}-comment`} className="text-[13px]">
            Comentário (opcional)
          </label>
          <textarea
            id={`${fieldId}-comment`}
            rows={2}
            maxLength={MAX_COMMENT}
            value={comment}
            onChange={(event) => setComment(event.target.value)}
            className={inputCls}
          />
          {save.error && (
            <p role="alert" className="text-destructive text-[13px]">
              {save.error.message}
            </p>
          )}
          <Button type="submit" size="xs" className="self-start" disabled={save.isPending}>
            {save.isPending ? "Enviando…" : "Enviar comentário"}
          </Button>
        </form>
      )}
    </div>
  );
}
