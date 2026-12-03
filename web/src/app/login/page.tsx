"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { Button, buttonVariants } from "@/components/ui/button";
import { PasswordInput } from "@/components/ui/password-input";
import { cn } from "@/lib/utils";
import { BrandMark } from "@/components/layout/sidebar";
import { useInstance } from "@/lib/instance";

const schema = z.object({
  email: z.string().email("Email inválido"),
  password: z.string().min(1, "Senha obrigatória"),
});

type FormValues = z.infer<typeof schema>;

const inputCls =
  "w-full rounded border border-border bg-[var(--input)] px-3 py-1.5 text-[13px] text-foreground placeholder:text-muted-foreground transition-colors focus:border-accent focus:outline-none";

const SSO_ERRORS: Record<string, string> = {
  cancelado: "Login cancelado no provedor.",
  expirado: "O login expirou ou já foi usado. Tente de novo.",
  sem_acesso: "Sua conta no provedor não tem acesso ao painel. Fale com quem administra.",
  indisponivel: "Não foi possível entrar pelo provedor agora. Tente de novo.",
};

const LOGIN_ERRORS: Record<string, string> = {
  credenciais: "Credenciais inválidas",
  limite: "Muitas tentativas. Aguarde um minuto.",
  conexao: "Erro de conexão. Tente novamente.",
};

type SsoInfo = { enabled: boolean; label: string; password_login: boolean };

export default function LoginPage() {
  // useSearchParams pede Suspense na renderização estática
  return (
    <Suspense>
      <LoginForm />
    </Suspense>
  );
}

function LoginForm() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const instance = useInstance();
  // Redirecionamentos de login carregam apenas códigos de erro.
  const params = useSearchParams();
  const ssoCode = params.get("sso_erro");
  const loginCode = params.get("login_erro");
  const [serverError, setServerError] = useState(() => {
    if (ssoCode) return SSO_ERRORS[ssoCode] ?? SSO_ERRORS.indisponivel;
    if (!loginCode) return "";
    return Object.hasOwn(LOGIN_ERRORS, loginCode) ? LOGIN_ERRORS[loginCode] : LOGIN_ERRORS.conexao;
  });
  const { data: sso } = useQuery({
    queryKey: ["sso-info"],
    queryFn: async (): Promise<SsoInfo> => (await fetch("/api/auth/oidc")).json(),
    staleTime: 5 * 60_000,
  });

  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
  });

  async function onSubmit(values: FormValues) {
    setServerError("");
    try {
      const response = await fetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(values),
      });

      if (!response.ok) {
        // 429 é limite de tentativas, não senha errada (UX-09)
        setServerError(
          response.status === 429
            ? LOGIN_ERRORS.limite
            : response.status >= 500
              ? LOGIN_ERRORS.conexao
              : LOGIN_ERRORS.credenciais,
        );
        return;
      }
      queryClient.clear();
      const body = (await response.json().catch(() => ({}))) as { must_change_password?: boolean };
      if (body.must_change_password) {
        router.push("/trocar-senha?obrigatoria=1");
        return;
      }

      router.push("/");
      router.refresh();
    } catch {
      setServerError("Erro de conexão. Tente novamente.");
    }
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

        {sso?.enabled && (
          <div className="mb-6 flex flex-col gap-3">
            {/* eslint-disable-next-line @next/next/no-html-link-for-pages -- rota do BFF que redireciona para o provedor: precisa de navegação completa, não do Link */}
            <a
              href="/api/auth/oidc/start"
              className={cn(buttonVariants({ variant: "strong" }), "h-8 w-full")}
            >
              Entrar com {sso.label}
            </a>
            <p className="text-muted-foreground text-center text-[11px]">
              {sso.password_login ? "ou com e-mail e senha" : "E-mail e senha só para o owner"}
            </p>
          </div>
        )}

        <form
          method="post"
          action="/api/auth/login"
          onSubmit={form.handleSubmit(onSubmit)}
          noValidate
          className="flex flex-col gap-4"
        >
          <div className="flex flex-col gap-1">
            <label htmlFor="email" className="text-foreground text-[13px] font-medium">
              Email
            </label>
            <input
              {...form.register("email")}
              id="email"
              type="email"
              autoComplete="email"
              className={inputCls}
            />
            {form.formState.errors.email && (
              <p className="text-destructive text-[11px]">{form.formState.errors.email.message}</p>
            )}
          </div>

          <div className="flex flex-col gap-1">
            <label htmlFor="password" className="text-foreground text-[13px] font-medium">
              Senha
            </label>
            <PasswordInput
              {...form.register("password")}
              id="password"
              autoComplete="current-password"
              className={inputCls}
            />
            {form.formState.errors.password && (
              <p className="text-destructive text-[11px]">
                {form.formState.errors.password.message}
              </p>
            )}
          </div>

          {serverError && <p className="text-destructive text-[11px]">{serverError}</p>}

          <Button
            type="submit"
            disabled={form.formState.isSubmitting}
            variant="strong"
            className="mt-2 h-8 w-full"
          >
            {form.formState.isSubmitting ? "Entrando…" : "Entrar"}
          </Button>
          {sso?.password_login !== false && (
            <Link
              href="/esqueci-senha"
              className="text-muted-foreground hover:text-foreground text-center text-[12px]"
            >
              Esqueci minha senha
            </Link>
          )}
        </form>
      </div>
    </div>
  );
}
