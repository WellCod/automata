import Link from "next/link";
import { Button } from "@/components/ui/button";

export function ConfigLoading() {
  return (
    <div className="border-border bg-background flex h-11 items-center border-b px-6">
      <span className="sr-only">Carregando…</span>
      <div className="bg-muted h-3.5 w-48 animate-pulse rounded" />
    </div>
  );
}

/** No lugar do editor quando o config não carrega: um formulário vazio salvaria por cima. */
export function ConfigLoadError({
  message,
  backHref,
  onRetry,
}: {
  message: string;
  backHref: string;
  onRetry: () => void;
}) {
  return (
    <div className="flex flex-col items-start gap-3 px-6 py-6">
      <p className="text-destructive text-[13px]" role="alert">
        {message}
      </p>
      <div className="flex gap-2">
        <Button onClick={onRetry}>Tentar de novo</Button>
        <Link
          href={backHref}
          className="border-border text-muted-foreground hover:text-foreground inline-flex h-7 items-center rounded border px-3 text-[11px] font-medium transition-colors"
        >
          Voltar
        </Link>
      </div>
    </div>
  );
}
