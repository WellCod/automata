import { NextRequest, NextResponse } from "next/server";

import { API_URL, forwardHeaders } from "@/lib/bff/oidc";
import { setSessionCookie } from "@/lib/bff/session-cookie";

// aceite do convite: a conta nasce com a senha da pessoa, que já entra (ADR-0058)
export async function POST(req: NextRequest) {
  const body = (await req.json().catch(() => ({}))) as {
    token?: unknown;
    new_password?: unknown;
  };
  const upstream = await fetch(`${API_URL}/api/v1/auth/invite/accept`, {
    method: "POST",
    headers: forwardHeaders(req),
    body: JSON.stringify({ token: body.token, new_password: body.new_password }),
  });
  const accepted = (await upstream.json().catch(() => ({}))) as {
    access_token?: string;
    detail?: unknown;
  };
  if (!upstream.ok || !accepted.access_token) {
    return NextResponse.json({ detail: accepted.detail }, { status: upstream.status });
  }
  const response = NextResponse.json({ ok: true });
  setSessionCookie(response, accepted.access_token);
  return response;
}
