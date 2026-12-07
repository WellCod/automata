import { NextResponse } from "next/server";

import { API_URL } from "@/lib/bff/oidc";

// Marca da instância (nome, logo e cotação) é pública: aparece no login, antes da sessão. O
// proxy genérico não serve aqui porque exige o cookie e recusa as rotas de autenticação.
export async function GET() {
  try {
    const upstream = await fetch(`${API_URL}/api/v1/auth/instance`, {
      cache: "no-store",
      signal: AbortSignal.timeout(5000),
    });
    if (!upstream.ok) return NextResponse.json({ error: "indisponível" }, { status: 502 });
    return NextResponse.json(await upstream.json());
  } catch {
    return NextResponse.json({ error: "indisponível" }, { status: 502 });
  }
}
