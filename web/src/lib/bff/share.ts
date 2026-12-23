import { type NextRequest, NextResponse } from "next/server";

import { boundedBody } from "@/lib/bff/body";
import { API_URL, forwardHeaders } from "@/lib/bff/oidc";
import { csrfCheck } from "@/lib/bff/request-auth";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const COOKIE = "automata_share";
// a maior mensagem aceita pela API, em UTF-8 e com o JSON em volta
const BODY_LIMIT = 64 * 1024;

const refusal = (status: number, code: string, message: string) =>
  NextResponse.json({ detail: { code, message } }, { status });

/**
 * Chamada do visitante do link de teste (ADR-0059) à API.
 *
 * A rota é pública e a sessão do painel nunca vai junto: quem prova quem é o visitante é um
 * cookie só deste link, que o JavaScript da página não lê.
 */
export async function forwardShare(
  req: NextRequest,
  linkId: string,
  path: "open" | "conversation" | "messages" | { feedbackOf: string },
): Promise<NextResponse> {
  const csrfError = csrfCheck(req);
  if (csrfError) return csrfError;
  // id fora do formato não chega à API: a rota é pública e o id vai no caminho
  if (!UUID.test(linkId) || (typeof path === "object" && !UUID.test(path.feedbackOf)))
    return refusal(404, "unavailable", "Este link não está disponível.");

  const headers = forwardHeaders(req);
  if (path !== "open") {
    const credential = req.cookies.get(COOKIE)?.value;
    if (!credential) return refusal(401, "open_again", "Abra o link de novo.");
    headers["X-Share-Visitor"] = credential;
  }
  const body = req.method === "GET" ? undefined : await boundedBody(req, BODY_LIMIT);
  if (body === null) return refusal(413, "too_long", "Mensagem grande demais.");

  const target = typeof path === "string" ? path : `messages/${path.feedbackOf}/feedback`;
  let upstream: Response;
  try {
    upstream = await fetch(`${API_URL}/share/${linkId}/${target}`, {
      method: req.method,
      headers,
      body,
      cache: "no-store",
    });
  } catch {
    return refusal(502, "offline", "O teste está fora do ar. Tente de novo em instantes.");
  }
  if (upstream.status === 204) return new NextResponse(null, { status: 204 });
  const answer = (await upstream.json().catch(() => null)) as Record<string, unknown> | null;
  // erro fora do contrato (500, 503) não chega ao visitante com o texto interno
  if (!answer || upstream.status >= 500)
    return refusal(502, "offline", "O teste está fora do ar. Tente de novo em instantes.");

  const { credential, ...visible } = answer;
  const response = NextResponse.json(visible, { status: upstream.status });
  response.headers.set("Cache-Control", "no-store");
  if (path === "open" && upstream.ok && typeof credential === "string") {
    const expires = new Date(String(visible.expires_at));
    response.cookies.set(COOKIE, credential, {
      httpOnly: true,
      secure: process.env.NODE_ENV === "production",
      sameSite: "strict",
      // cada link tem o próprio cookie, e o navegador não o manda para o resto do painel
      path: `/api/share/${linkId}`,
      expires,
    });
  }
  return response;
}
