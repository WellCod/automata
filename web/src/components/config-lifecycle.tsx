"use client";

import { Dialog } from "@base-ui/react/dialog";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Archive, ArchiveRestore, Copy, Download } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";
import { Button, buttonVariants } from "@/components/ui/button";
import { useArchiveConfig, useUnarchiveConfig } from "@/lib/api/config-lifecycle";
import client from "@/lib/api/client";
import { apiErrorMessage } from "@/lib/api/errors";
import { useCan } from "@/lib/api/users";
import type { ConfigDetail } from "@/lib/use-config-editor";

/** Duplicar, exportar e arquivar, com os avisos de arquivado e de rascunho mudado por outra pessoa. */
export function ConfigLifecycle({
  config,
  basePath,
  canWrite,
  conflict,
}: {
  config: ConfigDetail;
  basePath: string;
  canWrite: boolean;
  /** presente quando salvar foi recusado: descarta a edição e carrega o que a outra pessoa salvou */
  conflict?: () => Promise<void>;
}) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const canPublish = useCan("configs:publish");
  const [confirmingArchive, setConfirmingArchive] = useState(false);
  const archive = useArchiveConfig();
  const unarchive = useUnarchiveConfig();

  const duplicate = useMutation({
    mutationFn: async () => {
      const result = await client.POST("/api/v1/configs/{config_id}/duplicate", {
        params: { path: { config_id: config.id } },
      });
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao duplicar"));
      return result.data!;
    },
    onSuccess: (copy) => {
      void queryClient.invalidateQueries({ queryKey: ["configs"] });
      toast.success("Cópia criada como rascunho");
      router.push(`${basePath}/${copy.id}`);
    },
    onError: (error) => toast.error(error.message),
  });

  if (!canWrite && !canPublish && !config.archived_at) return null;
  const hasContent = Boolean(config.current_version || config.draft_version);

  return (
    <div className="border-border flex flex-col gap-2 border-b px-4 py-2 md:px-6">
      {conflict && (
        <div role="alert" className="flex flex-wrap items-center gap-2 text-sm">
          <p className="text-destructive">
            Seu texto continua na tela, mas não foi salvo. Copie o que precisar antes de recarregar.
          </p>
          <Button size="sm" onClick={() => void conflict()}>
            Descartar e recarregar
          </Button>
        </div>
      )}
      {config.archived_at && (
        <p role="status" className="text-sm text-amber-700 dark:text-amber-300">
          Arquivado em {new Date(config.archived_at).toLocaleDateString("pt-BR")}. Não responde nem
          aceita mudança até voltar a circular.
        </p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        {canWrite && (
          <Button
            size="sm"
            variant="muted"
            disabled={duplicate.isPending}
            onClick={() => duplicate.mutate()}
          >
            <Copy aria-hidden />
            {duplicate.isPending ? "Duplicando…" : "Duplicar"}
          </Button>
        )}
        {canWrite && hasContent && (
          <a
            href={`/api/api/v1/configs/${config.id}/export`}
            download
            title="O arquivo leva as instruções, sem segredos, sem o conteúdo das bases e sem os casos da suíte, que saem em CSV na aba Testes"
            className={buttonVariants({ size: "sm", variant: "muted" })}
          >
            <Download aria-hidden />
            Exportar
          </a>
        )}
        {canPublish &&
          (config.archived_at ? (
            <Button
              size="sm"
              disabled={unarchive.isPending}
              onClick={() => unarchive.mutate(config.id)}
            >
              <ArchiveRestore aria-hidden />
              Desarquivar
            </Button>
          ) : (
            <Dialog.Root
              open={confirmingArchive}
              onOpenChange={(open, event) => {
                if (archive.isPending) {
                  event.cancel();
                  return;
                }
                archive.reset();
                setConfirmingArchive(open);
              }}
            >
              <Dialog.Trigger render={<Button size="sm" variant="muted" />}>
                <Archive aria-hidden />
                Arquivar
              </Dialog.Trigger>
              <Dialog.Portal>
                <Dialog.Backdrop className="fixed inset-0 z-50 bg-black/50" />
                <Dialog.Popup className="border-border bg-card text-foreground fixed top-1/2 left-1/2 z-50 flex w-[min(28rem,calc(100vw-2rem))] -translate-x-1/2 -translate-y-1/2 flex-col gap-3 rounded-lg border p-5 text-sm">
                  <Dialog.Title className="text-base font-semibold">
                    Arquivar {config.name}?
                  </Dialog.Title>
                  <Dialog.Description className="text-muted-foreground">
                    Ele para de responder, sai das listas e deixa de contar no plano. O histórico
                    fica, e dá para desarquivar depois.
                  </Dialog.Description>
                  {archive.error && (
                    <p role="alert" className="text-destructive wrap-anywhere">
                      {archive.error.message}
                    </p>
                  )}
                  <div className="flex justify-end gap-2">
                    <Dialog.Close render={<Button variant="muted" disabled={archive.isPending} />}>
                      Cancelar
                    </Dialog.Close>
                    <Button
                      variant="strong"
                      disabled={archive.isPending}
                      onClick={() =>
                        archive.mutate(config.id, { onSuccess: () => setConfirmingArchive(false) })
                      }
                    >
                      {archive.isPending ? "Arquivando…" : "Arquivar"}
                    </Button>
                  </div>
                </Dialog.Popup>
              </Dialog.Portal>
            </Dialog.Root>
          ))}
      </div>
    </div>
  );
}
