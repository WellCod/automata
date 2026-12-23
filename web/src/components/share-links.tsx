"use client";

import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";
import { REASON_LABEL } from "@/components/run-feedback";
import { Button } from "@/components/ui/button";
import { Field, FieldDescription, FieldGroup, FieldLabel } from "@/components/ui/field";
import { PasswordInput } from "@/components/ui/password-input";
import { Badge } from "@/components/ui/status-badge";
import client from "@/lib/api/client";
import { apiErrorMessage } from "@/lib/api/errors";
import type { components } from "@/lib/api/schema.d.ts";
import { useCan } from "@/lib/api/users";
import { formatDateTime, formatTotalUsd } from "@/lib/format";

type ShareLink = components["schemas"]["ShareLinkResponse"];
type ShareTurn = components["schemas"]["ShareTurnResponse"];
type VersionOption = { id: string; version_number: number; status: string };
type CreatedLink = { title: string; url: string };

const inputCls =
  "w-full rounded border border-border bg-[var(--input)] px-3 py-1.5 text-[13px] text-foreground placeholder:text-muted-foreground transition-colors focus:border-accent focus:outline-none";
const STATUS: Record<ShareLink["status"], { label: string; tone: "active" | "neutral" }> = {
  active: { label: "Ativo", tone: "active" },
  expired: { label: "Vencido", tone: "neutral" },
  revoked: { label: "Revogado", tone: "neutral" },
  exhausted: { label: "Limite atingido", tone: "neutral" },
};

interface Props {
  configId: string;
  versions: VersionOption[];
  // versão já escolhida ao abrir o formulário: o rascunho ou, sem ele, a vigente
  suggestedVersionId?: string | null;
  // leva a mensagem ao formulário de caso de teste; workflow ainda não tem
  onMakeCase?: (runId: string) => void;
}

/** Links de teste do recurso: criar, revogar e ler as conversas (ADR-0059). */
export function ShareLinks({ configId, versions, suggestedVersionId, onMakeCase }: Props) {
  const canShare = useCan("configs:write");
  const queryClient = useQueryClient();
  const [creating, setCreating] = useState(false);
  // o endereço só existe na resposta da criação; sair da tela o perde
  const [created, setCreated] = useState<CreatedLink | null>(null);
  const [opened, setOpened] = useState<string | null>(null);
  const [revoking, setRevoking] = useState<string | null>(null);
  const linksKey = ["share-links", configId];
  const { data: links, isError } = useQuery({
    queryKey: linksKey,
    enabled: canShare,
    queryFn: async () => {
      const result = await client.GET("/api/v1/configs/{config_id}/share-links", {
        params: { path: { config_id: configId } },
      });
      if (!result.data) throw new Error("Falha ao carregar os links de teste");
      return result.data;
    },
  });
  const revoke = useMutation({
    mutationFn: async (linkId: string) => {
      const result = await client.DELETE("/api/v1/configs/{config_id}/share-links/{link_id}", {
        params: { path: { config_id: configId, link_id: linkId } },
      });
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao revogar"));
    },
    onSuccess: () => {
      setCreated(null);
      setRevoking(null);
      toast.success("Link revogado");
    },
    onError: (error) => toast.error(error.message),
    onSettled: () => void queryClient.invalidateQueries({ queryKey: linksKey }),
  });

  if (!canShare) return null;
  return (
    <section aria-label="Links de teste" className="flex flex-col gap-3 pt-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-foreground text-[13px] font-medium">Links de teste</h2>
        {!creating && versions.length > 0 && (
          <Button size="sm" onClick={() => setCreating(true)}>
            Criar link de teste
          </Button>
        )}
      </div>
      <p className="text-muted-foreground text-xs">
        Endereço para alguém de fora conversar com uma versão e comentar as respostas, sem conta. O
        link fica na versão escolhida: para testar um rascunho mais novo, crie outro.
      </p>
      {creating && (
        <ShareLinkForm
          configId={configId}
          versions={versions}
          suggestedVersionId={suggestedVersionId}
          onCancel={() => setCreating(false)}
          onCreated={(link) => {
            setCreated(link);
            setCreating(false);
            void queryClient.invalidateQueries({ queryKey: linksKey });
          }}
        />
      )}
      {created && <CreatedLinkBox link={created} onClose={() => setCreated(null)} />}
      {isError && (
        <p className="text-destructive text-[13px]">Erro ao carregar os links de teste.</p>
      )}
      {links && links.length > 0 && (
        <ul className="flex flex-col gap-1">
          {links.map((link) => (
            <li
              key={link.id}
              className="border-border bg-card flex flex-col gap-2 rounded border px-3 py-2"
            >
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-foreground text-[13px] font-medium break-words">
                  {link.title}
                </span>
                <Badge tone={STATUS[link.status].tone}>{STATUS[link.status].label}</Badge>
                <span className="text-muted-foreground text-[11px]">v{link.version_number}</span>
                {link.has_password && (
                  <span className="text-muted-foreground text-[11px]">com senha</span>
                )}
              </div>
              <p className="text-muted-foreground text-[11px]">
                {link.messages_used} de {link.max_messages} mensagens ·{" "}
                {formatTotalUsd(link.spent_usd)} de {formatTotalUsd(link.max_cost_usd)} ·{" "}
                {link.visitors} visitante(s) · {link.comments} comentário(s) ·{" "}
                {link.revoked_at
                  ? `revogado em ${formatDateTime(link.revoked_at)}`
                  : `vale até ${formatDateTime(link.expires_at)}`}
              </p>
              {link.accepted_tools.length > 0 && (
                <p className="text-muted-foreground text-[11px] wrap-anywhere">
                  Ferramentas que alteram dados: {link.accepted_tools.join(", ")}
                </p>
              )}
              <div className="flex flex-wrap gap-2">
                <Button
                  size="xs"
                  variant="muted"
                  aria-expanded={opened === link.id}
                  onClick={() => setOpened(opened === link.id ? null : link.id)}
                >
                  {opened === link.id ? "Fechar conversas" : "Ver conversas"}
                </Button>
                {(link.status === "active" || link.status === "exhausted") &&
                  revoking !== link.id && (
                    <Button
                      size="xs"
                      variant="subtleDestructive"
                      onClick={() => setRevoking(link.id)}
                    >
                      Revogar
                    </Button>
                  )}
              </div>
              {revoking === link.id && (
                <div role="alertdialog" aria-label="Confirmar" className="flex flex-col gap-2">
                  <p className="text-foreground text-[13px]">
                    Quem está com a página aberta para de receber resposta na hora. As conversas
                    continuam aqui.
                  </p>
                  <div className="flex gap-2">
                    <Button size="xs" variant="muted" onClick={() => setRevoking(null)}>
                      Cancelar
                    </Button>
                    <Button
                      size="xs"
                      variant="subtleDestructive"
                      disabled={revoke.isPending}
                      onClick={() => revoke.mutate(link.id)}
                    >
                      Revogar link
                    </Button>
                  </div>
                </div>
              )}
              {opened === link.id && (
                <ShareTurns configId={configId} linkId={link.id} onMakeCase={onMakeCase} />
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function ShareLinkForm({
  configId,
  versions,
  suggestedVersionId,
  onCancel,
  onCreated,
}: {
  configId: string;
  versions: VersionOption[];
  suggestedVersionId?: string | null;
  onCancel: () => void;
  onCreated: (link: CreatedLink) => void;
}) {
  const [versionId, setVersionId] = useState(suggestedVersionId ?? versions[0].id);
  const [title, setTitle] = useState("");
  const [days, setDays] = useState("7");
  const [messages, setMessages] = useState("50");
  const [cost, setCost] = useState("1");
  const [password, setPassword] = useState("");
  // o aceite vale para as ferramentas daquela versão: trocar a versão pede outro
  const [acceptedVersion, setAcceptedVersion] = useState<string | null>(null);
  const preview = useQuery({
    queryKey: ["share-link-preview", configId, versionId],
    staleTime: 0,
    queryFn: async () => {
      const result = await client.GET("/api/v1/configs/{config_id}/share-links/preview", {
        params: { path: { config_id: configId }, query: { version_id: versionId } },
      });
      if (!result.data)
        throw new Error(apiErrorMessage(result.error, "Falha ao conferir as ferramentas"));
      return result.data;
    },
  });
  const writes = preview.data?.writes ?? [];
  const accepted = acceptedVersion === versionId;
  const create = useMutation({
    mutationFn: async () => {
      const result = await client.POST("/api/v1/configs/{config_id}/share-links", {
        params: { path: { config_id: configId } },
        body: {
          version_id: versionId,
          title: title.trim(),
          expires_in_days: Number(days),
          max_messages: Number(messages),
          max_cost_usd: Number(cost),
          password: password || null,
          accepted_tools: accepted ? writes : [],
        },
      });
      if (!result.data) throw new Error(apiErrorMessage(result.error, "Falha ao criar o link"));
      return result.data;
    },
    onSuccess: (link) =>
      // sem PUBLIC_URL na API o link vem relativo: completa com o endereço em uso
      onCreated({
        title: link.title,
        url: new URL(link.link, window.location.origin).toString(),
      }),
    onError: () => {
      // a recusa pode ser de ferramenta que mudou desde a abertura do formulário
      setAcceptedVersion(null);
      void preview.refetch();
    },
  });
  const ready =
    preview.data !== undefined &&
    preview.data.problem === null &&
    (writes.length === 0 || accepted) &&
    title.trim() !== "";

  return (
    <form
      aria-label="Criar link de teste"
      className="border-border bg-card flex flex-col gap-4 rounded border p-4"
      onSubmit={(event) => {
        event.preventDefault();
        if (ready) create.mutate();
      }}
    >
      <FieldGroup>
        <Field>
          <FieldLabel htmlFor="share-title">Título da página</FieldLabel>
          <input
            id="share-title"
            required
            maxLength={120}
            value={title}
            onChange={(event) => setTitle(event.target.value)}
            placeholder="Assistente de atendimento"
            className={inputCls}
          />
          <FieldDescription>
            O visitante vê este texto, e não o nome interno do recurso.
          </FieldDescription>
        </Field>
        <Field>
          <FieldLabel htmlFor="share-version">Versão</FieldLabel>
          <select
            id="share-version"
            value={versionId}
            onChange={(event) => setVersionId(event.target.value)}
            className={inputCls}
          >
            {versions.map((version) => (
              <option key={version.id} value={version.id}>
                v{version.version_number} ({version.status === "draft" ? "rascunho" : "publicada"})
              </option>
            ))}
          </select>
        </Field>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          <NumberField
            id="share-days"
            label="Validade (dias)"
            max={30}
            value={days}
            onChange={setDays}
          />
          <NumberField
            id="share-messages"
            label="Limite de mensagens"
            max={1000}
            value={messages}
            onChange={setMessages}
          />
          <NumberField
            id="share-cost"
            label="Teto de custo (US$)"
            min={0.01}
            max={100}
            step="0.01"
            value={cost}
            onChange={setCost}
          />
        </div>
        <Field>
          <FieldLabel htmlFor="share-link-password">Senha (opcional)</FieldLabel>
          <PasswordInput
            id="share-link-password"
            autoComplete="new-password"
            minLength={8}
            maxLength={128}
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            className={inputCls}
          />
          <FieldDescription>
            Pelo menos 8 caracteres. Mande por outro canal: ela não aparece de novo.
          </FieldDescription>
        </Field>
      </FieldGroup>
      {preview.isPending && (
        <p role="status" className="text-muted-foreground text-[13px]">
          Conferindo as ferramentas…
        </p>
      )}
      {preview.data?.problem && (
        <p role="alert" className="text-destructive text-[13px]">
          {preview.data.problem}
        </p>
      )}
      {writes.length > 0 && (
        <div className="flex flex-col gap-2 text-[13px]">
          <p className="text-foreground font-medium">
            Estas ferramentas alteram dados de verdade e o visitante pode acioná-las:
          </p>
          <ul className="text-muted-foreground list-disc pl-5 wrap-anywhere">
            {writes.map((tool) => (
              <li key={tool}>{tool}</li>
            ))}
          </ul>
          <label className="text-foreground flex items-start gap-2">
            <input
              type="checkbox"
              checked={accepted}
              onChange={(event) => setAcceptedVersion(event.target.checked ? versionId : null)}
              className="mt-0.5"
            />
            Confirmo que quem tiver o link pode acionar estas ferramentas
          </label>
        </div>
      )}
      {preview.data && preview.data.removed.length > 0 && (
        <p className="text-muted-foreground text-[13px] wrap-anywhere">
          Pedem aprovação e ficam fora do link: {preview.data.removed.join(", ")}
        </p>
      )}
      {(create.error ?? preview.error) && (
        <p className="text-destructive text-[13px]" role="alert">
          {(create.error ?? preview.error)?.message}
        </p>
      )}
      <div className="flex justify-end gap-2">
        <Button variant="muted" onClick={onCancel}>
          Cancelar
        </Button>
        <Button type="submit" variant="strong" disabled={!ready || create.isPending}>
          {create.isPending ? "Criando…" : "Criar link"}
        </Button>
      </div>
    </form>
  );
}

function NumberField({
  id,
  label,
  value,
  onChange,
  max,
  min = 1,
  step = "1",
}: {
  id: string;
  label: string;
  value: string;
  onChange: (value: string) => void;
  max: number;
  min?: number;
  step?: string;
}) {
  return (
    <Field>
      <FieldLabel htmlFor={id}>{label}</FieldLabel>
      <input
        id={id}
        type="number"
        required
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        className={inputCls}
      />
    </Field>
  );
}

function CreatedLinkBox({ link, onClose }: { link: CreatedLink; onClose: () => void }) {
  async function copy() {
    try {
      await navigator.clipboard.writeText(link.url);
      toast.success("Link copiado");
    } catch {
      toast.error("Não foi possível copiar: selecione o link");
    }
  }

  return (
    <div className="border-border bg-card flex flex-col gap-2 rounded border p-4">
      <label htmlFor="created-share-link" className="text-foreground text-[13px] font-medium">
        Endereço de {link.title}
      </label>
      <p className="text-muted-foreground text-[13px]">
        Quem tiver o endereço inteiro conversa com esta versão. Ele não aparece de novo: se perder,
        revogue e crie outro.
      </p>
      <div className="flex flex-wrap gap-2">
        <input
          id="created-share-link"
          readOnly
          value={link.url}
          onFocus={(event) => event.target.select()}
          className={`${inputCls} min-w-0 flex-1 font-mono`}
        />
        <Button size="sm" variant="strong" onClick={() => void copy()}>
          Copiar
        </Button>
        <Button size="sm" variant="muted" onClick={onClose}>
          Fechar
        </Button>
      </div>
    </div>
  );
}

function ShareTurns({
  configId,
  linkId,
  onMakeCase,
}: {
  configId: string;
  linkId: string;
  onMakeCase?: (runId: string) => void;
}) {
  const [commented, setCommented] = useState(false);
  const pages = useInfiniteQuery({
    queryKey: ["share-turns", configId, linkId, commented],
    initialPageParam: undefined as string | undefined,
    queryFn: async ({ pageParam }) => {
      const result = await client.GET("/api/v1/configs/{config_id}/share-links/{link_id}/turns", {
        params: {
          path: { config_id: configId, link_id: linkId },
          query: { commented, before: pageParam },
        },
      });
      if (!result.data) throw new Error("Falha ao carregar as conversas");
      return result.data;
    },
    getNextPageParam: (page) => page.next_before ?? undefined,
  });
  const turns = pages.data?.pages.flatMap((page) => page.turns) ?? [];

  return (
    <div className="border-border flex flex-col gap-3 border-t pt-3">
      <label className="text-foreground flex items-center gap-2 text-[13px]">
        <input
          type="checkbox"
          checked={commented}
          onChange={(event) => setCommented(event.target.checked)}
        />
        Só com comentário
      </label>
      {pages.isPending && <p className="text-muted-foreground text-[13px]">Carregando…</p>}
      {pages.isError && (
        <p className="text-destructive text-[13px]">Erro ao carregar as conversas.</p>
      )}
      {pages.isSuccess && turns.length === 0 && (
        <p className="text-muted-foreground text-[13px]">
          {commented ? "Nenhum comentário ainda." : "Ninguém conversou por este link ainda."}
        </p>
      )}
      {turns.length > 0 && (
        <ul aria-label="Mensagens" className="flex flex-col gap-3">
          {turns.map((turn) => (
            <ShareTurnItem key={turn.id} turn={turn} onMakeCase={onMakeCase} />
          ))}
        </ul>
      )}
      {pages.hasNextPage && (
        <Button
          size="xs"
          variant="muted"
          className="self-start"
          disabled={pages.isFetchingNextPage}
          onClick={() => void pages.fetchNextPage()}
        >
          Carregar anteriores
        </Button>
      )}
    </div>
  );
}

function ShareTurnItem({
  turn,
  onMakeCase,
}: {
  turn: ShareTurn;
  onMakeCase?: (runId: string) => void;
}) {
  const runId = turn.run_id;
  return (
    <li className="flex flex-col gap-1 text-[13px]">
      <p className="text-muted-foreground text-[11px] break-all">
        {formatDateTime(turn.created_at)} · {turn.visitor ?? "visitante apagado"}
      </p>
      <p className="text-foreground wrap-anywhere whitespace-pre-wrap">
        <span className="text-muted-foreground">Visitante: </span>
        {turn.message ?? "conteúdo apagado ou não guardado"}
      </p>
      <p className="text-foreground wrap-anywhere whitespace-pre-wrap">
        <span className="text-muted-foreground">Resposta: </span>
        {turn.answer ?? "sem resposta guardada"}
      </p>
      {turn.feedback && (
        <p className="text-foreground wrap-anywhere">
          <span className="text-muted-foreground">Comentário: </span>
          {turn.feedback.rating === "good" ? "boa resposta" : "resposta ruim"}
          {turn.feedback.reason && ` · ${REASON_LABEL[turn.feedback.reason]}`}
          {turn.feedback.comment && ` · ${turn.feedback.comment}`}
        </p>
      )}
      {onMakeCase && turn.can_become_case && runId && (
        <Button size="xs" variant="muted" className="self-start" onClick={() => onMakeCase(runId)}>
          Virar caso de teste
        </Button>
      )}
    </li>
  );
}
