import { type NextRequest, NextResponse } from "next/server";

import { API_URL, forwardHeaders } from "@/lib/bff/oidc";

export const refusal = (status: number, code: string, message: string) =>
  NextResponse.json({ detail: { code, message } }, { status });

interface VisitorCall {
  // já conferido por quem chama: vai no caminho da API
  path: string;
  method?: string;
  body?: Uint8Array<ArrayBuffer> | string;
  headers?: Record<string, string>;
  offline: string;
}

/**
 * Chamada de quem conversa sem conta (link de teste e chat do site) à API.
 *
 * A sessão do painel nunca vai junto. Erro fora do contrato (500, 503) vira a mensagem de
 * `offline`: o texto interno não chega ao visitante.
 */
export async function callAsVisitor(
  req: NextRequest,
  { path, method, body, headers, offline }: VisitorCall,
): Promise<{ status: number; answer: Record<string, unknown> | null } | NextResponse> {
  let upstream: Response;
  try {
    upstream = await fetch(`${API_URL}/${path}`, {
      method: method ?? req.method,
      headers: { ...forwardHeaders(req), ...headers },
      body,
      cache: "no-store",
    });
  } catch {
    return refusal(502, "offline", offline);
  }
  if (upstream.status === 204) return { status: 204, answer: null };
  const answer = (await upstream.json().catch(() => null)) as Record<string, unknown> | null;
  if (!answer || upstream.status >= 500) return refusal(502, "offline", offline);
  return { status: upstream.status, answer };
}
