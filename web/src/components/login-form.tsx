"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useId, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { Button, buttonVariants } from "@/components/ui/button";
import { PasswordInput } from "@/components/ui/password-input";
import { cn } from "@/lib/utils";

const schema = z.object({
  email: z.string().email("Email inválido"),
  password: z.string().min(1, "Senha obrigatória"),
});

type FormValues = z.infer<typeof schema>;

const inputCls =
  "w-full rounded border border-border bg-[var(--input)] px-3 py-1.5 text-[13px] text-foreground placeholder:text-muted-foreground transition-colors focus:border-accent focus:outline-none";

export const LOGIN_ERRORS: Record<string, string> = {
  credenciais: "Credenciais inválidas",
  limite: "Muitas tentativas. Aguarde um minuto.",
  conexao: "Erro de conexão. Tente novamente.",
};

type SsoInfo = { enabled: boolean; label: string; password_login: boolean };
export type LoginResult = { must_change_password?: boolean };

interface Props {
  initialError?: string;
  defaultEmail?: string;
  /** No diálogo de sessão vencida: provedor e recuperação abrem em outra aba, a tela fica. */
  inDialog?: boolean;
  onSuccess: (result: LoginResult) => void;
}

export function LoginForm({ initialError = "", defaultEmail, inDialog = false, onSuccess }: Props) {
  const fieldId = useId();
  const newTab = inDialog ? "_blank" : undefined;
  const [serverError, setServerError] = useState(initialError);
  const { data: sso } = useQuery({
    queryKey: ["sso-info"],
    queryFn: async (): Promise<SsoInfo> => (await fetch("/api/auth/oidc")).json(),
    staleTime: 5 * 60_000,
  });

  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    // sem valor padrão na página de login: ele apagaria o que foi digitado antes da hidratação
    defaultValues: defaultEmail ? { email: defaultEmail } : undefined,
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
      onSuccess((await response.json().catch(() => ({}))) as LoginResult);
    } catch {
      setServerError("Erro de conexão. Tente novamente.");
    }
  }

  return (
    <div>
      {sso?.enabled && (
        <div className="mb-6 flex flex-col gap-3">
          {/* eslint-disable-next-line @next/next/no-html-link-for-pages -- rota do BFF que redireciona para o provedor: precisa de navegação completa, não do Link */}
          <a
            href="/api/auth/oidc/start"
            target={newTab}
            className={cn(buttonVariants({ variant: "strong" }), "h-8 w-full")}
          >
            Entrar com {sso.label}
          </a>
          <p className="text-muted-foreground text-center text-[11px]">
            {inDialog && "O provedor abre em outra aba; depois de entrar, volte para esta. "}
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
          <label htmlFor={`${fieldId}-email`} className="text-foreground text-[13px] font-medium">
            Email
          </label>
          <input
            {...form.register("email")}
            id={`${fieldId}-email`}
            type="email"
            autoComplete="email"
            className={inputCls}
          />
          {form.formState.errors.email && (
            <p className="text-destructive text-[11px]">{form.formState.errors.email.message}</p>
          )}
        </div>

        <div className="flex flex-col gap-1">
          <label
            htmlFor={`${fieldId}-password`}
            className="text-foreground text-[13px] font-medium"
          >
            Senha
          </label>
          <PasswordInput
            {...form.register("password")}
            id={`${fieldId}-password`}
            autoComplete="current-password"
            className={inputCls}
          />
          {form.formState.errors.password && (
            <p className="text-destructive text-[11px]">{form.formState.errors.password.message}</p>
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
            target={newTab}
            className="text-muted-foreground hover:text-foreground text-center text-[12px]"
          >
            Esqueci minha senha
          </Link>
        )}
      </form>
    </div>
  );
}
