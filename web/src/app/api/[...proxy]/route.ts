import { NextRequest, NextResponse } from "next/server";

import { bodyLimit, boundedBody, proxyPath } from "@/lib/bff/body";
import { clientIp, FORWARDING_HEADERS } from "@/lib/bff/client-ip";
import { csrfCheck, verifyToken } from "@/lib/bff/request-auth";

const API_URL = process.env.AUTOMATA_API_URL ?? "http://localhost:8000";

// 401 com o cookie apagado: o painel trata como sessão encerrada e volta ao login
function expiredResponse(): NextResponse {
  const response = new NextResponse("Sessão expirada", { status: 401 });
  response.cookies.delete("automata_token");
  return response;
}

/** Repassa a chamada do painel à API, trocando o cookie de sessão pelo Bearer. */
async function forward(req: NextRequest, segments: string[]): Promise<NextResponse> {
  const token = req.cookies.get("automata_token")?.value;
  if (!token) {
    return new NextResponse("Não autorizado", { status: 401 });
  }

  const csrfError = csrfCheck(req);
  if (csrfError) return csrfError;
  try {
    await verifyToken(token);
  } catch {
    return expiredResponse();
  }

  const apiPath = proxyPath(segments);
  if (apiPath === null) {
    return new NextResponse("Não encontrado", { status: 404 });
  }
  const body = req.body ? await boundedBody(req, bodyLimit(apiPath, req.method)) : undefined;
  if (body === null) return new NextResponse("Corpo acima do limite", { status: 413 });
  const target = `${API_URL}/${apiPath}${req.nextUrl.search}`;

  const headers = new Headers(req.headers);
  headers.set("Authorization", `Bearer ${token}`);
  headers.delete("host");
  headers.delete("content-length");
  // O cookie de sessão já virou Authorization; a API não precisa dele
  headers.delete("cookie");
  // o IP de rate limit não pode vir do navegador (ver lib/bff/client-ip.ts)
  for (const name of FORWARDING_HEADERS) headers.delete(name);
  // o que a borda apurou vai no lugar: sem ele, a trilha grava o IP do próprio painel
  const ip = clientIp(req);
  if (ip) headers.set("X-Forwarded-For", ip);

  const upstream = await fetch(target, {
    method: req.method,
    headers,
    body,
  });

  // a API recusou o token (revogado no logout, usuário removido, sessão cortada)
  if (upstream.status === 401) {
    return expiredResponse();
  }

  return new NextResponse(upstream.body, {
    status: upstream.status,
    headers: upstream.headers,
  });
}

type RouteContext = { params: Promise<{ proxy: string[] }> };

export async function GET(req: NextRequest, ctx: RouteContext) {
  return forward(req, (await ctx.params).proxy);
}
export async function POST(req: NextRequest, ctx: RouteContext) {
  return forward(req, (await ctx.params).proxy);
}
export async function PUT(req: NextRequest, ctx: RouteContext) {
  return forward(req, (await ctx.params).proxy);
}
export async function PATCH(req: NextRequest, ctx: RouteContext) {
  return forward(req, (await ctx.params).proxy);
}
export async function DELETE(req: NextRequest, ctx: RouteContext) {
  return forward(req, (await ctx.params).proxy);
}
