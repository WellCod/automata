import { errors, importSPKI, type JWTPayload, jwtVerify } from "jose";
import { NextRequest, NextResponse } from "next/server";

const ALG = "RS256";
const AUDIENCE = process.env.JWT_AUDIENCE ?? "automata";
const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);

// CSRF por Origin (PR 44): mutação cuja Origin não é o host do painel volta 403.
// Sem Origin passa, porque o navegador manda o cabeçalho nas requisições de mutação;
// quem chega sem ele não é um formulário de outro site carregando o cookie da sessão.
export function csrfCheck(req: NextRequest): NextResponse | null {
  if (SAFE_METHODS.has(req.method)) return null;
  const origin = req.headers.get("origin");
  if (!origin) return null;
  const host = req.headers.get("host");
  try {
    if (new URL(origin).host !== host) {
      return new NextResponse("Origem não permitida", { status: 403 });
    }
  } catch {
    return new NextResponse("Origem inválida", { status: 403 });
  }
  return null;
}

// Atual primeiro; a anterior só existe durante a rotação da chave (ADR-0026)
async function getPublicKeys() {
  const current = process.env.JWT_PUBLIC_KEY;
  if (!current) throw new Error("JWT_PUBLIC_KEY não definida");
  const previous = process.env.JWT_PREVIOUS_PUBLIC_KEY;
  const pemKeys = previous ? [current, previous] : [current];
  return Promise.all(pemKeys.map((pem) => importSPKI(pem, ALG)));
}

// Só assinatura inválida passa para a próxima chave; vencido falha na chave certa
export async function verifyToken(token: string): Promise<JWTPayload> {
  const keys = await getPublicKeys();
  for (const [index, key] of keys.entries()) {
    try {
      const { payload } = await jwtVerify(token, key, { audience: AUDIENCE });
      return payload;
    } catch (err) {
      const isLastKey = index === keys.length - 1;
      if (isLastKey || !(err instanceof errors.JWSSignatureVerificationFailed)) throw err;
    }
  }
  throw new Error("nenhuma chave pública");
}
