import { type JWTPayload } from "jose";
import { NextRequest, NextResponse } from "next/server";

import { csrfCheck, verifyToken } from "@/lib/bff/request-auth";
import { DENY_FRAME, isWidgetPage, WIDGET_FILES } from "@/lib/bff/widget-frame";

export { verifyToken };

// páginas abertas sem sessão: login, recuperação de senha (ADR-0045), convite (ADR-0058) e
// link de teste (ADR-0059), em que o segredo do endereço é a entrada
const PUBLIC_PAGES = ["/login", "/esqueci-senha", "/redefinir-senha", "/convite", "/teste/"];

// Proxy do Next (antigo middleware): roda antes de toda página e de toda rota do BFF.
// Rotas do BFF e webhooks validam no próprio handler e leem o corpo sem a cópia do Proxy.
export async function proxy(req: NextRequest) {
  const { pathname } = req.nextUrl;

  const csrfError = csrfCheck(req);
  if (csrfError) return csrfError;

  // chat do site (ADR-0060): a página decide os próprios cabeçalhos de enquadramento, então
  // só o endereço exato chega nela. O resto do prefixo, em qualquer caixa, para aqui
  if (/^\/widget(\/|$)/i.test(pathname) && !isWidgetPage(pathname)) {
    return new NextResponse("Não encontrado", { status: 404, headers: DENY_FRAME });
  }
  if (isWidgetPage(pathname) || WIDGET_FILES.includes(pathname)) return NextResponse.next();

  if (
    PUBLIC_PAGES.some((page) => pathname.startsWith(page)) ||
    pathname.startsWith("/api/auth/") ||
    // monitor externo da instância (OPS-05)
    pathname === "/api/health"
  ) {
    return NextResponse.next();
  }
  const token = req.cookies.get("automata_token")?.value;

  if (!token) {
    return NextResponse.redirect(new URL("/login", req.url));
  }

  let claims: JWTPayload;
  try {
    claims = await verifyToken(token);
  } catch {
    // token vencido, de outra chave ou adulterado: o cookie sai para o login não voltar aqui
    const response = NextResponse.redirect(new URL("/login", req.url));
    response.cookies.delete("automata_token");
    return response;
  }

  // senha provisória: o token não tem scope e só serve para a troca
  if (
    claims.must_change_password === true &&
    !pathname.startsWith("/trocar-senha") &&
    !pathname.startsWith("/api/")
  ) {
    return NextResponse.redirect(new URL("/trocar-senha?obrigatoria=1", req.url));
  }

  return NextResponse.next();
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|favicon.ico|hooks/channels/|api/(?!auth/|health$)).*)"],
};
