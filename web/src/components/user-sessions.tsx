"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { SessionList } from "@/components/session-list";
import { Button } from "@/components/ui/button";
import client from "@/lib/api/client";
import { apiErrorMessage } from "@/lib/api/errors";

/** Sessões da conta de alguém, para o owner ver e encerrar (ADR-0058). */
export function UserSessions({ userId, onClose }: { userId: string; onClose: () => void }) {
  const queryClient = useQueryClient();
  const queryKey = ["user-sessions", userId];
  const { data: sessions, isError } = useQuery({
    queryKey,
    queryFn: async () => {
      const result = await client.GET("/api/v1/users/{user_id}/sessions", {
        params: { path: { user_id: userId } },
      });
      if (!result.data) throw new Error("Falha ao carregar");
      return result.data;
    },
  });
  const refresh = () => void queryClient.invalidateQueries({ queryKey });
  const endOne = useMutation({
    mutationFn: async (sessionId: string) => {
      const result = await client.DELETE("/api/v1/users/{user_id}/sessions/{session_id}", {
        params: { path: { user_id: userId, session_id: sessionId } },
      });
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao encerrar"));
    },
    onError: (error) => toast.error(error.message),
    onSettled: refresh,
  });
  const endAll = useMutation({
    mutationFn: async () => {
      const result = await client.DELETE("/api/v1/users/{user_id}/sessions", {
        params: { path: { user_id: userId } },
      });
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao encerrar"));
    },
    onSuccess: () => toast.success("Sessões encerradas"),
    onError: (error) => toast.error(error.message),
    onSettled: refresh,
  });
  const busy = endOne.isPending || endAll.isPending;

  return (
    <div className="mt-2 flex flex-col gap-2">
      {!sessions && !isError && <p className="text-muted-foreground text-[11px]">Carregando…</p>}
      {isError && (
        <p className="text-destructive text-[11px]" role="alert">
          Não foi possível carregar as sessões.
        </p>
      )}
      {sessions?.length === 0 && (
        <p className="text-muted-foreground text-[11px]">Nenhuma sessão aberta.</p>
      )}
      {sessions && sessions.length > 0 && (
        <SessionList sessions={sessions} onEnd={(id) => endOne.mutate(id)} disabled={busy} />
      )}
      <div className="flex gap-2">
        {/* sem depender da lista: encerra também a sessão de antes da atualização */}
        <Button size="xs" variant="destructive" disabled={busy} onClick={() => endAll.mutate()}>
          Encerrar todas
        </Button>
        <Button size="xs" variant="muted" onClick={onClose}>
          Fechar
        </Button>
      </div>
    </div>
  );
}
