"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { SessionList } from "@/components/session-list";
import { Button } from "@/components/ui/button";
import client from "@/lib/api/client";
import { apiErrorMessage } from "@/lib/api/errors";

/** Onde a conta de quem está logado está aberta, com encerrar (ADR-0058). */
export default function MySessionsPage() {
  const queryClient = useQueryClient();
  const { data: sessions, isError } = useQuery({
    queryKey: ["my-sessions"],
    queryFn: async () => {
      const result = await client.GET("/api/v1/me/sessions");
      if (!result.data) throw new Error("Falha ao carregar");
      return result.data;
    },
  });
  // também no erro: a sessão pode ter vencido desde que a lista foi carregada
  const refresh = () => void queryClient.invalidateQueries({ queryKey: ["my-sessions"] });
  const endOne = useMutation({
    mutationFn: async (sessionId: string) => {
      const result = await client.DELETE("/api/v1/me/sessions/{session_id}", {
        params: { path: { session_id: sessionId } },
      });
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao encerrar"));
    },
    onSuccess: () => toast.success("Sessão encerrada"),
    onError: (error) => toast.error(error.message),
    onSettled: refresh,
  });
  const endOthers = useMutation({
    mutationFn: async () => {
      const result = await client.DELETE("/api/v1/me/sessions");
      if (!result.data) throw new Error("Falha ao encerrar");
    },
    onSuccess: () => toast.success("Outras sessões encerradas"),
    onError: (error) => toast.error(error.message),
    onSettled: refresh,
  });
  const busy = endOne.isPending || endOthers.isPending;

  return (
    <div className="flex max-w-3xl flex-col gap-4 p-6">
      <div>
        <h1 className="text-foreground text-[18px] font-semibold">Minhas sessões</h1>
        <p className="text-muted-foreground text-[13px]">
          Onde a sua conta está aberta. A sessão se renova com o uso e acaba depois de até uma hora
          parada, ou 12 horas após o login. Não reconhece alguma? Encerre e troque a senha.
        </p>
      </div>
      {!sessions && !isError && <p className="text-muted-foreground text-[13px]">Carregando…</p>}
      {isError && (
        <p className="text-destructive text-[13px]" role="alert">
          Não foi possível carregar as sessões.
        </p>
      )}
      {sessions && sessions.length > 0 && (
        <SessionList sessions={sessions} onEnd={(id) => endOne.mutate(id)} disabled={busy} />
      )}
      {/* sessão aberta antes da atualização não entra na lista: a atual pode faltar */}
      {sessions && !sessions.some((session) => session.current) && (
        <p className="text-muted-foreground text-[13px]">
          A sessão atual é anterior a esta lista e aparece aqui no próximo login.
        </p>
      )}
      {sessions?.some((session) => !session.current) && (
        <div>
          <Button
            size="sm"
            variant="destructive"
            disabled={busy}
            onClick={() => endOthers.mutate()}
          >
            Encerrar todas as outras
          </Button>
        </div>
      )}
    </div>
  );
}
