"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { BrandMark } from "@/components/layout/sidebar";
import { LOGIN_ERRORS, LoginForm, type LoginResult } from "@/components/login-form";
import { useInstance } from "@/lib/instance";

const SSO_ERRORS: Record<string, string> = {
  cancelado: "Login cancelado no provedor.",
  expirado: "O login expirou ou já foi usado. Tente de novo.",
  sem_acesso: "Sua conta no provedor não tem acesso ao painel. Fale com quem administra.",
  indisponivel: "Não foi possível entrar pelo provedor agora. Tente de novo.",
};

export default function LoginPage() {
  // useSearchParams pede Suspense na renderização estática
  return (
    <Suspense>
      <LoginContent />
    </Suspense>
  );
}

function LoginContent() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const instance = useInstance();
  // Redirecionamentos de login carregam apenas códigos de erro.
  const params = useSearchParams();
  const ssoCode = params.get("sso_erro");
  const loginCode = params.get("login_erro");
  const initialError = ssoCode
    ? (SSO_ERRORS[ssoCode] ?? SSO_ERRORS.indisponivel)
    : !loginCode
      ? ""
      : Object.hasOwn(LOGIN_ERRORS, loginCode)
        ? LOGIN_ERRORS[loginCode]
        : LOGIN_ERRORS.conexao;

  function openPanel(result: LoginResult) {
    queryClient.clear();
    if (result.must_change_password) {
      router.push("/trocar-senha?obrigatoria=1");
      return;
    }
    router.push("/");
    router.refresh();
  }

  return (
    <div className="flex min-h-screen items-center justify-center px-4">
      <div className="w-full max-w-sm">
        <h1 className="sr-only">Entrar no {instance.app_name}</h1>
        <div className="mb-8 flex items-center gap-2">
          <BrandMark logo={instance.app_logo} />
          <span className="text-foreground text-[13px] font-medium tracking-tight">
            {instance.app_name}
          </span>
        </div>

        <LoginForm initialError={initialError} onSuccess={openPanel} />
      </div>
    </div>
  );
}
