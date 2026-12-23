"use client";

import { useInfiniteQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";
import { FeedbackList, RateRun } from "@/components/run-feedback";
import { RunSources } from "@/components/run-sources";
import { Button } from "@/components/ui/button";
import client from "@/lib/api/client";
import type { components } from "@/lib/api/schema.d.ts";
import { formatDuration, formatTotalUsd } from "@/lib/format";
import { resourceLink } from "@/lib/workspace-url";

type SessionTurn = components["schemas"]["SessionTurn"];

const STATUS_LABEL: Record<string, string> = {
  error: "Erro",
  paused: "Aguardando confirmação",
  cancelled: "Cancelada",
  blocked: "Bloqueada",
};
const CHANNEL_LABEL: Record<string, string> = { whatsapp: "WhatsApp", slack: "Slack", web: "site" };

const when = (iso: string) =>
  new Date(iso).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" });

function cost(value: number | null, partial: boolean): string {
  if (value === null) return partial ? "custo desconhecido" : "sem custo";
  return formatTotalUsd(value) + (partial ? " (parcial)" : "");
}

const tokens = (count: number) => `${count.toLocaleString("pt-BR")} tokens`;

function Bubble({ author, text }: { author: string; text: string | null }) {
  return (
    <div className="min-w-0">
      <p className="text-muted-foreground text-xs font-medium">{author}</p>
      <p className="text-foreground mt-0.5 text-sm wrap-break-word whitespace-pre-wrap">
        {text ?? <span className="text-muted-foreground">Conteúdo não guardado</span>}
      </p>
    </div>
  );
}

function Turn({ turn }: { turn: SessionTurn }) {
  const details = [
    when(turn.created_at),
    turn.version_number !== null && `versão ${turn.version_number}`,
    formatDuration(turn.duration_ms),
    turn.total_tokens > 0 && tokens(turn.total_tokens),
    cost(turn.cost, turn.cost_partial),
  ].filter(Boolean);
  return (
    <li className="border-border bg-card flex flex-col gap-3 rounded-lg border p-3 sm:p-4">
      <Bubble author="Pergunta" text={turn.message} />
      <Bubble author={turn.config_name} text={turn.answer} />
      {turn.truncated && (
        <p className="text-muted-foreground text-xs">Texto longo: só o começo aparece aqui.</p>
      )}
      <div className="border-border flex flex-col gap-2 border-t pt-2">
        <p className="text-muted-foreground text-xs">
          {STATUS_LABEL[turn.status] && (
            <span className="text-foreground font-medium">{STATUS_LABEL[turn.status]} · </span>
          )}
          {details.join(" · ")} ·{" "}
          <Link
            href={`${resourceLink(turn.kind, turn.agent_config_id)}?aba=runs&execucao=${turn.id}`}
            className="text-accent hover:underline"
          >
            Ver execução
          </Link>
        </p>
        {turn.can_rate && turn.run_id && (
          <RateRun runId={turn.run_id} current={turn.feedback.find((entry) => entry.mine)} />
        )}
        <FeedbackList entries={turn.feedback} />
        <RunSources sources={turn.sources} />
      </div>
    </li>
  );
}

/** Conversa inteira por sessão (ADR-0054), com os turnos mais antigos sob demanda. */
export default function SessionPage() {
  // o Next devolve o trecho do endereço ainda codificado
  const id = decodeURIComponent(useParams<{ id: string }>().id);
  const conversation = useInfiniteQuery({
    queryKey: ["session", id],
    initialPageParam: undefined as string | undefined,
    queryFn: async ({ pageParam, signal }) => {
      const result = await client.GET("/api/v1/sessions/{session_id}", {
        params: { path: { session_id: id }, query: { before: pageParam } },
        signal,
      });
      if (!result.data) {
        throw new Error(
          result.response.status === 404
            ? "Conversa não encontrada, ou de outra pessoa."
            : "Falha ao carregar a conversa.",
        );
      }
      return result.data;
    },
    getNextPageParam: (page) => page.next_before ?? undefined,
    retry: false,
  });
  const summary = conversation.data?.pages[0];
  // a API devolve do mais novo ao mais antigo; a leitura é na ordem em que aconteceu
  const turns = conversation.data?.pages.flatMap((page) => page.turns).toReversed() ?? [];

  return (
    <main className="mx-auto flex w-full max-w-4xl flex-col gap-4 px-4 py-5 sm:px-6">
      <header className="border-border border-b pb-4">
        <h1 className="text-2xl font-semibold tracking-tight">Conversa</h1>
        {summary && (
          <p className="text-muted-foreground mt-1 text-sm">
            {summary.total_turns} {summary.total_turns === 1 ? "resposta" : "respostas"} ·{" "}
            {when(summary.started_at)} a {when(summary.last_at)} · {tokens(summary.total_tokens)} ·{" "}
            {cost(summary.cost, summary.cost_partial)}
          </p>
        )}
        {summary?.channel_kind && (
          <p className="text-muted-foreground mt-1 text-sm">
            Veio do {CHANNEL_LABEL[summary.channel_kind] ?? summary.channel_kind}. As mensagens do
            atendente ficam em{" "}
            <Link href="/conversas" className="text-accent hover:underline">
              Conversas
            </Link>
            .
          </p>
        )}
      </header>
      {conversation.isPending && (
        <p role="status" className="text-muted-foreground text-sm">
          Carregando…
        </p>
      )}
      {conversation.isError && (
        <p role="alert" className="text-destructive text-sm">
          {conversation.error.message}
        </p>
      )}
      {conversation.hasNextPage && (
        <Button
          size="sm"
          variant="muted"
          className="self-center"
          disabled={conversation.isFetchingNextPage}
          onClick={() => void conversation.fetchNextPage()}
        >
          {conversation.isFetchingNextPage ? "Carregando…" : "Carregar mensagens anteriores"}
        </Button>
      )}
      <ol aria-label="Turnos da conversa" className="flex flex-col gap-3">
        {turns.map((turn) => (
          <Turn key={turn.id} turn={turn} />
        ))}
      </ol>
    </main>
  );
}
