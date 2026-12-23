import { NextRequest, NextResponse } from "next/server";

import { API_URL, forwardHeaders } from "@/lib/bff/oidc";
import { setSessionCookie } from "@/lib/bff/session-cookie";

// Renovação da sessão em uso (ADR-0058). O token novo vai só para o cookie httpOnly: a
// resposta não o leva, então o JavaScript da página nunca o vê.
// Nenhuma recusa apaga o cookie: ele já pode ser de um login feito em outra aba.
export async function POST(req: NextRequest) {
  const token = req.cookies.get("automata_token")?.value;
  if (!token) return new NextResponse(null, { status: 401 });

  let upstream: Response;
  try {
    upstream = await fetch(`${API_URL}/api/v1/auth/session/renew`, {
      method: "POST",
      headers: { ...forwardHeaders(req), Authorization: `Bearer ${token}` },
      cache: "no-store",
    });
  } catch {
    return new NextResponse(null, { status: 502 });
  }
  // 409: token que não se renova, como o de antes da atualização; vale até vencer
  if (upstream.status === 409) return new NextResponse(null, { status: 204 });
  if (upstream.status === 401) return new NextResponse(null, { status: 401 });
  if (!upstream.ok) return new NextResponse(null, { status: 502 });

  const { access_token: renewed } = (await upstream.json()) as { access_token: string | null };
  const response = new NextResponse(null, { status: 204 });
  if (renewed) setSessionCookie(response, renewed);
  return response;
}
