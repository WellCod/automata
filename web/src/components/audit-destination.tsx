"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";
import client from "@/lib/api/client";
import { apiErrorMessage } from "@/lib/api/errors";
import type { components } from "@/lib/api/schema.d.ts";
import { Button } from "@/components/ui/button";

type Destination = components["schemas"]["AuditDestination"];
type Start = Destination["start"];

const PATH = "/api/v1/audit/destination";
// a API para de contar aqui
const COUNT_LIMIT = 10_000;

const inputCls =
  "w-full rounded border border-border bg-[var(--input)] px-3 py-1.5 text-[13px] text-foreground placeholder:text-muted-foreground focus:border-accent focus:outline-none";

const START_OPTIONS: { value: Start; label: string; hint: string }[] = [
  {
    value: "now",
    label: "De agora em diante",
    hint: "só o que acontecer depois de ligar",
  },
  {
    value: "beginning",
    label: "Desde o início",
    hint: "toda a trilha guardada, em ordem, e depois o que for acontecendo",
  },
];

const dateFormat = new Intl.DateTimeFormat("pt-BR", { dateStyle: "short", timeStyle: "short" });
const when = (iso: string) => dateFormat.format(new Date(iso));

function pendingText(destination: Destination): string {
  if (destination.pending_events === 0) return "nada";
  const count =
    destination.pending_events > COUNT_LIMIT
      ? "mais de 10 mil eventos"
      : `${destination.pending_events.toLocaleString("pt-BR")} ${destination.pending_events === 1 ? "evento" : "eventos"}`;
  return destination.oldest_pending_at
    ? `${count}, o mais antigo de ${when(destination.oldest_pending_at)}`
    : count;
}

function Status({ destination }: { destination: Destination }) {
  const rows: [string, string][] = [
    [
      "Começo",
      destination.start_from
        ? `eventos a partir de ${when(destination.start_from)}`
        : "toda a trilha guardada",
    ],
    ["Último envio", destination.last_sent_at ? when(destination.last_sent_at) : "nenhum ainda"],
    ["Falta enviar", pendingText(destination)],
  ];
  return (
    <>
      <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1 text-[12px]">
        {rows.map(([label, value]) => (
          <div key={label} className="contents">
            <dt className="text-muted-foreground">{label}</dt>
            <dd className="text-foreground">{value}</dd>
          </div>
        ))}
      </dl>
      {destination.last_error && (
        <p className="text-destructive text-[12px] wrap-break-word" role="status">
          A última tentativa falhou: {destination.last_error}
          {destination.last_error_at && ` · ${when(destination.last_error_at)}`}.{" "}
          {destination.enabled &&
            destination.next_attempt_at &&
            `Próxima tentativa a partir de ${when(destination.next_attempt_at)}.`}
        </p>
      )}
      {destination.lost_events > 0 && (
        <p className="text-[12px] text-amber-600 dark:text-amber-400">
          A retenção apagou sem o destino receber: {destination.lost_events.toLocaleString("pt-BR")}
          {destination.lost_at && ` (última vez em ${when(destination.lost_at)})`}.
        </p>
      )}
    </>
  );
}

/** Destino externo da trilha: liga, testa, pausa e remove. O segredo aparece uma vez. */
export function AuditDestination() {
  const id = useId();
  const queryClient = useQueryClient();
  const [url, setUrl] = useState("");
  const [start, setStart] = useState<Start | null>(null);
  const [secret, setSecret] = useState<string | null>(null);
  const [confirmingRemoval, setConfirmingRemoval] = useState(false);
  const refresh = () => void queryClient.invalidateQueries({ queryKey: ["audit-destination"] });

  const {
    data: destination,
    isPending,
    isError,
  } = useQuery({
    queryKey: ["audit-destination"],
    queryFn: async () => {
      const result = await client.GET(PATH);
      if (result.error) throw new Error("Falha ao carregar o destino da trilha");
      // `undefined` não vale como dado no TanStack Query, e sem destino a API devolve null
      return result.data ?? null;
    },
    refetchInterval: 30_000,
    retry: false,
  });
  const save = useMutation({
    mutationFn: async () => {
      const result = await client.PUT(PATH, {
        body: { url: url.trim(), start: destination ? null : start },
      });
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao salvar o destino"));
      return result.data!;
    },
    onSuccess: (saved) => {
      setSecret(saved.secret);
      setUrl("");
      setStart(null);
      refresh();
    },
  });
  const toggle = useMutation({
    mutationFn: async (enabled: boolean) => {
      const result = await client.PATCH(PATH, { body: { enabled } });
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao mudar o envio"));
    },
    onSuccess: refresh,
  });
  const test = useMutation({
    mutationFn: async () => {
      const { data, error: failure } = await client.POST(`${PATH}/test`);
      if (failure) throw new Error(apiErrorMessage(failure, "Falha ao testar o destino"));
      return data!;
    },
    onSuccess: refresh,
  });
  const remove = useMutation({
    mutationFn: async () => {
      const { error: failure } = await client.DELETE(PATH);
      if (failure) throw new Error(apiErrorMessage(failure, "Falha ao remover o destino"));
    },
    onSuccess: () => {
      setSecret(null);
      setConfirmingRemoval(false);
      test.reset();
      refresh();
    },
  });
  const error = save.error ?? toggle.error ?? test.error ?? remove.error;

  return (
    <section
      aria-labelledby={`${id}-title`}
      className="border-border bg-card flex flex-col gap-3 rounded-lg border p-4"
    >
      <div className="flex flex-col gap-1">
        <h2 id={`${id}-title`} className="text-sm font-semibold">
          Envio contínuo
        </h2>
        <p className="text-muted-foreground text-[12px]">
          Manda cada evento da trilha ao seu SIEM em até um minuto, com o mesmo conteúdo do CSV. Se
          o destino cair, os eventos esperam e saem em ordem quando ele voltar. O aviso de falha é
          escolhido em Alertas.
        </p>
      </div>
      {isPending && (
        <p role="status" className="text-muted-foreground text-[12px]">
          Carregando…
        </p>
      )}
      {isError && (
        <p role="alert" className="text-destructive text-[13px]">
          Não foi possível carregar o destino da trilha.
        </p>
      )}
      {destination && (
        <>
          <div className="flex flex-wrap items-center gap-2 text-[12px]">
            <span className="text-foreground">
              {destination.enabled ? "Enviando para" : "Pausado:"} <code>{destination.host}</code>
            </span>
            <Button
              size="xs"
              variant="muted"
              disabled={test.isPending}
              onClick={() => test.mutate()}
            >
              {test.isPending ? "Enviando…" : "Enviar teste"}
            </Button>
            <Button
              size="xs"
              variant="muted"
              disabled={toggle.isPending}
              onClick={() => toggle.mutate(!destination.enabled)}
            >
              {destination.enabled ? "Pausar" : "Retomar"}
            </Button>
            {!confirmingRemoval && (
              <Button
                size="xs"
                variant="subtleDestructive"
                onClick={() => setConfirmingRemoval(true)}
              >
                Remover destino
              </Button>
            )}
          </div>
          {confirmingRemoval && (
            <div role="alertdialog" aria-label="Remover destino" className="flex flex-col gap-2">
              <p className="text-foreground text-[12px]">
                O que falta enviar deixa de sair, e o ponto em que o envio parou se perde. A trilha
                continua guardada aqui.
              </p>
              <div className="flex gap-2">
                <Button
                  size="xs"
                  variant="subtleDestructive"
                  disabled={remove.isPending}
                  onClick={() => remove.mutate()}
                >
                  Confirmar remoção
                </Button>
                <Button size="xs" variant="muted" onClick={() => setConfirmingRemoval(false)}>
                  Cancelar
                </Button>
              </div>
            </div>
          )}
          <Status destination={destination} />
          {!destination.enabled && (
            <p className="text-muted-foreground text-[12px]">
              Pausado, os eventos se acumulam. A retenção espera por eles até 30 dias além do prazo
              e depois apaga.
            </p>
          )}
          {test.data && (
            <p
              role="status"
              className={`text-[12px] ${test.data.delivered ? "text-muted-foreground" : "text-destructive"}`}
            >
              Teste: {test.data.status}
            </p>
          )}
        </>
      )}
      {destination !== undefined && (
        <form
          className="flex flex-col gap-3"
          onSubmit={(event) => {
            event.preventDefault();
            save.mutate();
          }}
        >
          <div className="flex flex-col gap-1">
            <label htmlFor={`${id}-url`} className="text-foreground text-[13px] font-medium">
              {destination ? "Trocar a URL" : "URL do destino"}
            </label>
            <input
              id={`${id}-url`}
              type="url"
              value={url}
              maxLength={2000}
              autoComplete="off"
              placeholder="https://siem.exemplo.com/automata"
              onChange={(e) => setUrl(e.target.value)}
              className={inputCls}
            />
            {destination && (
              <p className="text-muted-foreground text-[12px]">
                O envio continua de onde parou, e um segredo novo é gerado: o atual deixa de valer.
              </p>
            )}
          </div>
          {!destination && (
            <fieldset className="flex flex-col gap-1.5">
              <legend className="text-foreground mb-1 text-[13px] font-medium">
                Por onde começar
              </legend>
              {START_OPTIONS.map((option) => (
                <label key={option.value} className="flex items-baseline gap-2 text-[13px]">
                  <input
                    type="radio"
                    name={`${id}-start`}
                    checked={start === option.value}
                    onChange={() => setStart(option.value)}
                  />
                  <span className="text-foreground">
                    {option.label}{" "}
                    <span className="text-muted-foreground text-[12px]">({option.hint})</span>
                  </span>
                </label>
              ))}
            </fieldset>
          )}
          <div>
            <Button
              type="submit"
              size="xs"
              variant="strong"
              disabled={save.isPending || !url.trim() || (!destination && !start)}
            >
              {save.isPending ? "Salvando…" : destination ? "Trocar URL" : "Ligar envio"}
            </Button>
          </div>
        </form>
      )}
      {secret && (
        <div
          role="alertdialog"
          aria-label="Segredo do destino"
          className="flex flex-col gap-1 rounded border border-amber-500/50 p-2 text-[12px]"
        >
          <p className="text-foreground">
            Guarde o segredo: ele não será mostrado de novo. Cada lote leva{" "}
            <code>X-Automata-Signature: sha256=…</code>, o HMAC do corpo com este segredo. O mesmo
            evento pode chegar mais de uma vez: descarte pelo campo <code>id</code>.
          </p>
          <code className="border-border bg-muted rounded border p-1 break-all">{secret}</code>
          <div>
            <Button size="xs" variant="muted" onClick={() => setSecret(null)}>
              Já guardei
            </Button>
          </div>
        </div>
      )}
      {error && (
        <p className="text-destructive text-[13px]" role="alert">
          {error.message}
        </p>
      )}
    </section>
  );
}
