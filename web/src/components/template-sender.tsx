"use client";

import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import {
  type MessageTemplate,
  useConversationActionPending,
  useMessageTemplates,
  useSendTemplate,
} from "@/lib/api/channels";

const fieldCls =
  "border-border text-foreground focus:border-accent w-full rounded border bg-[var(--input)] px-3 py-1.5 text-[13px] focus:outline-none";
const labelCls = "text-foreground flex flex-col gap-1 text-[12px] font-medium";

// o mesmo modelo existe em vários idiomas: só o par identifica
function templateKey(template: MessageTemplate): string {
  return `${template.language}/${template.name}`;
}

/** Texto do componente com as variáveis já preenchidas; as vazias continuam à vista. */
function preview(text: string, part: "header" | "body", values: Record<string, string>): string {
  return text.replace(
    /\{\{\s*([^{}]*?)\s*\}\}/g,
    (placeholder: string, name: string) => values[`${part}:${name}`]?.trim() || placeholder,
  );
}

/** Envio de um modelo aprovado, no lugar da caixa de texto fora da janela de 24 h (ADR-0061). */
export function TemplateSender({ conversationId }: { conversationId: string }) {
  const { data, isLoading, error, refetch } = useMessageTemplates(conversationId);
  const send = useSendTemplate(conversationId);
  const sending = useConversationActionPending(conversationId);
  const [selectedKey, setSelectedKey] = useState("");
  const [values, setValues] = useState<Record<string, string>>({});
  // a API manda uma vez por id: repetir o clique ou tentar depois de uma falha usa o mesmo
  const [requestId, setRequestId] = useState(() => crypto.randomUUID());

  const templates = data?.templates ?? [];
  const selected = templates.find((template) => templateKey(template) === selectedKey);
  const missing = selected?.variables.some((variable) => !values[variable.key]?.trim());

  // conteúdo novo é outro envio
  function choose(key: string) {
    setSelectedKey(key);
    setValues({});
    setRequestId(crypto.randomUUID());
  }

  function fill(key: string, value: string) {
    setValues((current) => ({ ...current, [key]: value }));
    setRequestId(crypto.randomUUID());
  }

  async function submit(template: MessageTemplate) {
    try {
      await send.mutateAsync({
        request_id: requestId,
        name: template.name,
        language: template.language,
        values: Object.fromEntries(
          template.variables.map((variable) => [variable.key, values[variable.key] ?? ""]),
        ),
      });
      toast.success("Modelo enviado");
      choose("");
    } catch (sendError) {
      toast.error(sendError instanceof Error ? sendError.message : "Falha ao enviar o modelo");
    }
  }

  if (isLoading) {
    return <p className="text-muted-foreground text-[13px]">Lendo os modelos da Meta…</p>;
  }
  if (error) {
    return (
      <div className="flex flex-col items-start gap-2">
        <p role="alert" className="text-destructive text-[13px]">
          {error.message}
        </p>
        <Button size="sm" onClick={() => void refetch()}>
          Tentar de novo
        </Button>
      </div>
    );
  }
  if (templates.length === 0) {
    return (
      <p className="text-muted-foreground text-[13px]">
        A conta não tem modelo aprovado. Crie um no Gerenciador do WhatsApp e espere a aprovação da
        Meta.
      </p>
    );
  }

  return (
    <form
      aria-label="Enviar modelo"
      className="flex flex-col gap-3"
      onSubmit={(event) => {
        event.preventDefault();
        if (selected && !selected.unsupported && !missing && !sending) void submit(selected);
      }}
    >
      <label className={labelCls}>
        Modelo de mensagem
        <select
          className={fieldCls}
          value={selectedKey}
          disabled={sending}
          onChange={(event) => choose(event.target.value)}
        >
          <option value="">Escolha um modelo aprovado</option>
          {templates.map((template) => (
            <option
              key={templateKey(template)}
              value={templateKey(template)}
              disabled={template.unsupported !== null}
            >
              {template.name} ({template.language})
              {template.unsupported ? ` · não suportado: ${template.unsupported}` : ""}
            </option>
          ))}
        </select>
      </label>
      {data?.truncated && (
        <p className="text-muted-foreground text-[12px]">
          A conta tem mais modelos do que os {templates.length} mostrados aqui.
        </p>
      )}
      {selected && (
        <>
          {selected.variables.map((variable) => (
            <label key={variable.key} className={labelCls}>
              {variable.part === "header" ? "Título" : "Texto"}: variável {variable.name}
              <input
                className={fieldCls}
                value={values[variable.key] ?? ""}
                maxLength={1024}
                required
                disabled={sending}
                placeholder={variable.example ? `Ex.: ${variable.example}` : undefined}
                onChange={(event) => fill(variable.key, event.target.value)}
              />
            </label>
          ))}
          <div
            role="group"
            aria-label="Prévia"
            className="bg-accent/10 text-foreground flex flex-col gap-1 rounded px-3 py-2 text-[13px] break-words whitespace-pre-wrap"
          >
            {selected.header && (
              <strong className="font-medium">{preview(selected.header, "header", values)}</strong>
            )}
            <span>{preview(selected.body, "body", values)}</span>
            {selected.footer && (
              <span className="text-muted-foreground text-[12px]">{selected.footer}</span>
            )}
            {selected.buttons.length > 0 && (
              <span className="text-muted-foreground text-[12px]">
                Botões: {selected.buttons.join(" · ")}
              </span>
            )}
          </div>
        </>
      )}
      <Button
        size="sm"
        variant="accent"
        type="submit"
        className="self-end"
        disabled={!selected || missing || sending}
      >
        {sending ? "Enviando…" : "Enviar modelo"}
      </Button>
    </form>
  );
}
