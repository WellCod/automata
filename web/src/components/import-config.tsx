"use client";

import { Dialog } from "@base-ui/react/dialog";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Upload } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import client from "@/lib/api/client";
import { apiErrorMessage } from "@/lib/api/errors";
import type { components } from "@/lib/api/schema.d.ts";

type ConfigPackage = components["schemas"]["ConfigPackage"];
type ImportResult = components["schemas"]["ImportResult"];

const KINDS = {
  agent: { label: "agente", path: "/agents" },
  team: { label: "time", path: "/times" },
  workflow: { label: "workflow", path: "/workflows" },
} as const;

async function readPackage(file: File): Promise<ConfigPackage> {
  try {
    // o formato é conferido pela API; aqui basta ser JSON
    return JSON.parse(await file.text()) as ConfigPackage;
  } catch {
    throw new Error("O arquivo não é um JSON exportado pelo Automata.");
  }
}

function Preview({ result }: { result: ImportResult }) {
  return (
    <div className="flex flex-col gap-3">
      {result.configs.length > 0 && (
        <ul aria-label="O que entra" className="flex flex-col gap-1">
          {result.configs.map((config, index) => (
            <li key={`${config.name}-${index}`} className="wrap-anywhere">
              <strong className="font-medium">{config.name}</strong>
              <span className="text-muted-foreground">
                {" "}
                · {KINDS[config.kind].label},{" "}
                {config.created ? "entra como rascunho" : "já existe aqui e será usado"}
              </span>
            </li>
          ))}
        </ul>
      )}
      {result.warnings.length > 0 && (
        <ul
          aria-label="Avisos"
          className="list-disc space-y-1 pl-4 text-amber-700 dark:text-amber-300"
        >
          {result.warnings.map((warning) => (
            <li key={warning} className="wrap-anywhere">
              {warning}
            </li>
          ))}
        </ul>
      )}
      {(result.errors ?? []).map((error) => (
        <p key={error} role="alert" className="text-destructive wrap-anywhere">
          {error}
        </p>
      ))}
    </div>
  );
}

export function ImportConfig() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);

  const preview = useMutation({
    mutationFn: async (file: File) => {
      const configPackage = await readPackage(file);
      const result = await client.POST("/api/v1/configs/import/preview", { body: configPackage });
      if (result.error)
        throw new Error(apiErrorMessage(result.error, "O arquivo não pôde ser lido."));
      return { configPackage, result: result.data! };
    },
  });
  const importConfig = useMutation({
    mutationFn: async (configPackage: ConfigPackage) => {
      const result = await client.POST("/api/v1/configs/import", { body: configPackage });
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao importar"));
      return result.data!;
    },
    onSuccess: ({ configs }) => {
      setOpen(false);
      void queryClient.invalidateQueries({ queryKey: ["configs"] });
      toast.success("Importado como rascunho");
      // o config do arquivo é o último: os que ele cita entram antes
      const imported = configs.at(-1);
      if (imported?.id) router.push(`${KINDS[imported.kind].path}/${imported.id}`);
    },
  });
  const ready = preview.data && !preview.data.result.errors?.length ? preview.data : undefined;
  const error = preview.error ?? importConfig.error;

  return (
    <Dialog.Root
      open={open}
      onOpenChange={(next, event) => {
        if (importConfig.isPending) {
          event.cancel();
          return;
        }
        preview.reset();
        importConfig.reset();
        setOpen(next);
      }}
    >
      <Dialog.Trigger render={<Button variant="muted" className="h-10" />}>
        <Upload aria-hidden />
        Importar
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Backdrop className="fixed inset-0 z-50 bg-black/50" />
        <Dialog.Popup className="border-border bg-card text-foreground fixed top-1/2 left-1/2 z-50 flex max-h-[calc(100dvh-2rem)] w-[min(34rem,calc(100vw-2rem))] -translate-x-1/2 -translate-y-1/2 flex-col gap-4 overflow-y-auto rounded-lg border p-5 text-sm">
          <Dialog.Title className="text-base font-semibold">Importar configuração</Dialog.Title>
          <Dialog.Description className="text-muted-foreground">
            Use um arquivo exportado de outra instância. Nada é publicado: tudo entra como rascunho.
          </Dialog.Description>
          <label className="flex flex-col gap-1">
            Arquivo
            <input
              type="file"
              accept=".json,application/json"
              disabled={preview.isPending || importConfig.isPending}
              onChange={(event) => {
                importConfig.reset();
                const file = event.target.files?.[0];
                if (file) preview.mutate(file);
                else preview.reset();
              }}
              className="border-border bg-input focus-visible:ring-ring rounded-md border p-2 text-sm outline-none focus-visible:ring-2"
            />
          </label>
          {preview.isPending && <p role="status">Conferindo o arquivo…</p>}
          {preview.data && <Preview result={preview.data.result} />}
          {error && (
            <p role="alert" className="text-destructive wrap-anywhere">
              {error.message}
            </p>
          )}
          <div className="flex justify-end gap-2">
            <Dialog.Close render={<Button variant="muted" disabled={importConfig.isPending} />}>
              Cancelar
            </Dialog.Close>
            <Button
              variant="strong"
              disabled={!ready || importConfig.isPending}
              onClick={() => ready && importConfig.mutate(ready.configPackage)}
            >
              {importConfig.isPending ? "Importando…" : "Importar como rascunho"}
            </Button>
          </div>
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
