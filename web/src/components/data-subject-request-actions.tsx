"use client";

import { useMutation } from "@tanstack/react-query";
import { useId, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import type { components } from "@/lib/api/schema.d.ts";

type DataSubjectRequest = components["schemas"]["DataSubjectRequestResponse"];

/** A instância não tem mais o id em claro: só quem refaz pode informar. */
export class SubjectIdNeededError extends Error {}

export type RetryRequest = (requestId: string, userIds: string[]) => Promise<void>;

/** Refaz o pedido num clique; pede o id só quando a API responde que não o tem mais. */
export function RetryButton({
  request,
  retry,
}: {
  request: DataSubjectRequest;
  retry: RetryRequest;
}) {
  const id = useId();
  const [askingIds, setAskingIds] = useState<string | null>(null);
  const [typed, setTyped] = useState("");
  const again = useMutation({
    mutationFn: (userIds: string[]) => retry(request.id, userIds),
    onSuccess: () => toast.success("Pedido refeito. O prazo continua o do pedido original."),
    onError: (error) => {
      if (error instanceof SubjectIdNeededError) setAskingIds(error.message);
      else toast.error(error.message);
    },
  });
  const typedIds = splitIds(typed);

  return (
    <div className="flex flex-col items-start gap-1.5">
      <Button size="sm" disabled={again.isPending} onClick={() => again.mutate(typedIds)}>
        {again.isPending ? "Refazendo…" : "Refazer"}
      </Button>
      {askingIds !== null && (
        <>
          <p role="alert" className="text-destructive text-[12px]">
            {askingIds}
          </p>
          <label htmlFor={`${id}-ids`} className="text-muted-foreground text-[12px]">
            Id do titular, um por linha
          </label>
          <textarea
            id={`${id}-ids`}
            rows={2}
            autoComplete="off"
            className="border-border text-foreground focus:border-accent w-full rounded border bg-[var(--input)] px-2 py-1 text-[13px] focus:outline-none"
            value={typed}
            onChange={(event) => setTyped(event.target.value)}
          />
        </>
      )}
    </div>
  );
}

/** Ids de um texto com um por linha, sem linha vazia. */
export function splitIds(value: string): string[] {
  return value
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
}

async function sha256Hex(file: File): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
  return [...new Uint8Array(digest)].map((byte) => byte.toString(16).padStart(2, "0")).join("");
}

/** Comprovante da exclusão: baixar e conferir um arquivo recebido com o hash do pedido. */
export function ReceiptActions({ request, href }: { request: DataSubjectRequest; href: string }) {
  const id = useId();
  const [result, setResult] = useState<string | null>(null);
  const expected = request.receipt_sha256;

  const check = async (file: File | undefined) => {
    if (!file) return;
    // o navegador só calcula o hash em HTTPS ou localhost
    if (!globalThis.crypto?.subtle) {
      setResult("Este navegador não calcula o SHA-256 aqui. Compare o código por fora.");
      return;
    }
    const same = (await sha256Hex(file)) === expected;
    setResult(
      same
        ? "O arquivo é igual ao comprovante emitido."
        : "O arquivo é diferente do comprovante deste pedido.",
    );
  };

  return (
    <div className="flex flex-col items-start gap-1">
      <a className="text-accent underline" href={href}>
        Baixar comprovante
      </a>
      {expected && (
        <details className="text-[12px]">
          <summary className="text-muted-foreground cursor-pointer">Conferir arquivo</summary>
          <div className="flex max-w-60 flex-col gap-1.5 py-1.5">
            <p className="text-muted-foreground">
              SHA-256 do comprovante: <code className="break-all">{expected}</code>
            </p>
            <label htmlFor={`${id}-file`} className="text-muted-foreground">
              Escolha o comprovante recebido
            </label>
            <input
              id={`${id}-file`}
              type="file"
              accept=".html,text/html"
              className="max-w-full"
              onChange={(event) => void check(event.target.files?.[0])}
            />
            {result && (
              <p role="status" className="text-foreground">
                {result}
              </p>
            )}
          </div>
        </details>
      )}
    </div>
  );
}
