import { type NextRequest, NextResponse } from "next/server";

import type { components } from "@/lib/api/schema.d.ts";
import { boundedBody } from "@/lib/bff/body";
import { publicUrl } from "@/lib/bff/oidc";
import { callAsVisitor, refusal } from "@/lib/bff/visitor-api";
import { isChannelId } from "@/lib/bff/widget-frame";

type WidgetFrame = components["schemas"]["WidgetFrame"];

const CREDENTIAL_HEADER = "x-widget-visitor";
// a maior mensagem aceita pela API, em UTF-8 e com o JSON em volta
const BODY_LIMIT = 64 * 1024;
const OFFLINE = "O atendimento está fora do ar. Tente de novo em instantes.";

/** Aparência e sites do canal, só quando `origin` está na lista dele; senão, null. */
export async function openFrame(
  req: NextRequest,
  channelId: string,
  origin: string,
): Promise<WidgetFrame | null> {
  if (!isChannelId(channelId)) return null;
  const reply = await callAsVisitor(req, {
    path: `widget/${channelId}/frame`,
    method: "POST",
    body: JSON.stringify({ origin }),
    offline: OFFLINE,
  });
  if (reply instanceof NextResponse || reply.status !== 200) return null;
  // o contrato é o da API; o tipo sai do OpenAPI
  return reply.answer as unknown as WidgetFrame;
}

type Target = "session" | "conversation" | "messages" | { feedbackOf: string };

/**
 * Chamada da página do chat à API.
 *
 * A credencial vem num cabeçalho que a página monta, e nunca num cookie: o navegador não a
 * manda sozinho, então outro site não consegue agir em nome do visitante. A `Origin` é
 * conferida mesmo assim, e aqui ela é obrigatória na escrita.
 */
export async function forwardWidget(
  req: NextRequest,
  channelId: string,
  target: Target,
): Promise<NextResponse> {
  if (!isChannelId(channelId) || (typeof target === "object" && !isChannelId(target.feedbackOf)))
    return refusal(404, "unavailable", "Este atendimento não está disponível.");
  if (req.method !== "GET" && req.headers.get("origin") !== publicUrl(req, "/").origin)
    return refusal(403, "origin", "Origem não permitida.");
  const body = req.method === "GET" ? undefined : await boundedBody(req, BODY_LIMIT);
  if (body === null) return refusal(413, "too_long", "Mensagem grande demais.");

  const path = typeof target === "string" ? target : `messages/${target.feedbackOf}/feedback`;
  const credential = req.headers.get(CREDENTIAL_HEADER);
  const reply = await callAsVisitor(req, {
    path: `widget/${channelId}/${path}`,
    headers: credential ? { "X-Widget-Visitor": credential } : {},
    body,
    offline: OFFLINE,
  });
  if (reply instanceof NextResponse) return reply;
  if (!reply.answer) return new NextResponse(null, { status: 204 });
  return NextResponse.json(reply.answer, {
    status: reply.status,
    headers: { "Cache-Control": "no-store" },
  });
}
