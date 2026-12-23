"use client";

import { ArrowRight, Circle, CircleCheck } from "lucide-react";
import Link from "next/link";
import { useSetupSteps, type SetupStep } from "@/lib/api/instance";

// onde cada passo se resolve; sem `href`, é no servidor
const STEPS: Record<SetupStep["key"], { title: string; hint: string; href?: string }> = {
  password_changed: {
    title: "Senha provisória trocada",
    hint: "Nenhum owner ativo ainda usa a senha criada na instalação.",
    href: "/trocar-senha",
  },
  model_key: {
    title: "Chave de modelo",
    hint: "Preencha ANTHROPIC_API_KEY ou OPENAI_API_KEY no .env do servidor.",
  },
  published_agent: {
    title: "Primeiro agente publicado",
    hint: "Crie um agente, teste e publique.",
    href: "/",
  },
  backup: {
    title: "Backup recente",
    hint: "Preencha BACKUP_BUCKET no .env e rode scripts/instance.sh backup.",
  },
  email: {
    title: "E-mail configurado",
    hint: "Preencha SMTP_HOST no .env: a recuperação de senha depende dele.",
  },
  alert_destination: {
    title: "Destino de aviso",
    hint: "Cadastre quem recebe os avisos de custo e de falha.",
    href: "/alertas",
  },
};

/** Lista completa da implantação, calculada do estado real da instância. */
export function InstanceSetup() {
  const { data: steps, isError } = useSetupSteps();
  if (isError)
    return (
      <p role="alert" className="text-destructive text-sm">
        Não foi possível carregar a lista de implantação.
      </p>
    );
  if (!steps) return null;
  const doneCount = steps.filter((step) => step.done).length;
  return (
    <section
      aria-labelledby="setup-title"
      className="border-border bg-card overflow-hidden rounded-lg border"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2 px-4 py-3">
        <h2 id="setup-title" className="text-sm font-semibold">
          Implantação
        </h2>
        <span className="text-muted-foreground text-xs">
          {doneCount} de {steps.length} prontos
        </span>
      </div>
      <ul>
        {steps.map((step) => {
          const { title, hint, href } = STEPS[step.key];
          return (
            <li
              key={step.key}
              className="border-border flex items-start gap-3 border-t px-4 py-3 text-sm"
            >
              {step.done ? (
                <CircleCheck className="text-accent mt-0.5 size-4 shrink-0" aria-hidden />
              ) : (
                <Circle className="text-muted-foreground mt-0.5 size-4 shrink-0" aria-hidden />
              )}
              <span className="min-w-0 flex-1">
                <span className="block font-medium">
                  {title}
                  <span className="sr-only">{step.done ? " (pronto)" : " (falta)"}</span>
                </span>
                {!step.done && (
                  <span className="text-muted-foreground block text-xs wrap-break-word">
                    {hint}
                  </span>
                )}
              </span>
              {!step.done && href && (
                <Link href={href} className="text-accent shrink-0 rounded text-sm hover:underline">
                  Resolver
                  <span className="sr-only">: {title}</span>
                </Link>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

/** Aviso na página inicial do owner enquanto faltar algum passo. */
export function SetupNotice() {
  const { data: steps } = useSetupSteps();
  const missing = steps?.filter((step) => !step.done).length ?? 0;
  if (missing === 0) return null;
  return (
    <Link
      href="/instancia"
      className="border-border bg-card hover:bg-muted focus-visible:ring-ring mb-4 flex items-center gap-3 rounded-lg border px-4 py-3 text-sm focus-visible:ring-2 focus-visible:outline-none"
    >
      <span className="flex-1">
        {missing === 1
          ? "Falta 1 passo para concluir a implantação da instância."
          : `Faltam ${missing} passos para concluir a implantação da instância.`}
      </span>
      <ArrowRight className="text-muted-foreground size-4 shrink-0" aria-hidden />
    </Link>
  );
}
