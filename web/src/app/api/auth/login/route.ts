import { NextRequest, NextResponse } from "next/server";

import { API_URL, forwardHeaders } from "@/lib/bff/oidc";
import { setSessionCookie } from "@/lib/bff/session-cookie";

function seeOther(location: string): NextResponse {
  return new NextResponse(null, {
    status: 303,
    headers: { Location: location, "Cache-Control": "no-store" },
  });
}

export async function POST(req: NextRequest) {
  const nativeForm =
    req.headers.get("content-type")?.split(";", 1)[0] === "application/x-www-form-urlencoded";

  try {
    const form = nativeForm ? await req.formData() : null;
    const body = form
      ? { email: form.get("email"), password: form.get("password") }
      : await req.json();

    const upstream = await fetch(API_URL + "/api/v1/auth/login", {
      method: "POST",
      // Sem o IP do cliente todo login chega com o do BFF e o rate limit vira global.
      headers: forwardHeaders(req),
      body: JSON.stringify(body),
    });

    const loginBody = (await upstream.json()) as {
      access_token?: string;
      must_change_password?: boolean;
    };

    if (!upstream.ok) {
      if (!nativeForm) return NextResponse.json(loginBody, { status: upstream.status });
      if (upstream.status === 429) return seeOther("/login?login_erro=limite");
      return seeOther(
        upstream.status >= 500 ? "/login?login_erro=conexao" : "/login?login_erro=credenciais",
      );
    }

    if (!loginBody.access_token) throw new Error("Resposta de login sem token");
    const mustChangePassword = !!loginBody.must_change_password;
    const response = nativeForm
      ? seeOther(mustChangePassword ? "/trocar-senha?obrigatoria=1" : "/")
      : NextResponse.json({ ok: true, must_change_password: mustChangePassword });
    setSessionCookie(response, loginBody.access_token);
    return response;
  } catch {
    if (nativeForm) return seeOther("/login?login_erro=conexao");
    return NextResponse.json({ detail: "Não foi possível concluir o login." }, { status: 502 });
  }
}
