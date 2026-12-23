"use client";

import { useRouter } from "next/navigation";
import { useSyncExternalStore } from "react";
import { toast } from "sonner";
import { detailOf, PasswordForm } from "@/components/password-form";

function subscribeToHash(listener: () => void) {
  window.addEventListener("hashchange", listener);
  return () => window.removeEventListener("hashchange", listener);
}

// O segredo vem depois do #: o navegador não manda essa parte ao servidor, então ela não
// aparece em log nem no Referer. No servidor o valor é null, que é "ainda não se sabe".
function useInviteToken(): string | null {
  return useSyncExternalStore(
    subscribeToHash,
    () => new URLSearchParams(window.location.hash.slice(1)).get("token") ?? "",
    () => null,
  );
}

/** Aceite do convite: a pessoa escolhe a senha e já entra (ADR-0058). */
export default function InvitePage() {
  const router = useRouter();
  const token = useInviteToken();

  async function submit(values: { new_password: string }) {
    const response = await fetch("/api/auth/invite", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token, new_password: values.new_password }),
    });
    if (!response.ok) {
      return detailOf(response, "Convite inválido ou vencido. Peça outro a quem convidou.");
    }
    toast.success("Conta criada.");
    // replace: o endereço com o segredo não fica no histórico
    router.replace("/");
    router.refresh();
    return null;
  }

  return (
    <div className="flex min-h-screen items-center justify-center px-4">
      <div className="flex w-full max-w-sm flex-col gap-4">
        <h1 className="text-foreground text-sm font-medium">Aceitar convite</h1>
        {token && (
          <>
            <p className="text-muted-foreground text-[13px]">
              Escolha a senha da sua conta. O e-mail e o papel já vêm do convite.
            </p>
            <PasswordForm askCurrent={false} submitLabel="Criar conta" onSubmit={submit} />
          </>
        )}
        {token === "" && (
          <p className="text-muted-foreground text-[13px]">
            Link incompleto. Abra de novo o link do convite ou peça outro a quem convidou.
          </p>
        )}
      </div>
    </div>
  );
}
