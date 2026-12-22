import Link from "next/link";
import { buttonVariants } from "@/components/ui/button";

export default function NotFound() {
  return (
    <main className="flex flex-col items-start gap-3 px-6 py-6">
      <h1 className="text-foreground text-sm font-medium">Página não encontrada</h1>
      <p className="text-muted-foreground text-[13px]">
        O endereço não existe ou mudou. Confira o link ou volte à lista de agentes.
      </p>
      <Link href="/" className={buttonVariants({ variant: "muted" })}>
        Ir para Agentes
      </Link>
    </main>
  );
}
