"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import type { FieldValues, Path, PathValue, UseFormReturn } from "react-hook-form";
import { toast } from "sonner";
import client from "@/lib/api/client";
import { apiErrorMessage } from "@/lib/api/errors";
import type { components } from "@/lib/api/schema.d.ts";
import { useUnsavedChangesWarning } from "@/lib/use-unsaved-changes";

export type ConfigDetail = components["schemas"]["AgentConfigDetail"];
export type ConfigPayload = components["schemas"]["ConfigPayload"];

/** Outra pessoa salvou depois da versão que está na tela; o texto digitado continua nela. */
export class DraftConflictError extends Error {}

const shownVersionId = (detail: ConfigDetail) =>
  detail.draft_version?.id ?? detail.current_version?.id ?? null;

interface Options<FormValues extends FieldValues> {
  configId: string;
  form: UseFormReturn<FormValues>;
  /** Valores do formulário a partir do que o servidor tem. */
  toFormValues: (detail: ConfigDetail) => FormValues;
  /**
   * Payload do rascunho. `savedPayload` serve para repassar o que a tela não edita.
   * Pode lançar erro para recusar antes de chamar a API.
   */
  toPayload: (values: FormValues, savedPayload: ConfigDetail["payload"]) => ConfigPayload;
  onSaved?: () => void;
}

/**
 * Carga, rascunho e salvamento comuns aos editores de agente, time e workflow.
 *
 * O config é recarregado por muita coisa que não é o formulário: publicar, reverter, canário,
 * foco na janela. A recarga só entra no formulário quando não há alteração pendente.
 */
export function useConfigEditor<FormValues extends FieldValues & { name: string }>({
  configId,
  form,
  toFormValues,
  toPayload,
  onSaved,
}: Options<FormValues>) {
  const queryClient = useQueryClient();
  const { data, isPending, refetch } = useQuery({
    queryKey: ["config", configId],
    queryFn: async () => {
      const result = await client.GET("/api/v1/configs/{config_id}", {
        params: { path: { config_id: configId } },
      });
      if (result.error) throw new Error("Falha ao carregar a configuração");
      return result.data!;
    },
  });

  const isDirty = form.formState.isDirty;
  useUnsavedChangesWarning(isDirty);

  // Última resposta já posta no formulário (ou substituída por um salvamento). Com ela, desfazer
  // a edição à mão traz o que chegou enquanto havia alteração pendente.
  const appliedDetail = useRef<ConfigDetail | undefined>(undefined);
  // versão que está no formulário. Não sai de `data`: ele se atualiza com o formulário em edição
  // e esconderia que outra pessoa salvou no meio
  const baseVersionId = useRef<string | null>(null);
  const { reset } = form;
  useEffect(() => {
    if (!data || isDirty || appliedDetail.current === data) return;
    appliedDetail.current = data;
    baseVersionId.current = shownVersionId(data);
    reset(toFormValues(data));
  }, [data, isDirty, reset, toFormValues]);

  // salvar grava o rascunho; publicar é outra ação, na aba de versões
  const save = useMutation({
    mutationFn: async (values: FormValues) => {
      const result = await client.PUT("/api/v1/configs/{config_id}/draft", {
        params: { path: { config_id: configId } },
        body: {
          name: values.name,
          description: values.description,
          payload: toPayload(values, data?.payload ?? null),
          base_version_id: baseVersionId.current,
        },
      });
      if (result.response?.status === 409)
        throw new DraftConflictError(
          apiErrorMessage(result.error, "O rascunho mudou depois que você o abriu."),
        );
      // a validação das seções avançadas é da API: a mensagem dela diz o que corrigir (UX-04)
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao salvar rascunho"));
      return result.data!;
    },
    // o que estava na tela no envio: `values` já passou pelo zod e pode diferir (trim)
    onMutate: () => JSON.stringify(form.getValues()),
    onSuccess: (version, values, submittedSnapshot) => {
      // o que está em cache é anterior ao salvamento: não pode voltar ao formulário
      baseVersionId.current = version.id;
      appliedDetail.current = queryClient.getQueryData(["config", configId]);
      if (JSON.stringify(form.getValues()) === submittedSnapshot) {
        reset(values);
      } else {
        // digitado durante o salvamento: fica na tela, pendente em relação ao que foi salvo.
        // O reset com keepValues zera o isDirty, e o setValue o faz ser recalculado.
        reset(values, { keepValues: true });
        const nameField = "name" as Path<FormValues>;
        form.setValue(
          nameField,
          form.getValues(nameField) as PathValue<FormValues, typeof nameField>,
          {
            shouldDirty: true,
          },
        );
      }
      void queryClient.invalidateQueries({ queryKey: ["configs"] });
      void queryClient.invalidateQueries({ queryKey: ["config", configId] });
      void queryClient.invalidateQueries({ queryKey: ["versions", configId] });
      onSaved?.();
    },
  });

  /** Descarta a edição e põe na tela o que a outra pessoa salvou. */
  const discardAndReload = async () => {
    const { data: latest, isError } = await refetch();
    // na falha, `data` é a cópia antiga do cache: trocaria o texto digitado por ela
    if (isError || !latest) {
      toast.error("Não foi possível recarregar. Seu texto continua na tela.");
      return;
    }
    appliedDetail.current = latest;
    baseVersionId.current = shownVersionId(latest);
    reset(toFormValues(latest));
    save.reset();
  };

  return {
    data,
    isPending,
    // só sem nenhum dado: uma recarga que falha não pode trocar o texto em edição por um erro
    loadFailed: !isPending && !data,
    refetch,
    isDirty,
    save,
    conflict: save.error instanceof DraftConflictError,
    discardAndReload,
  };
}
