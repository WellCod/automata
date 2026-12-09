"use client";

import { Dialog } from "@base-ui/react/dialog";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ChevronDown, Plus, Save } from "lucide-react";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { ModelSelector } from "@/components/model-selector";
import { Button } from "@/components/ui/button";
import { Field, FieldLabel } from "@/components/ui/field";
import client from "@/lib/api/client";
import { apiErrorMessage } from "@/lib/api/errors";
import type { components } from "@/lib/api/schema.d.ts";

const inputClass =
  "border-border bg-input text-foreground placeholder:text-muted-foreground focus-visible:ring-ring w-full rounded-md border px-3 text-sm outline-none focus-visible:ring-2";

const EMPTY_INSTRUCTIONS = { persona: "", objective: "" };
const PROMPT_FIELDS = [
  { key: "persona", label: "Persona", example: "Você atende clientes de uma loja virtual." },
  { key: "objective", label: "Objetivo", example: "Informe prazos de entrega e ajude com trocas." },
] as const;

export function NewAgentDialog() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [modelId, setModelId] = useState("");
  const [instructions, setInstructions] = useState(EMPTY_INSTRUCTIONS);
  const nameInput = useRef<HTMLInputElement>(null);
  const promptPreview = PROMPT_FIELDS.map(({ key }) => instructions[key])
    .filter(Boolean)
    .join("\n\n");

  const create = useMutation({
    mutationFn: async (body: components["schemas"]["CreateConfigInput"]) => {
      const result = await client.POST("/api/v1/configs", { body });
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao criar agente"));
      return result.data!;
    },
    onSuccess: (data) => {
      setOpen(false);
      void queryClient.invalidateQueries({ queryKey: ["configs"] });
      router.push("/agents/" + data.id);
    },
  });

  return (
    <Dialog.Root
      open={open}
      onOpenChange={(next, event) => {
        if (!next && create.isPending) {
          event.cancel();
          return;
        }
        if (next) {
          setName("");
          setDescription("");
          setModelId("");
          setInstructions(EMPTY_INSTRUCTIONS);
          create.reset();
        }
        setOpen(next);
      }}
    >
      <Dialog.Trigger
        render={<Button variant="strong" className="col-start-2 row-start-1 h-10 xl:col-start-3" />}
      >
        <Plus aria-hidden />
        Novo agente
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Backdrop className="fixed inset-0 z-40 bg-black/55" />
        <Dialog.Viewport className="fixed inset-0 z-50 grid place-items-center p-3 sm:p-6">
          <Dialog.Popup
            initialFocus={nameInput}
            className="border-border bg-card text-foreground flex max-h-[calc(100dvh-1.5rem)] w-full max-w-2xl min-w-0 flex-col overflow-hidden rounded-lg border shadow-xl outline-none sm:max-h-[calc(100dvh-3rem)]"
          >
            <header className="border-border border-b px-4 py-4 sm:px-6">
              <Dialog.Title className="text-lg font-semibold">Novo agente</Dialog.Title>
              <Dialog.Description className="text-muted-foreground mt-1 text-sm">
                Escolha o modelo e prepare o primeiro rascunho do agente.
              </Dialog.Description>
            </header>
            <form
              method="post"
              className="flex min-h-0 flex-col"
              onSubmit={(event) => {
                event.preventDefault();
                if (name.trim() && modelId && !create.isPending) {
                  create.mutate({
                    name: name.trim(),
                    description: description.trim() || name.trim(),
                    kind: "agent",
                    initial_draft: { model_id: modelId, ...instructions },
                  });
                }
              }}
            >
              <div className="min-h-0 overflow-y-auto overscroll-contain px-4 py-5 sm:px-6">
                <fieldset disabled={create.isPending} className="grid min-w-0 gap-4 sm:grid-cols-2">
                  <Field className="gap-1.5">
                    <FieldLabel htmlFor="new-agent-name">Nome do agente</FieldLabel>
                    <input
                      id="new-agent-name"
                      ref={nameInput}
                      required
                      value={name}
                      onChange={(event) => setName(event.target.value)}
                      placeholder="Ex. Atendimento ao cliente"
                      className={inputClass + " h-10"}
                    />
                  </Field>
                  <ModelSelector value={modelId} onChange={setModelId} showCapabilities={false} />
                  <Field className="gap-1.5 sm:col-span-2">
                    <FieldLabel htmlFor="new-agent-description">
                      Descrição{" "}
                      <span className="text-muted-foreground font-normal">(opcional)</span>
                    </FieldLabel>
                    <input
                      id="new-agent-description"
                      value={description}
                      onChange={(event) => setDescription(event.target.value)}
                      placeholder="Ex. Acompanha entregas e orienta sobre trocas"
                      className={inputClass + " h-10"}
                    />
                  </Field>
                  {PROMPT_FIELDS.map(({ key, label, example }) => (
                    <Field key={key} className="gap-1.5">
                      <FieldLabel htmlFor={"new-agent-" + key}>
                        {label}{" "}
                        <span className="text-muted-foreground font-normal">(opcional)</span>
                      </FieldLabel>
                      <textarea
                        id={"new-agent-" + key}
                        value={instructions[key]}
                        onChange={(event) =>
                          setInstructions({ ...instructions, [key]: event.target.value })
                        }
                        placeholder={example}
                        rows={4}
                        className={inputClass + " min-h-24 resize-y py-2"}
                      />
                    </Field>
                  ))}
                </fieldset>
                <details className="group border-border mt-4 rounded-md border">
                  <summary className="hover:bg-muted/45 focus-visible:ring-ring flex cursor-pointer list-none items-center justify-between gap-2 rounded-md px-3 py-2.5 text-sm font-medium outline-none focus-visible:ring-2 [&::-webkit-details-marker]:hidden">
                    Prévia do prompt
                    <ChevronDown
                      className="text-muted-foreground size-4 shrink-0 group-open:rotate-180"
                      aria-hidden
                    />
                  </summary>
                  <div className="border-border border-t px-3 py-2.5">
                    {promptPreview.trim() ? (
                      <pre className="text-foreground text-sm leading-relaxed wrap-anywhere whitespace-pre-wrap">
                        {promptPreview}
                      </pre>
                    ) : (
                      <p className="text-muted-foreground text-sm">
                        Preencha a persona ou o objetivo para ver a prévia.
                      </p>
                    )}
                  </div>
                </details>
                {create.isError && (
                  <p className="text-destructive mt-3 text-sm" role="alert">
                    {create.error.message}
                  </p>
                )}
              </div>
              <footer className="border-border flex flex-wrap justify-end gap-2 border-t px-4 py-3 sm:px-6">
                <Dialog.Close
                  render={<Button variant="muted" className="h-10" disabled={create.isPending} />}
                >
                  Cancelar
                </Dialog.Close>
                <Button
                  type="submit"
                  disabled={create.isPending || !name.trim() || !modelId}
                  variant="strong"
                  className="h-10"
                >
                  <Save aria-hidden />
                  {create.isPending ? "Salvando…" : "Salvar rascunho"}
                </Button>
              </footer>
            </form>
          </Dialog.Popup>
        </Dialog.Viewport>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
