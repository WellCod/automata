"use client";

import { ChevronDown } from "lucide-react";
import type { UseFormRegisterReturn } from "react-hook-form";
import { Field, FieldDescription, FieldLabel } from "@/components/ui/field";

type Instructions = {
  persona: string;
  situation: string;
  tone: string;
  objective: string;
  guardrails: string;
};

type InstructionKey = keyof Instructions;

const FIELDS: Record<InstructionKey, { label: string; help: string; example: string }> = {
  objective: {
    label: "Objetivo",
    help: "Explique o que o agente deve fazer e o que precisa entregar na resposta.",
    example:
      "Ajude clientes a acompanhar pedidos. Peça o número do pedido e informe o próximo passo.",
  },
  persona: {
    label: "Persona",
    help: "Defina quem o agente representa e quem ele atende.",
    example: "Você é um atendente da loja e ajuda clientes que já fizeram uma compra.",
  },
  situation: {
    label: "Contexto",
    help: "Inclua os fatos que o agente precisa conhecer para responder.",
    example:
      "O atendimento acontece no WhatsApp. O cliente pode chegar com ou sem o número do pedido.",
  },
  tone: {
    label: "Tom de voz",
    help: "Diga como o agente deve falar com quem usa o atendimento.",
    example: "Use português do Brasil, frases curtas e evite termos técnicos.",
  },
  guardrails: {
    label: "Limites nas instruções",
    help: "Indique o que o agente deve evitar e quando deve encaminhar para uma pessoa.",
    example: "Não peça senha. Encaminhe pedidos de reembolso para a equipe responsável.",
  },
};

const EXTRA_FIELDS = ["situation", "tone", "guardrails"] as const;
const PREVIEW_ORDER = ["persona", "situation", "tone", "objective", "guardrails"] as const;

type Props = {
  instructions: Instructions;
  registerField: (key: InstructionKey) => UseFormRegisterReturn;
  readOnly?: boolean;
};

export function AgentPromptEditor({ instructions, registerField, readOnly }: Props) {
  function instructionField(key: InstructionKey, rows: number) {
    const field = FIELDS[key];
    const id = "instructions-" + key;
    return (
      <Field key={key} className="gap-1.5">
        <FieldLabel htmlFor={id}>{field.label}</FieldLabel>
        <FieldDescription id={id + "-help"} className="m-0 text-xs">
          {field.help}
        </FieldDescription>
        <textarea
          {...registerField(key)}
          id={id}
          aria-describedby={id + "-help"}
          readOnly={readOnly}
          placeholder={field.example}
          rows={rows}
          className="border-border bg-input text-foreground placeholder:text-muted-foreground/80 focus-visible:ring-ring min-h-20 w-full resize-y rounded-md border px-3 py-2 text-sm leading-relaxed outline-none focus-visible:ring-2"
        />
      </Field>
    );
  }

  const preview = PREVIEW_ORDER.map((key) => instructions[key])
    .filter(Boolean)
    .join("\n\n");
  const hasExtra = EXTRA_FIELDS.some((key) => instructions[key].trim());

  return (
    <div className="flex flex-col gap-5">
      {instructionField("objective", 5)}
      {instructionField("persona", 3)}
      <details open={hasExtra || undefined} className="group border-border rounded-md border">
        <summary className="hover:bg-muted/45 flex cursor-pointer list-none items-center justify-between gap-3 rounded-md px-4 py-3 text-sm font-medium [&::-webkit-details-marker]:hidden">
          <span>Contexto, tom de voz e limites</span>
          <ChevronDown
            className="text-muted-foreground size-4 shrink-0 transition-transform group-open:rotate-180"
            aria-hidden
          />
        </summary>
        <div className="border-border flex flex-col gap-5 border-t px-4 py-4">
          {EXTRA_FIELDS.map((key) => instructionField(key, 3))}
        </div>
      </details>

      <details className="group border-border rounded-md border">
        <summary className="hover:bg-muted/45 flex cursor-pointer list-none items-center justify-between gap-3 rounded-md px-4 py-3 text-sm font-medium [&::-webkit-details-marker]:hidden">
          <span>Prévia das instruções</span>
          <ChevronDown
            className="text-muted-foreground size-4 shrink-0 transition-transform group-open:rotate-180"
            aria-hidden
          />
        </summary>
        <div className="border-border border-t px-4 py-3">
          <p className="text-muted-foreground mb-2 text-xs">
            Texto dos campos de prompt. O Automata acrescenta instruções das bases e ferramentas
            vinculadas.
          </p>
          {preview ? (
            <pre className="text-foreground bg-input rounded-md px-3 py-2 font-mono text-xs leading-relaxed wrap-break-word whitespace-pre-wrap">
              {preview}
            </pre>
          ) : (
            <p className="text-muted-foreground text-sm">Preencha um campo para ver a prévia.</p>
          )}
        </div>
      </details>
    </div>
  );
}
