"use client";

import { Dialog } from "@base-ui/react/dialog";
import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useState } from "react";
import { LoginForm } from "@/components/login-form";
import { Button } from "@/components/ui/button";
import type { components } from "@/lib/api/schema.d.ts";
import { reportSessionRestored, useSessionExpired } from "@/lib/session";

type Me = components["schemas"]["MeResponse"];

const CHECK_INTERVAL_MS = 3_000;

/** Quem é a sessão atual do navegador; `null` sem sessão. `fetch` direto: aqui o 401 é resposta. */
async function currentUser(): Promise<Me | null> {
  try {
    const response = await fetch("/api/api/v1/me", { cache: "no-store" });
    return response.ok ? ((await response.json()) as Me) : null;
  } catch {
    return null;
  }
}

/** Login por cima da tela quando a sessão vence, sem desmontar o que está em edição. */
export function SessionDialog() {
  const expired = useSessionExpired();
  return expired ? <ExpiredSession /> : null;
}

function ExpiredSession() {
  const queryClient = useQueryClient();
  // guardado na abertura: o /me em cache pode ser relido já com a sessão de outra conta
  const [previousUser] = useState(() => queryClient.getQueryData<Me>(["me"]));
  const [mustChangePassword, setMustChangePassword] = useState(false);
  const [otherAccount, setOtherAccount] = useState<string | null>(null);

  const checkSession = useCallback(async () => {
    const user = await currentUser();
    if (!user) return;
    // senha provisória: o token vem sem scope e só serve para a troca
    if (user.role && user.scopes?.length === 0) {
      setMustChangePassword(true);
      return;
    }
    // senha já trocada: o formulário volta, para a conta anterior poder entrar
    setMustChangePassword(false);
    // a tela e as chamadas em espera são de quem estava aqui: não passam para outra conta
    if (previousUser && previousUser.id !== user.id) {
      setOtherAccount(user.email ?? user.id);
      return;
    }
    void queryClient.invalidateQueries({ queryKey: ["me"] });
    reportSessionRestored();
  }, [previousUser, queryClient]);

  // o SSO e a troca de senha acontecem em outra aba, que divide o cookie com esta
  useEffect(() => {
    const check = () => void checkSession();
    const timer = window.setInterval(check, CHECK_INTERVAL_MS);
    window.addEventListener("focus", check);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("focus", check);
    };
  }, [checkSession]);

  // Um diálogo que já estava aberto continua por baixo e também ouve o teclado: sem isto, o
  // Esc com o foco fora do login o fecharia, com o texto dentro.
  useEffect(() => {
    const swallowEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") event.stopPropagation();
    };
    window.addEventListener("keydown", swallowEscape, { capture: true });
    return () => window.removeEventListener("keydown", swallowEscape, { capture: true });
  }, []);

  return (
    // sem onOpenChange: só fecha quando a sessão volta
    <Dialog.Root open>
      <Dialog.Portal>
        <Dialog.Backdrop data-session-backdrop className="fixed inset-0 z-[60] bg-black/55" />
        <Dialog.Viewport className="fixed inset-0 z-[70] grid place-items-center overflow-y-auto p-3">
          <Dialog.Popup className="border-border bg-card text-foreground flex w-full max-w-sm flex-col gap-4 rounded-lg border p-5 shadow-xl outline-none">
            <div>
              <Dialog.Title className="text-base font-semibold">Sua sessão terminou</Dialog.Title>
              <Dialog.Description className="text-muted-foreground mt-1 text-[13px]">
                Entre de novo para continuar de onde parou. O que estava na tela foi mantido.
              </Dialog.Description>
            </div>
            {otherAccount && (
              <div role="alert" className="border-border flex flex-col gap-2 rounded border p-3">
                <p className="text-[13px]">
                  Você entrou como {otherAccount}, e esta tela é de{" "}
                  {previousUser?.email ?? "outra conta"}. Entre com a conta anterior para continuar,
                  ou recarregue com a nova e perca o que não foi salvo.
                </p>
                <Button onClick={() => window.location.reload()}>
                  Recarregar com a nova conta
                </Button>
              </div>
            )}
            {mustChangePassword ? (
              <p role="alert" className="text-[13px]">
                Sua senha é provisória.{" "}
                <a
                  href="/trocar-senha?obrigatoria=1"
                  target="_blank"
                  rel="noopener"
                  className="text-accent underline"
                >
                  Troque a senha em outra aba
                </a>{" "}
                e volte para esta: ela continua sozinha.
              </p>
            ) : (
              <LoginForm
                inDialog
                defaultEmail={previousUser?.email ?? undefined}
                onSuccess={({ must_change_password }) => {
                  setOtherAccount(null);
                  if (must_change_password) setMustChangePassword(true);
                  else void checkSession();
                }}
              />
            )}
          </Dialog.Popup>
        </Dialog.Viewport>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
