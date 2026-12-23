"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ThumbsDown, ThumbsUp } from "lucide-react";
import { useId, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import client from "@/lib/api/client";
import { apiErrorMessage } from "@/lib/api/errors";
import type { components } from "@/lib/api/schema.d.ts";

export type RunFeedbackEntry = components["schemas"]["RunFeedbackEntry"];
type FeedbackInput = components["schemas"]["FeedbackInput"];
type Reason = NonNullable<FeedbackInput["reason"]>;

export const REASON_LABEL: Record<Reason, string> = {
  incorrect: "Informação errada",
  incomplete: "Resposta incompleta",
  off_topic: "Não respondeu ao pedido",
  tone: "Tom inadequado",
  slow: "Demorou",
  other: "Outro motivo",
};

const RATING_LABEL = { good: "Boa resposta", bad: "Resposta ruim" } as const;
const MAX_COMMENT = 500;

/** Avalia a resposta de um run; clicar de novo na nota marcada desfaz. */
export function RateRun({ runId, current }: { runId: string; current?: RunFeedbackEntry }) {
  const queryClient = useQueryClient();
  const fieldId = useId();
  // resposta da última gravação, para a tela não esperar a lista recarregar
  const [saved, setSaved] = useState<"good" | "bad" | null>(current?.rating ?? null);
  const [explaining, setExplaining] = useState(false);
  const [reason, setReason] = useState<Reason | "">(current?.reason ?? "");
  const [comment, setComment] = useState(current?.comment ?? "");

  const rate = useMutation({
    mutationFn: async (body: FeedbackInput | null) => {
      const params = { path: { run_id: runId } };
      const result = body
        ? await client.POST("/api/v1/runs/{run_id}/feedback", { params, body })
        : await client.DELETE("/api/v1/runs/{run_id}/feedback", { params });
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao avaliar"));
      return body?.rating ?? null;
    },
    onSuccess: (rating) => {
      setSaved(rating);
      void queryClient.invalidateQueries({ queryKey: ["runs"] });
      void queryClient.invalidateQueries({ queryKey: ["session"] });
    },
    onError: (error) => toast.error(error.message),
  });

  function choose(rating: "good" | "bad") {
    const undo = saved === rating;
    setExplaining(rating === "bad" && !undo);
    if (undo || rating === "good") {
      setReason("");
      setComment("");
    }
    rate.mutate(undo ? null : { rating });
  }

  return (
    <div className="flex flex-col gap-2">
      <div role="group" aria-label="Avaliação da resposta" className="flex gap-2">
        {(["good", "bad"] as const).map((rating) => (
          <Button
            key={rating}
            size="xs"
            variant={saved === rating ? "accent" : "muted"}
            aria-pressed={saved === rating}
            disabled={rate.isPending}
            onClick={() => choose(rating)}
          >
            {rating === "good" ? <ThumbsUp aria-hidden /> : <ThumbsDown aria-hidden />}
            {RATING_LABEL[rating]}
          </Button>
        ))}
      </div>
      {explaining && saved === "bad" && (
        <form
          className="flex max-w-md flex-col gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            rate.mutate(
              { rating: "bad", reason: reason || null, comment: comment.trim() || null },
              { onSuccess: () => setExplaining(false) },
            );
          }}
        >
          <label htmlFor={`${fieldId}-reason`} className="text-[13px]">
            O que faltou? (opcional)
          </label>
          <select
            id={`${fieldId}-reason`}
            value={reason}
            onChange={(event) => setReason(event.target.value as Reason | "")}
            className="border-border text-foreground rounded border bg-[var(--input)] px-2 py-1 text-[13px]"
          >
            <option value="">Sem motivo</option>
            {Object.entries(REASON_LABEL).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
          <label htmlFor={`${fieldId}-comment`} className="text-[13px]">
            Comentário (opcional)
          </label>
          <textarea
            id={`${fieldId}-comment`}
            value={comment}
            maxLength={MAX_COMMENT}
            rows={2}
            onChange={(event) => setComment(event.target.value)}
            aria-describedby={`${fieldId}-hint`}
            className="border-border text-foreground rounded border bg-[var(--input)] px-2 py-1 text-[13px]"
          />
          <p id={`${fieldId}-hint`} className="text-muted-foreground text-xs">
            Dados pessoais são mascarados antes de gravar.
          </p>
          <Button type="submit" size="xs" className="self-start" disabled={rate.isPending}>
            Salvar motivo
          </Button>
        </form>
      )}
    </div>
  );
}

/** Notas já dadas: quem avaliou aparece pelo papel na conversa, não pelo nome. */
export function FeedbackList({ entries }: { entries: RunFeedbackEntry[] }) {
  if (entries.length === 0) return null;
  return (
    <ul aria-label="Avaliações" className="text-muted-foreground flex flex-col gap-1 text-xs">
      {entries.map((entry, position) => (
        <li key={position}>
          {entry.mine ? "Sua avaliação" : entry.own ? "Quem perguntou" : "Equipe"}:{" "}
          <span className="text-foreground">{RATING_LABEL[entry.rating]}</span>
          {entry.reason && <> · {REASON_LABEL[entry.reason]}</>}
          {entry.comment && <> · {entry.comment}</>}
        </li>
      ))}
    </ul>
  );
}
