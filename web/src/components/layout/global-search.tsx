"use client";

import { Dialog } from "@base-ui/react/dialog";
import { useQuery } from "@tanstack/react-query";
import { ArrowUpRight, Search, X } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState, type RefObject } from "react";
import client from "@/lib/api/client";
import { resourceLink } from "@/lib/workspace-url";

type Result = { name: string; href: string; type: string };

const labels: Record<string, string> = { agent: "Agente", team: "Time", workflow: "Workflow" };

function normalize(value: string) {
  return value
    .normalize("NFD")
    .replace(/\p{Diacritic}/gu, "")
    .toLocaleLowerCase("pt-BR");
}

export function GlobalSearch({
  open,
  onOpenChange,
  trigger,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  trigger: RefObject<HTMLButtonElement | null>;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [value, setValue] = useState("");
  const [requested, setRequested] = useState("");
  const term = value.trim();

  useEffect(() => {
    if (!open) return;
    const timer = window.setTimeout(() => setRequested(term), 240);
    return () => window.clearTimeout(timer);
  }, [open, term]);

  const ready = open && term.length >= 2 && term === requested;
  const configs = useQuery({
    enabled: ready,
    queryKey: ["global-search", "configs", requested],
    queryFn: async ({ signal }): Promise<Result[]> => {
      const response = await client.GET("/api/v1/configs", {
        params: { query: { q: requested, page_size: 12 } },
        signal,
      });
      if (response.response.status === 403) return [];
      if (!response.data) throw new Error("Falha ao buscar no catálogo");
      return response.data.items.map((item) => ({
        name: item.name,
        href: resourceLink(item.kind, item.id),
        type: labels[item.kind] ?? "Agente",
      }));
    },
    retry: false,
  });
  const bases = useQuery({
    enabled: ready,
    queryKey: ["global-search", "bases"],
    queryFn: async ({ signal }) => {
      const response = await client.GET("/api/v1/knowledge-bases", { signal });
      if (response.response.status === 403) return [];
      if (!response.data) throw new Error("Falha ao buscar nas bases");
      return response.data;
    },
    staleTime: 30_000,
    retry: false,
  });

  const results = ready
    ? [
        ...(configs.data ?? []),
        ...(bases.data ?? [])
          .filter((base) => normalize(base.name).includes(normalize(term)))
          .slice(0, 6)
          .map((base) => ({
            name: base.name,
            href: "/conhecimento/" + base.id,
            type: "Base de conhecimento",
          })),
      ]
    : [];
  const loading = term.length >= 2 && (!ready || configs.isPending || bases.isPending);
  const failed = ready && (configs.isError || bases.isError);

  function changeOpen(next: boolean) {
    if (!next) {
      setValue("");
      setRequested("");
    }
    onOpenChange(next);
  }

  return (
    <Dialog.Root open={open} onOpenChange={changeOpen}>
      <Dialog.Portal>
        <Dialog.Backdrop className="fixed inset-0 z-40 bg-black/55" />
        <Dialog.Viewport className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto px-3 pt-[min(12vh,5rem)]">
          <Dialog.Popup
            initialFocus={input}
            finalFocus={trigger}
            className="border-border bg-card text-foreground flex max-h-[min(70dvh,34rem)] w-full max-w-lg flex-col overflow-hidden rounded-xl border p-4 shadow-xl sm:p-5"
          >
            <div className="flex items-start justify-between gap-3">
              <Dialog.Title className="text-base font-semibold">Busca global</Dialog.Title>
              <Dialog.Close
                aria-label="Fechar busca"
                className="text-muted-foreground hover:text-foreground rounded p-1"
              >
                <X className="size-4" aria-hidden />
              </Dialog.Close>
            </div>
            <Dialog.Description className="text-muted-foreground mb-3 text-sm">
              Encontre agentes, times, workflows e bases pelo nome.
            </Dialog.Description>
            <label className="border-input bg-background focus-within:ring-ring flex shrink-0 items-center gap-2 rounded-md border px-3 focus-within:ring-2">
              <Search className="text-muted-foreground size-4 shrink-0" aria-hidden />
              <span className="sr-only">Buscar por nome</span>
              <input
                ref={input}
                value={value}
                onChange={(event) => setValue(event.target.value)}
                maxLength={120}
                placeholder="Digite um nome"
                className="min-w-0 flex-1 bg-transparent py-2.5 text-sm outline-none"
              />
            </label>
            <div className="min-h-0 overflow-y-auto pt-2">
              {loading && (
                <p role="status" className="text-muted-foreground p-2 text-sm">
                  Buscando…
                </p>
              )}
              {failed && (
                <p role="alert" className="text-destructive p-2 text-sm">
                  Parte da busca está indisponível.
                </p>
              )}
              {!loading && !failed && ready && results.length === 0 && (
                <p role="status" className="text-muted-foreground p-2 text-sm">
                  Nenhum resultado.
                </p>
              )}
              {results.length > 0 && (
                <ul aria-label="Resultados">
                  {results.map(({ name, type, href }) => (
                    <li key={href}>
                      <Link
                        href={href}
                        onNavigate={() => changeOpen(false)}
                        className="hover:bg-muted focus-visible:ring-ring flex items-center gap-3 rounded-md px-2 py-2 text-sm focus-visible:ring-2 focus-visible:outline-none"
                      >
                        <span className="min-w-0 flex-1">
                          <span className="block truncate font-medium">{name}</span>
                          <span className="text-muted-foreground block text-xs">{type}</span>
                        </span>
                        <ArrowUpRight
                          className="text-muted-foreground size-4 shrink-0"
                          aria-hidden
                        />
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </Dialog.Popup>
        </Dialog.Viewport>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
