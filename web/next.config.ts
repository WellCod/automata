import type { NextConfig } from "next";

import { WIDGET_FILES, WIDGET_PAGE_PATTERN } from "./src/lib/bff/widget-frame";

const isDev = process.env.NODE_ENV !== "production";

// 'unsafe-inline' em script-src: o App Router injeta scripts inline de
// hidratação; trocar por nonce exige gerar o CSP por request no proxy e tornar
// todas as páginas dinâmicas. 'unsafe-eval' só em dev (React Refresh).
const contentSecurityPolicy = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline'${isDev ? " 'unsafe-eval'" : ""}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
  "font-src 'self' data:",
  "connect-src 'self'",
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join("; ");

const securityHeaders = [
  { key: "Content-Security-Policy", value: contentSecurityPolicy },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "X-XSS-Protection", value: "1; mode=block" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
  ...(isDev
    ? []
    : [{ key: "Strict-Transport-Security", value: "max-age=31536000; includeSubDomains" }]),
];

const nextConfig: NextConfig = {
  output: "standalone",
  experimental: {
    // o proxy guarda o corpo em memória e corta em 10 MB por padrão: upload de base de
    // conhecimento (até KNOWLEDGE_MAX_UPLOAD_MB na API, 20 MB) chegaria truncado
    // Uploads e webhooks passam por handlers com seus próprios limites.
    proxyClientMaxBodySize: "1mb",
  },
  async headers() {
    return [
      {
        // tudo menos a página do chat do site (ADR-0060), que responde com os próprios
        // cabeçalhos: repetidos aqui, o navegador aplicaria os dois e negaria sempre
        source: `/((?!${WIDGET_PAGE_PATTERN}$).*)`,
        headers: securityHeaders,
      },
      ...WIDGET_FILES.map((file) => ({
        source: file,
        headers: [
          // sem hash no nome: o site pega a versão nova em minutos, sem mudar o trecho colado
          {
            key: "Cache-Control",
            value: "public, max-age=300, stale-while-revalidate=86400",
          },
          // o site do cliente carrega o script de outra origem
          { key: "Cross-Origin-Resource-Policy", value: "cross-origin" },
        ],
      })),
      {
        // link de teste (ADR-0059): fora dos buscadores, e o endereço não vai no Referer
        source: "/teste/:path*",
        headers: [
          { key: "X-Robots-Tag", value: "noindex, nofollow" },
          { key: "Referrer-Policy", value: "no-referrer" },
        ],
      },
    ];
  },
};

export default nextConfig;
