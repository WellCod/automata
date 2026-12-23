import { type NextRequest, NextResponse } from "next/server";

import { openFrame } from "@/lib/bff/widget";

/**
 * O que o botão no site do cliente precisa para aparecer (ADR-0060).
 *
 * É a única resposta que outro site lê, e só os da lista do canal. Não leva credencial nem a
 * prova de origem, que só vão para a página do iframe.
 */
export async function GET(req: NextRequest, ctx: { params: Promise<{ id: string }> }) {
  const origin = req.headers.get("origin");
  const frame = origin ? await openFrame(req, (await ctx.params).id, origin) : null;
  if (!origin || !frame)
    return new NextResponse(null, {
      status: 404,
      headers: { "Cache-Control": "no-store", Vary: "Origin" },
    });
  return NextResponse.json(
    {
      title: frame.title,
      color: frame.color,
      text_color: frame.text_color,
      position: frame.position,
    },
    {
      headers: {
        "Access-Control-Allow-Origin": origin,
        "Cache-Control": "public, max-age=300",
        // a resposta muda com o site: sem isto, um cache serviria a de um para o outro
        Vary: "Origin",
      },
    },
  );
}
