"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";

import { formatUsd } from "@/components/budget-section";
import { Button } from "@/components/ui/button";
import type { Channel, WebSettings } from "@/lib/api/channels";
import client from "@/lib/api/client";
import { apiErrorMessage } from "@/lib/api/errors";
import { parseUsd, usdText } from "@/lib/usd-input";

/** Opções do chat do site como texto, do jeito que os campos as editam. */
export interface SiteChatForm {
  origins: string;
  title: string;
  color: string;
  position: "right" | "left";
  greeting: string;
  monthlyUsd: string;
  dailyPerVisitor: string;
  daily: string;
}

/** Valores do canal; no canal novo, os limites vêm preenchidos e o teto, vazio de propósito. */
export function siteChatForm(settings: WebSettings | null | undefined): SiteChatForm {
  return {
    origins: (settings?.origins ?? []).join("\n"),
    title: settings?.title ?? "Fale com a gente",
    color: settings?.color ?? "#1d4ed8",
    position: settings?.position === "left" ? "left" : "right",
    greeting: settings?.greeting ?? "",
    monthlyUsd: usdText(settings?.monthly_usd),
    dailyPerVisitor: String(settings?.daily_messages_per_visitor ?? 50),
    daily: String(settings?.daily_messages ?? 1000),
  };
}

/** O que vai para a API; levanta com a mensagem do que falta. */
export function parseSiteChat(form: SiteChatForm): WebSettings {
  const origins = form.origins.split(/\s+/).filter(Boolean);
  if (origins.length === 0) throw new Error("Informe pelo menos um endereço de site.");
  const monthlyUsd = parseUsd(form.monthlyUsd);
  if (monthlyUsd === null) throw new Error("Informe o teto de custo do canal no mês.");
  return {
    origins,
    title: form.title,
    color: form.color,
    position: form.position,
    greeting: form.greeting,
    monthly_usd: monthlyUsd,
    daily_messages_per_visitor: Number(form.dailyPerVisitor),
    daily_messages: Number(form.daily),
  };
}

const labelCls = "text-foreground flex flex-col gap-1 text-[12px] font-medium";
const hintCls = "text-muted-foreground text-[11px] font-normal";

export function SiteChatFields({
  value,
  onChange,
  className,
}: {
  value: SiteChatForm;
  onChange: (value: SiteChatForm) => void;
  className: string;
}) {
  const set = (changes: Partial<SiteChatForm>) => onChange({ ...value, ...changes });
  return (
    <>
      <fieldset className="flex flex-col gap-2">
        <legend className="text-foreground mb-1 text-[13px] font-medium">Site e aparência</legend>
        <label className={labelCls}>
          Endereços do site, um por linha
          <textarea
            className={`${className} min-h-16`}
            value={value.origins}
            required
            placeholder="https://www.exemplo.com"
            onChange={(event) => set({ origins: event.target.value })}
          />
          <span className={hintCls}>
            Só estes sites mostram o chat. Use o endereço exato, com https e sem barra no fim. Com e
            sem www são dois endereços.
          </span>
        </label>
        <div className="grid gap-3 sm:grid-cols-3">
          <label className={labelCls}>
            Título da janela
            <input
              className={className}
              value={value.title}
              required
              maxLength={60}
              onChange={(event) => set({ title: event.target.value })}
            />
          </label>
          <label className={labelCls}>
            Cor
            <input
              type="color"
              className="border-border h-8 w-full rounded border bg-[var(--input)] p-1"
              value={value.color}
              onChange={(event) => set({ color: event.target.value })}
            />
            <span className={hintCls}>
              O texto sobre ela fica preto ou branco, o que se lê melhor.
            </span>
          </label>
          <label className={labelCls}>
            Posição do botão
            <select
              className={className}
              value={value.position}
              onChange={(event) =>
                set({ position: event.target.value === "left" ? "left" : "right" })
              }
            >
              <option value="right">Direita</option>
              <option value="left">Esquerda</option>
            </select>
          </label>
        </div>
        <label className={labelCls}>
          Mensagem inicial (opcional)
          <input
            className={className}
            value={value.greeting}
            maxLength={500}
            onChange={(event) => set({ greeting: event.target.value })}
          />
          <span className={hintCls}>Aparece ao abrir a janela, sem chamar o modelo.</span>
        </label>
      </fieldset>
      <fieldset className="flex flex-col gap-2">
        <legend className="text-foreground mb-1 text-[13px] font-medium">Limites</legend>
        <div className="grid gap-3 sm:grid-cols-3">
          <label className={labelCls}>
            Teto do canal no mês, em US$
            <input
              className={className}
              inputMode="decimal"
              value={value.monthlyUsd}
              required
              onChange={(event) => set({ monthlyUsd: event.target.value })}
            />
          </label>
          <label className={labelCls}>
            Mensagens por visitante no dia
            <input
              type="number"
              className={className}
              min={1}
              max={1000}
              value={value.dailyPerVisitor}
              required
              onChange={(event) => set({ dailyPerVisitor: event.target.value })}
            />
          </label>
          <label className={labelCls}>
            Mensagens do canal no dia
            <input
              type="number"
              className={className}
              min={1}
              max={100000}
              value={value.daily}
              required
              onChange={(event) => set({ daily: event.target.value })}
            />
          </label>
        </div>
        <p className={hintCls}>
          O chat é público, e o visitante anônimo pode recomeçar como outro. Quem segura o gasto é o
          teto do canal: ao chegar nele, o agente para de responder até o mês virar.
        </p>
      </fieldset>
    </>
  );
}

/** Trecho para colar no site e a chave que identifica quem já entrou nele. */
export function SiteChatInstall({ channel }: { channel: Channel }) {
  const queryClient = useQueryClient();
  const [newKey, setNewKey] = useState<string | null>(null);
  const [confirming, setConfirming] = useState<"replace" | "remove" | null>(null);
  const origin = typeof window === "undefined" ? "" : window.location.origin;
  const snippet = `<script src="${origin}/widget.js" data-channel="${channel.id}" defer></script>`;
  const hasKey = channel.credential_fields.includes("identity_key");

  const changed = () => {
    setConfirming(null);
    void queryClient.invalidateQueries({ queryKey: ["channels"] });
  };
  const params = { params: { path: { channel_id: channel.id } } };
  const create = useMutation({
    mutationFn: async () => {
      const result = await client.POST("/api/v1/channels/{channel_id}/identity-key", params);
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao criar a chave"));
      return result.data!;
    },
    onSuccess: (created) => {
      setNewKey(created.identity_key);
      changed();
    },
    onError: (error) => toast.error(error.message),
  });
  const remove = useMutation({
    mutationFn: async () => {
      const result = await client.DELETE("/api/v1/channels/{channel_id}/identity-key", params);
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao desligar"));
    },
    onSuccess: () => {
      setNewKey(null);
      changed();
      toast.success("Identificação desligada");
    },
    onError: (error) => toast.error(error.message),
  });
  const pending = create.isPending || remove.isPending;

  async function copy(text: string, done: string) {
    try {
      await navigator.clipboard.writeText(text);
      toast.success(done);
    } catch {
      toast.error("O navegador não deixou copiar. Selecione o texto e copie.");
    }
  }

  return (
    <div className="flex flex-col gap-2 text-[12px]">
      <p className="text-muted-foreground">
        Cole antes de <code>&lt;/body&gt;</code> nas páginas de{" "}
        {(channel.web_settings?.origins ?? []).join(", ")}:
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <code className="border-border bg-muted text-foreground rounded border px-2 py-1 break-all">
          {snippet}
        </code>
        <Button size="xs" onClick={() => void copy(snippet, "Trecho copiado")}>
          Copiar trecho
        </Button>
      </div>
      {channel.web_settings && (
        <p className="text-muted-foreground">
          Teto do canal: {formatUsd(channel.web_settings.monthly_usd)} no mês
        </p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-muted-foreground">
          {hasKey
            ? "Identificação ligada: o servidor do site assina quem entrou."
            : "Identificação desligada: todo visitante é anônimo."}
        </span>
        {!hasKey && (
          <Button size="xs" disabled={pending} onClick={() => create.mutate()}>
            Criar chave de identificação
          </Button>
        )}
        {hasKey && confirming === null && (
          <>
            <Button size="xs" onClick={() => setConfirming("replace")}>
              Trocar chave
            </Button>
            <Button size="xs" variant="subtleDestructive" onClick={() => setConfirming("remove")}>
              Desligar identificação
            </Button>
          </>
        )}
        {hasKey && confirming !== null && (
          <>
            <span className="text-foreground">
              A chave atual para de valer agora, e quem entrou com ela recomeça.
            </span>
            <Button
              size="xs"
              variant="destructive"
              disabled={pending}
              onClick={() => (confirming === "replace" ? create.mutate() : remove.mutate())}
            >
              {confirming === "replace" ? "Confirmar troca" : "Confirmar"}
            </Button>
            <Button size="xs" variant="muted" onClick={() => setConfirming(null)}>
              Manter
            </Button>
          </>
        )}
      </div>
      {newKey && (
        <div role="status" className="border-border flex flex-col gap-2 rounded border p-3">
          <p className="text-foreground">
            Guarde a chave no servidor do site. Ela não aparece de novo e nunca vai no código da
            página.
          </p>
          <div className="flex flex-wrap items-center gap-2">
            <code className="text-foreground break-all">{newKey}</code>
            <Button size="xs" onClick={() => void copy(newKey, "Chave copiada")}>
              Copiar chave
            </Button>
            <Button size="xs" variant="muted" onClick={() => setNewKey(null)}>
              Já guardei
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
