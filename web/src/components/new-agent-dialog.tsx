"use client";

import { Dialog } from "@base-ui/react/dialog";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Plus } from "lucide-react";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Field, FieldLabel } from "@/components/ui/field";
import client from "@/lib/api/client";
import { apiErrorMessage } from "@/lib/api/errors";

const inputClass =
  "border-border bg-input text-foreground placeholder:text-muted-foreground focus-visible:ring-ring h-10 w-full rounded-md border px-3 text-sm outline-none focus-visible:ring-2";

export function NewAgentDialog() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const nameInput = useRef<HTMLInputElement>(null);

  const create = useMutation({
    mutationFn: async ({ name, description }: { name: string; description: string }) => {
      const result = await client.POST("/api/v1/configs", {
        body: { name, description: description || name, kind: "agent" },
      });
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
            className="border-border bg-card text-foreground max-h-[calc(100dvh-1.5rem)] w-full max-w-lg min-w-0 overflow-y-auto overscroll-contain rounded-lg border shadow-xl outline-none sm:max-h-[calc(100dvh-3rem)]"
          >
            <header className="border-border border-b px-4 py-4 sm:px-6">
              <Dialog.Title className="text-lg font-semibold">Novo agente</Dialog.Title>
              <Dialog.Description className="text-muted-foreground mt-1 text-sm">
                Dê um nome ao agente. Em seguida, escolha o modelo e escreva o prompt no editor.
              </Dialog.Description>
            </header>
            <form
              method="post"
              onSubmit={(event) => {
                event.preventDefault();
                if (name.trim() && !create.isPending) {
                  create.mutate({ name: name.trim(), description: description.trim() });
                }
              }}
            >
              <div className="space-y-4 px-4 py-5 sm:px-6">
                <Field className="gap-1.5">
                  <FieldLabel htmlFor="new-agent-name">Nome do agente</FieldLabel>
                  <input
                    id="new-agent-name"
                    ref={nameInput}
                    required
                    readOnly={create.isPending}
                    value={name}
                    onChange={(event) => setName(event.target.value)}
                    placeholder="Ex. Atendimento ao cliente"
                    className={inputClass}
                  />
                </Field>
                <Field className="gap-1.5">
                  <FieldLabel htmlFor="new-agent-description">
                    Descrição <span className="text-muted-foreground font-normal">(opcional)</span>
                  </FieldLabel>
                  <input
                    id="new-agent-description"
                    readOnly={create.isPending}
                    value={description}
                    onChange={(event) => setDescription(event.target.value)}
                    placeholder="Ex. Acompanha entregas e orienta sobre trocas"
                    className={inputClass}
                  />
                </Field>
                {create.isError && (
                  <p className="text-destructive text-sm" role="alert">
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
                  disabled={create.isPending || !name.trim()}
                  variant="strong"
                  className="h-10"
                >
                  {create.isPending ? "Criando…" : "Continuar para configuração"}
                  <ArrowRight aria-hidden />
                </Button>
              </footer>
            </form>
          </Dialog.Popup>
        </Dialog.Viewport>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
