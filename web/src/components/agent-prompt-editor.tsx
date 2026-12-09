"use client";

import { AlignLeft, Eye, MessageSquare, Shield, Target, UserRound } from "lucide-react";
import type { UseFormRegisterReturn } from "react-hook-form";
import { Field, FieldDescription, FieldLabel } from "@/components/ui/field";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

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

const PROMPT_TABS = [
  { key: "persona", label: "Persona", icon: UserRound },
  { key: "situation", label: "Contexto", icon: AlignLeft },
  { key: "tone", label: "Tom de voz", icon: MessageSquare },
  { key: "objective", label: "Objetivo", icon: Target },
  { key: "guardrails", label: "Limites", icon: Shield },
] as const;

type Props = {
  instructions: Instructions;
  registerField: (key: InstructionKey) => UseFormRegisterReturn;
  readOnly?: boolean;
};

export function AgentPromptEditor({ instructions, registerField, readOnly }: Props) {
  const preview = PROMPT_TABS.map(({ key }) => instructions[key])
    .filter(Boolean)
    .join("\n\n");

  return (
    <Tabs defaultValue="persona" className="min-w-0">
      <TabsList aria-label="Campos do prompt" className="flex-wrap gap-x-4 gap-y-0.5">
        {PROMPT_TABS.map(({ key, label, icon: Icon }) => (
          <TabsTrigger
            key={key}
            value={key}
            className="focus-visible:ring-ring focus-visible:ring-2"
          >
            <Icon aria-hidden />
            {label}
          </TabsTrigger>
        ))}
        <TabsTrigger value="preview" className="focus-visible:ring-ring focus-visible:ring-2">
          <Eye aria-hidden />
          Prévia
        </TabsTrigger>
      </TabsList>
      {PROMPT_TABS.map(({ key }) => {
        const field = FIELDS[key];
        const id = "instructions-" + key;
        return (
          <TabsContent key={key} value={key} keepMounted className="pt-4">
            <Field className="gap-1.5">
              <FieldLabel htmlFor={id}>{field.label}</FieldLabel>
              <FieldDescription id={id + "-help"} className="m-0 text-sm">
                {field.help}
              </FieldDescription>
              <textarea
                {...registerField(key)}
                id={id}
                aria-describedby={id + "-help"}
                readOnly={readOnly}
                placeholder={field.example}
                rows={6}
                className="border-border bg-input text-foreground placeholder:text-muted-foreground focus-visible:ring-ring min-h-32 w-full resize-y rounded-md border px-3 py-2 text-sm leading-relaxed outline-none focus-visible:ring-2"
              />
            </Field>
          </TabsContent>
        );
      })}
      <TabsContent value="preview" className="space-y-2 pt-4">
        <p className="text-muted-foreground text-sm">
          O Automata acrescenta instruções das bases e ferramentas vinculadas durante a execução.
        </p>
        {preview ? (
          <pre className="text-foreground bg-input border-border rounded-md border px-3 py-2 font-mono text-sm leading-relaxed wrap-break-word whitespace-pre-wrap">
            {preview}
          </pre>
        ) : (
          <p className="text-muted-foreground text-sm">Preencha um campo para ver a prévia.</p>
        )}
      </TabsContent>
    </Tabs>
  );
}
