import { NextRequest, NextResponse } from "next/server";

import { API_URL, forwardHeaders } from "@/lib/bff/oidc";
import { setSessionCookie } from "@/lib/bff/session-cookie";

// senha nova pelo link do e-mail; com sucesso a pessoa já entra (ADR-0045)
export async function POST(req: NextRequest) {
  const body = (await req.json().catch(() => ({}))) as {
    token?: unknown;
    new_password?: unknown;
  };
  const upstream = await fetch(`${API_URL}/api/v1/auth/password/reset`, {
    method: "POST",
    headers: forwardHeaders(req),
    body: JSON.stringify({ token: body.token, new_password: body.new_password }),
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
