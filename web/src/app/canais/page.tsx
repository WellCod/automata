"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { PersonLimitField, PersonLimitText } from "@/components/person-limit";
import {
  parseSiteChat,
  SiteChatFields,
  SiteChatInstall,
  siteChatForm,
} from "@/components/site-chat-settings";
import { Button } from "@/components/ui/button";
import { PasswordInput } from "@/components/ui/password-input";
import { Badge } from "@/components/ui/status-badge";
import client from "@/lib/api/client";
import { fetchAllConfigs } from "@/lib/api/configs";
import {
  type Channel,
  CREDENTIAL_FIELDS,
  KIND_LABEL,
  useChannels,
  useSaveChannel,
  useTranscriptionModels,
  type WebSettings,
} from "@/lib/api/channels";
import { apiErrorMessage } from "@/lib/api/errors";
import { parseUsd, usdText } from "@/lib/usd-input";

const inputCls =
  "w-full rounded border border-border bg-[var(--input)] px-3 py-1.5 text-[13px] text-foreground placeholder:text-muted-foreground focus:border-accent focus:outline-none";
type ChannelKind = "whatsapp" | "slack" | "web";
const KINDS: ChannelKind[] = ["whatsapp", "slack", "web"];
const channelKind = (value: string | undefined): ChannelKind =>
  KINDS.find((kind) => kind === value) ?? "whatsapp";

const labelCls = "text-foreground flex flex-col gap-1 text-[12px] font-medium";

const DEFAULT_WELCOME =
  "Olá! Você está falando com um assistente automático, com inteligência artificial. " +
  "As mensagens desta conversa são guardadas para o atendimento. Para falar com uma " +
  "pessoa, peça um atendente. Para encerrar e apagar seus dados, envie SAIR.";

// lista separada por vírgula, como as palavras de saída do canal
function words(value: string): string[] {
  return value
    .split(",")
    .map((word) => word.trim())
    .filter(Boolean);
}

// quem pode responder num canal: só o publicado, com a versão vigente (ou o canário)
function useResponders() {
  return useQuery({
    queryKey: ["configs", "responders"],
    queryFn: async () => {
      const load = (kind: "agent" | "team" | "workflow") =>
        fetchAllConfigs({ kind, status: "published" }, "Falha ao carregar os agentes");
      return [...(await load("agent")), ...(await load("team")), ...(await load("workflow"))];
    },
  });
}

function webhookUrl(channel: Channel): string {
  // o painel é o endereço público; a rota /hooks repassa à API (ADR-0044)
  const origin = typeof window === "undefined" ? "" : window.location.origin;
  return `${origin}${channel.webhook_path}`;
}

interface FormProps {
  channel: Channel | null;
  onDone: () => void;
}

function ChannelForm({ channel, onDone }: FormProps) {
  const { data: responders = [] } = useResponders();
  const save = useSaveChannel();
  const [kind, setKind] = useState<ChannelKind>(channelKind(channel?.kind));
  const [name, setName] = useState(channel?.name ?? "");
  const [configId, setConfigId] = useState(channel?.config_id ?? "");
  const [creds, setCreds] = useState<Record<string, string>>({});
  const [handoff, setHandoff] = useState(channel?.handoff_enabled ?? true);
  const [keywords, setKeywords] = useState(
    (channel?.handoff_keywords ?? ["atendente", "humano"]).join(", "),
  );
  const [message, setMessage] = useState(
    channel?.handoff_message ?? "Vou te passar para uma pessoa da equipe. Um momento.",
  );
  // aviso ao titular e saída com exclusão (ADR-0045)
  const [welcome, setWelcome] = useState(channel?.welcome_message ?? DEFAULT_WELCOME);
  const [exitWords, setExitWords] = useState(
    (channel?.exit_keywords ?? ["sair", "apagar meus dados"]).join(", "),
  );

  // áudio e modelos de mensagem, só no WhatsApp (ADR-0061)
  const { data: transcriptionModels = [] } = useTranscriptionModels();
  const [transcriptionModel, setTranscriptionModel] = useState(channel?.transcription_model ?? "");
  const [accountId, setAccountId] = useState(channel?.business_account_id ?? "");

  const [personLimit, setPersonLimit] = useState(usdText(channel?.person_monthly_usd));
  const [limitError, setLimitError] = useState<string | null>(null);

  // endereços, aparência, limites e teto do chat do site (ADR-0060)
  const [siteChat, setSiteChat] = useState(() => siteChatForm(channel?.web_settings));

  function submit() {
    let personMonthlyUsd: number | null;
    let webSettings: WebSettings | null;
    try {
      personMonthlyUsd = parseUsd(personLimit);
      webSettings = kind === "web" ? parseSiteChat(siteChat) : null;
    } catch (error) {
      setLimitError((error as Error).message);
      return;
    }
    setLimitError(null);
    const handoffKeywords = keywords
      .split(",")
      .map((word) => word.trim())
      .filter(Boolean);
    const filled = Object.fromEntries(Object.entries(creds).filter(([, value]) => value.trim()));
    const common = {
      name,
      config_id: configId,
      handoff_enabled: handoff,
      handoff_keywords: handoffKeywords,
      handoff_message: message,
      welcome_message: welcome,
      exit_keywords: words(exitWords),
      person_monthly_usd: personMonthlyUsd,
      transcription_model: (kind === "whatsapp" && transcriptionModel) || null,
      business_account_id: (kind === "whatsapp" && accountId.trim()) || null,
      web_settings: webSettings,
    };
    const args =
      channel === null
        ? ({ id: null, body: { ...common, kind, credentials: filled, enabled: true } } as const)
        : ({
            id: channel.id,
            body: {
              ...common,
              enabled: channel.enabled,
              credentials: Object.keys(filled).length ? filled : null,
            },
          } as const);
    save.mutate(args, {
      onSuccess: (saved) => {
        toast.success(channel ? "Canal salvo" : "Canal criado");
        for (const warning of saved.warnings ?? []) toast.warning(warning);
        onDone();
      },
    });
  }

  return (
    <form
      aria-label={channel ? `Editar ${channel.name}` : "Novo canal"}
      className="border-border bg-card flex flex-col gap-3 rounded border p-4"
      onSubmit={(event) => {
        event.preventDefault();
        submit();
      }}
    >
      <div className="grid gap-3 sm:grid-cols-3">
        <label className={labelCls}>
          Tipo
          <select
            className={inputCls}
            value={kind}
            disabled={channel !== null}
            onChange={(e) => setKind(channelKind(e.target.value))}
          >
            <option value="whatsapp">WhatsApp</option>
            <option value="slack">Slack</option>
            <option value="web">Chat no site</option>
          </select>
        </label>
        <label className={labelCls}>
          Nome
          <input
            className={inputCls}
            value={name}
            required
            maxLength={80}
            onChange={(e) => setName(e.target.value)}
          />
        </label>
        <label className={labelCls}>
          Quem responde
          <select
            className={inputCls}
            value={configId}
            required
            onChange={(e) => setConfigId(e.target.value)}
          >
            <option value="">Escolha um agente, time ou workflow</option>
            {responders.map((responder) => (
              <option key={responder.id} value={responder.id}>
                {responder.name}
                {responder.kind === "team" ? " (time)" : ""}
                {responder.kind === "workflow" ? " (workflow)" : ""}
              </option>
            ))}
          </select>
        </label>
      </div>

      {kind === "web" && (
        <SiteChatFields value={siteChat} onChange={setSiteChat} className={inputCls} />
      )}

      <fieldset className={kind === "web" ? "hidden" : "flex flex-col gap-2"}>
        <legend className="text-foreground mb-1 text-[12px] font-medium">
          Credencial {channel ? "(vazio mantém a atual)" : ""}
        </legend>
        <div className="grid gap-3 sm:grid-cols-2">
          {CREDENTIAL_FIELDS[kind].map((field) => (
            <label key={field.key} className={labelCls}>
              {field.label}
              <PasswordInput
                className={inputCls}
                value={creds[field.key] ?? ""}
                required={channel === null}
                autoComplete="off"
                onChange={(e) =>
                  setCreds((current) => ({ ...current, [field.key]: e.target.value }))
                }
              />
            </label>
          ))}
        </div>
      </fieldset>

      <fieldset className="flex flex-col gap-2">
        <legend className="text-foreground mb-1 text-[12px] font-medium">
          Passagem para atendente
        </legend>
        <label className="text-foreground flex items-center gap-2 text-[12px]">
          <input type="checkbox" checked={handoff} onChange={(e) => setHandoff(e.target.checked)} />
          O cliente ou o agente podem pedir uma pessoa
        </label>
        {handoff && (
          <div className="grid gap-3 sm:grid-cols-2">
            <label className={labelCls}>
              Palavras do cliente, separadas por vírgula
              <input
                className={inputCls}
                value={keywords}
                onChange={(e) => setKeywords(e.target.value)}
              />
            </label>
            <label className={labelCls}>
              Mensagem ao passar
              <input
                className={inputCls}
                value={message}
                maxLength={500}
                onChange={(e) => setMessage(e.target.value)}
              />
            </label>
          </div>
        )}
      </fieldset>

      <fieldset className="flex flex-col gap-2">
        <legend className="text-foreground text-[13px] font-medium">Aviso e saída</legend>
        <label className={labelCls}>
          Mensagem de primeiro contato
          <textarea
            className={`${inputCls} min-h-20`}
            value={welcome}
            maxLength={1000}
            onChange={(e) => setWelcome(e.target.value)}
          />
          <span className="text-muted-foreground text-[11px]">
            Sai uma vez por conversa, antes da primeira resposta. Diga que é um assistente
            automático e como os dados são tratados. Vazio não avisa.
          </span>
        </label>
        <label className={labelCls}>
          Palavras de saída, separadas por vírgula
          <input
            className={inputCls}
            value={exitWords}
            onChange={(e) => setExitWords(e.target.value)}
          />
          <span className="text-muted-foreground text-[11px]">
            Mensagem que é só uma delas encerra a conversa e apaga os dados da pessoa, como um
            pedido de exclusão.
          </span>
        </label>
      </fieldset>

      {kind === "whatsapp" && (
        <fieldset className="flex flex-col gap-2">
          <legend className="text-foreground text-[13px] font-medium">
            Áudio e modelos de mensagem
          </legend>
          <label className={labelCls}>
            Transcrição de áudio
            <select
              className={inputCls}
              value={transcriptionModel}
              onChange={(e) => setTranscriptionModel(e.target.value)}
            >
              <option value="">Desligada: pede que a pessoa escreva</option>
              {/* ligado e sem chave agora: continua à vista para o owner poder desligar */}
              {transcriptionModel &&
                !transcriptionModels.some((model) => model.id === transcriptionModel) && (
                  <option value={transcriptionModel}>{transcriptionModel} (indisponível)</option>
                )}
              {transcriptionModels.map((model) => (
                <option key={model.id} value={model.id}>
                  {model.id} · US${" "}
                  {model.usd_per_minute.toLocaleString("pt-BR", { maximumFractionDigits: 6 })} por
                  minuto
                </option>
              ))}
            </select>
            <span className="text-muted-foreground text-[11px]">
              {transcriptionModels.length === 0
                ? "Precisa da OPENAI_API_KEY na API. "
                : "A voz vai para a OpenAI, a gravação é descartada e só o texto fica na conversa. "}
              A pessoa é avisada junto da mensagem de primeiro contato, ou na próxima resposta se já
              conversava.
            </span>
            {transcriptionModel && !welcome.trim() && (
              <span className="text-[11px] text-amber-600 dark:text-amber-400">
                Sem mensagem de primeiro contato, ninguém é avisado de que o áudio é transcrito.
              </span>
            )}
          </label>
          <label className={labelCls}>
            ID da conta do WhatsApp Business (opcional)
            <input
              className={inputCls}
              value={accountId}
              inputMode="numeric"
              pattern="\s*[0-9]{5,32}\s*"
              title="Só números, de 5 a 32 dígitos"
              onChange={(e) => setAccountId(e.target.value)}
            />
            <span className="text-muted-foreground text-[11px]">
              Libera os modelos aprovados em Conversas quando a janela de 24 horas fecha. Fica no
              Gerenciador do WhatsApp, em Configurações da conta; não é o ID do número. O token de
              acesso precisa da permissão whatsapp_business_management.
            </span>
          </label>
        </fieldset>
      )}

      <PersonLimitField
        audience="channel"
        value={personLimit}
        onChange={setPersonLimit}
        className={inputCls}
      />

      {limitError && (
        <p className="text-destructive text-[12px]" role="alert">
          {limitError}
        </p>
      )}
      {save.error && <p className="text-destructive text-[12px]">{save.error.message}</p>}
      <div className="flex justify-end gap-2">
        <Button size="sm" type="button" onClick={onDone}>
          Cancelar
        </Button>
        <Button size="sm" variant="accent" type="submit" disabled={save.isPending}>
          {save.isPending ? "Salvando…" : "Salvar canal"}
        </Button>
      </div>
    </form>
  );
}

function ChannelRow({ channel, onEdit }: { channel: Channel; onEdit: () => void }) {
  const queryClient = useQueryClient();
  const save = useSaveChannel();
  const [confirm, setConfirm] = useState(false);
  const test = useMutation({
    mutationFn: async () => {
      const result = await client.POST("/api/v1/channels/{channel_id}/test", {
        params: { path: { channel_id: channel.id } },
      });
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha no teste"));
      return result.data!;
    },
    onSuccess: (testResult) =>
      testResult.ok ? toast.success(testResult.detail) : toast.error(testResult.detail),
    onError: (e) => toast.error(e.message),
  });
  const remove = useMutation({
    mutationFn: async () => {
      const result = await client.DELETE("/api/v1/channels/{channel_id}", {
        params: { path: { channel_id: channel.id } },
      });
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao apagar"));
    },
    onSuccess: () => {
      toast.success("Canal apagado");
      void queryClient.invalidateQueries({ queryKey: ["channels"] });
    },
  });

  function toggle() {
    save.mutate({
      id: channel.id,
      body: {
        name: channel.name,
        config_id: channel.config_id,
        enabled: !channel.enabled,
        handoff_enabled: channel.handoff_enabled,
        handoff_keywords: channel.handoff_keywords,
        handoff_message: channel.handoff_message,
        welcome_message: channel.welcome_message,
        exit_keywords: channel.exit_keywords,
        credentials: null,
      },
    });
  }

  return (
    <li className="border-border flex flex-col gap-2 border-t py-3 text-[13px]">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-foreground font-medium">{channel.name}</span>
        <Badge tone="neutral">{KIND_LABEL[channel.kind] ?? channel.kind}</Badge>
        <Badge tone={channel.enabled ? "active" : "pending"}>
          {channel.enabled ? "Ligado" : "Desligado"}
        </Badge>
        <span className="text-muted-foreground">responde: {channel.config_name}</span>
      </div>
      {channel.kind === "web" ? (
        <SiteChatInstall channel={channel} />
      ) : (
        <p className="text-muted-foreground text-[12px] break-all">
          Webhook: <code className="text-foreground">{webhookUrl(channel)}</code>
        </p>
      )}
      <PersonLimitText value={channel.person_monthly_usd} />
      <div className="flex flex-wrap gap-2">
        <Button size="xs" onClick={() => test.mutate()} disabled={test.isPending}>
          {test.isPending
            ? "Testando…"
            : channel.kind === "web"
              ? "Conferir canal"
              : "Testar credencial"}
        </Button>
        <Button size="xs" onClick={onEdit}>
          Editar
        </Button>
        <Button size="xs" onClick={toggle} disabled={save.isPending}>
          {channel.enabled ? "Desligar" : "Ligar"}
        </Button>
        {confirm ? (
          <>
            <Button size="xs" variant="destructive" onClick={() => remove.mutate()}>
              Apagar canal e conversas
            </Button>
            <Button size="xs" variant="muted" onClick={() => setConfirm(false)}>
              Manter
            </Button>
          </>
        ) : (
          <Button size="xs" variant="subtleDestructive" onClick={() => setConfirm(true)}>
            Apagar
          </Button>
        )}
      </div>
    </li>
  );
}

export default function ChannelsPage() {
  const { data: channels = [], isLoading, error } = useChannels();
  const [editing, setEditing] = useState<Channel | "new" | null>(null);

  return (
    <div className="flex min-h-screen flex-col">
      <header className="border-border bg-background sticky top-0 z-10 flex h-11 flex-none items-center justify-between border-b px-6">
        <h1 className="text-foreground text-sm font-medium">Canais</h1>
        {editing === null && (
          <Button size="sm" variant="accent" onClick={() => setEditing("new")}>
            <Plus aria-hidden />
            Novo canal
          </Button>
        )}
      </header>
      <main className="mx-auto flex w-full max-w-4xl flex-col gap-4 px-6 py-6">
        <p className="text-muted-foreground text-[13px]">
          Um canal liga um agente, time ou workflow a um número de WhatsApp, a um app de Slack ou ao
          chat de um site. No WhatsApp e no Slack, cadastre no provedor o endereço do webhook
          mostrado aqui; a credencial fica cifrada e não volta para a tela. No site, cole o trecho
          mostrado aqui. Só owners veem esta página.
        </p>
        {editing !== null && (
          <ChannelForm
            key={editing === "new" ? "new" : editing.id}
            channel={editing === "new" ? null : editing}
            onDone={() => setEditing(null)}
          />
        )}
        {isLoading && <p className="text-muted-foreground text-[13px]">Carregando…</p>}
        {error && <p className="text-destructive text-[13px]">{error.message}</p>}
        {!isLoading && !error && channels.length === 0 && editing === null && (
          <p className="text-muted-foreground text-[13px]">Nenhum canal ainda.</p>
        )}
        {channels.length > 0 && (
          <ul aria-label="Canais">
            {channels.map((channel) => (
              <ChannelRow key={channel.id} channel={channel} onEdit={() => setEditing(channel)} />
            ))}
          </ul>
        )}
      </main>
    </div>
  );
}
