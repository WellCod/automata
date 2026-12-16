import { NextRequest, NextResponse } from "next/server";

import { boundedBody, WEBHOOK_BODY_LIMIT } from "@/lib/bff/body";
import { clientIp } from "@/lib/bff/client-ip";
import { csrfCheck } from "@/lib/bff/request-auth";

const API_URL = process.env.AUTOMATA_API_URL ?? "http://localhost:8000";
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
// a API confere a assinatura sobre estes bytes: o corpo segue cru, sem parse
const FORWARDED = [
  "content-type",
  "x-hub-signature-256",
  "x-slack-signature",
  "x-slack-request-timestamp",
  "x-slack-retry-num",
];

// webhook dos canais (ADR-0044): o WhatsApp e o Slack chamam o painel, que é o único
// endereço público; a API fica na rede interna. Sem cookie, a assinatura é a proteção
async function forward(req: NextRequest, id: string, method: "GET" | "POST") {
  const csrfError = csrfCheck(req);
  if (csrfError) return csrfError;
  // id fora do formato não chega à API: a rota é pública e o id vai no path
  if (!UUID.test(id)) return NextResponse.json({ detail: "Not Found" }, { status: 404 });
  const headers: Record<string, string> = {};
  for (const name of FORWARDED) {
    const value = req.headers.get(name);
    if (value) headers[name] = value;
  }
  const ip = clientIp(req);
  if (ip) headers["X-Forwarded-For"] = ip;
  // o GET é a verificação do webhook do WhatsApp, com o desafio na query
  const query = method === "GET" ? req.nextUrl.search : "";
  const body = method === "POST" ? await boundedBody(req, WEBHOOK_BODY_LIMIT) : undefined;
  if (body === null) return new NextResponse("Corpo acima do limite", { status: 413 });
  const upstream = await fetch(`${API_URL}/hooks/channels/${id}${query}`, {
    method,
    headers,
    body,
  });
  return new NextResponse(await upstream.arrayBuffer(), {
    status: upstream.status,
    headers: { "Content-Type": upstream.headers.get("content-type") ?? "text/plain" },
  });
}

export async function GET(req: NextRequest, ctx: { params: Promise<{ id: string }> }) {
  return forward(req, (await ctx.params).id, "GET");
}

export async function POST(req: NextRequest, ctx: { params: Promise<{ id: string }> }) {
  return forward(req, (await ctx.params).id, "POST");
}
