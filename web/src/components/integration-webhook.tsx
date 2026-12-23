"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";
import client from "@/lib/api/client";
import { apiErrorMessage } from "@/lib/api/errors";
import type { components } from "@/lib/api/schema.d.ts";
import { Button } from "@/components/ui/button";

type Integration = components["schemas"]["IntegrationResponse"];
type OutboundEvent = components["schemas"]["OutboundWebhookInput"]["events"][number];

const inputCls =
  "w-full rounded border border-border bg-[var(--input)] px-3 py-1.5 text-[13px] text-foreground placeholder:text-muted-foreground focus:border-accent focus:outline-none";

export const OUTBOUND_EVENTS: { value: OutboundEvent; label: string }[] = [
  { value: "run.finished", label: "Execução terminou, com sucesso, erro ou cancelamento" },
  { value: "run.paused", label: "Execução parou à espera de aprovação" },
  { value: "conversation.handed_off", label: "Conversa de canal passou para um atendente" },
];

function when(iso: string): string {
  return new Date(iso).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" });
}

/** URL, eventos e teste do webhook de saída; o segredo aparece uma vez, ao gravar a URL. */
export function IntegrationWebhook({
  integration,
  onClose,
}: {
  integration: Integration;
  onClose: () => void;
}) {
  const id = useId();
  const queryClient = useQueryClient();
  const webhook = integration.webhook;
  const [url, setUrl] = useState("");
  const [events, setEvents] = useState<string[]>(
    webhook?.events ?? OUTBOUND_EVENTS.map((event) => event.value),
  );
  const [secret, setSecret] = useState<string | null>(null);
  const path = { params: { path: { integration_id: integration.id } } };
  const refresh = () => void queryClient.invalidateQueries({ queryKey: ["integrations"] });

  const save = useMutation({
    mutationFn: async () => {
      const result = await client.PUT("/api/v1/integrations/{integration_id}/webhook", {
        ...path,
        body: {
          url: url.trim() || null,
          events: OUTBOUND_EVENTS.map((event) => event.value).filter((value) =>
            events.includes(value),
          ),
        },
      });
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao salvar o webhook"));
      return result.data!;
    },
    onSuccess: (saved) => {
      // sem URL nova o segredo não muda, e o que está na tela continua valendo
      if (saved.secret) setSecret(saved.secret);
      setUrl("");
      refresh();
    },
  });
  const test = useMutation({
    mutationFn: async () => {
      const result = await client.POST("/api/v1/integrations/{integration_id}/webhook/test", path);
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao testar o webhook"));
    },
    onSuccess: refresh,
  });
  const remove = useMutation({
    mutationFn: async () => {
      const result = await client.DELETE("/api/v1/integrations/{integration_id}/webhook", path);
      if (result.error)
        throw new Error(apiErrorMessage(result.error, "Falha ao remover o webhook"));
    },
    onSuccess: () => {
      setSecret(null);
      refresh();
    },
  });
  const error = save.error ?? test.error ?? remove.error;

  return (
    <section
      aria-label={`Webhook de ${integration.name}`}
      className="border-border flex w-full flex-col gap-3 rounded border p-3"
    >
      <p className="text-muted-foreground text-[12px]">
        O Automata avisa o seu sistema em vez de ele ficar perguntando. O aviso leva só ids e
        situação, nunca o texto da conversa: busque a resposta com o token da integração.
      </p>
      {webhook && (
        <div className="flex flex-wrap items-center gap-2 text-[12px]">
          <span className="text-foreground">
            Avisando em <code>{webhook.host}</code>
          </span>
          <Button size="xs" variant="muted" disabled={test.isPending} onClick={() => test.mutate()}>
            {test.isPending ? "Enviando…" : "Enviar teste"}
          </Button>
          <Button
            size="xs"
            variant="subtleDestructive"
            disabled={remove.isPending}
            onClick={() => remove.mutate()}
          >
            Remover webhook
          </Button>
        </div>
      )}
      <form
        className="flex flex-col gap-3"
        onSubmit={(event) => {
          event.preventDefault();
          save.mutate();
        }}
      >
        <div className="flex flex-col gap-1">
          <label htmlFor={`${id}-url`} className="text-foreground text-[13px] font-medium">
            {webhook ? "Nova URL (vazia mantém a atual)" : "URL do webhook"}
          </label>
          <input
            id={`${id}-url`}
            type="url"
            value={url}
            maxLength={2000}
            autoComplete="off"
            placeholder="https://sistema.exemplo.com/automata"
            onChange={(e) => setUrl(e.target.value)}
            className={inputCls}
          />
        </div>
        <fieldset className="flex flex-col gap-1.5">
          <legend className="text-foreground mb-1 text-[13px] font-medium">Eventos</legend>
          {OUTBOUND_EVENTS.map((event) => (
            <label key={event.value} className="flex items-center gap-2 text-[13px]">
              <input
                type="checkbox"
                checked={events.includes(event.value)}
                onChange={(e) =>
                  setEvents((current) =>
                    e.target.checked
                      ? [...current, event.value]
                      : current.filter((value) => value !== event.value),
                  )
                }
              />
              <span className="text-foreground">{event.label}</span>
            </label>
          ))}
        </fieldset>
        <div className="flex flex-wrap gap-2">
          <Button
            type="submit"
            size="xs"
            variant="strong"
            disabled={save.isPending || events.length === 0 || (!webhook && !url.trim())}
          >
            {save.isPending ? "Salvando…" : "Salvar webhook"}
          </Button>
          <Button size="xs" variant="muted" onClick={onClose}>
            Fechar
          </Button>
        </div>
      </form>
      {secret && (
        <div
          role="alertdialog"
          aria-label="Segredo do webhook"
          className="flex flex-col gap-1 rounded border border-amber-500/50 p-2 text-[12px]"
        >
          <p className="text-foreground">
            Guarde o segredo: ele não será mostrado de novo. Cada aviso leva{" "}
            <code>X-Automata-Signature: sha256=…</code>, o HMAC do corpo com este segredo, e{" "}
            <code>X-Automata-Delivery</code>, o id para descartar repetição.
          </p>
          <code className="border-border bg-muted rounded border p-1 break-all">{secret}</code>
          <div>
            <Button size="xs" variant="muted" onClick={() => setSecret(null)}>
              Já guardei
            </Button>
          </div>
        </div>
      )}
      {webhook?.last_status && (
        <p
          role="status"
          className={`text-[11px] ${webhook.last_status.startsWith("HTTP 2") ? "text-muted-foreground" : "text-destructive"}`}
        >
          Último envio: {webhook.last_status}
          {webhook.last_at && ` · ${when(webhook.last_at)}`}
        </p>
      )}
      {error && (
        <p className="text-destructive text-[13px]" role="alert">
          {error.message}
        </p>
      )}
    </section>
  );
}
