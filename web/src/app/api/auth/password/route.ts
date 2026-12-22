import { NextRequest, NextResponse } from "next/server";

import { clientIp } from "@/lib/bff/client-ip";
import { setSessionCookie } from "@/lib/bff/session-cookie";

const API_URL = process.env.AUTOMATA_API_URL ?? "http://localhost:8000";

// troca pela própria pessoa (ADR-0045): a API corta as outras sessões e devolve o token novo
export async function POST(req: NextRequest) {
  const token = req.cookies.get("automata_token")?.value;
  if (!token) return new NextResponse("Não autorizado", { status: 401 });

  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    Authorization: `Bearer ${token}`,
  };
  const ip = clientIp(req);
  if (ip) headers["X-Forwarded-For"] = ip;
  const upstream = await fetch(`${API_URL}/api/v1/me/password`, {
    method: "POST",
    headers,
    body: JSON.stringify(await req.json()),
  });
  const passwordBody = (await upstream.json().catch(() => ({}))) as {
    access_token?: string;
    detail?: unknown;
  };
  if (!upstream.ok || !passwordBody.access_token) {
    return NextResponse.json({ detail: passwordBody.detail }, { status: upstream.status });
  }
  const response = NextResponse.json({ ok: true });
  setSessionCookie(response, passwordBody.access_token);
  return response;
}
