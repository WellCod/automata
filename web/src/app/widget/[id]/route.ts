import type { NextRequest } from "next/server";

import { publicUrl } from "@/lib/bff/oidc";
import { openFrame } from "@/lib/bff/widget";
import { allowFrame, DENY_FRAME } from "@/lib/bff/widget-frame";

const ENTITIES: Record<string, string> = {
  "&": "&amp;",
  "<": "&lt;",
  ">": "&gt;",
  '"': "&quot;",
  "'": "&#39;",
};
const escapeHtml = (text: string) => text.replace(/[&<>"']/g, (char) => ENTITIES[char]);

function originOf(url: string | null): string | null {
  try {
    return url ? new URL(url).origin : null;
  } catch {
    return null;
  }
}

/** Endereço público do painel; null com um Host que não forma endereço. */
function panelOrigin(req: NextRequest): string | null {
  try {
    return publicUrl(req, "/").origin;
  } catch {
    return null;
  }
}

function html(body: string, headers: Record<string, string>, status = 200) {
  return new Response(`<!doctype html><html lang="pt-BR">${body}</html>`, {
    status,
    headers: { ...headers, "Content-Type": "text/html; charset=utf-8" },
  });
}

/**
 * Página do iframe do chat do site (ADR-0060), a única do painel que outro site enquadra.
 *
 * HTML próprio, sem o layout do painel: não carrega o código dele nem depende de script
 * inline, então o CSP pode ser bem mais fechado. O site que a abriu vem no `Referer`, que o
 * script do cliente pede só com a origem. O cookie de quem está logado no painel, se o
 * navegador o mandar, não é lido.
 */
export async function GET(req: NextRequest, ctx: { params: Promise<{ id: string }> }) {
  const { id } = await ctx.params;
  const site = originOf(req.headers.get("referer"));
  const panel = panelOrigin(req);
  const frame = site && panel ? await openFrame(req, id, site) : null;
  // canal que não existe, desligado, site fora da lista ou API fora do ar: ninguém enquadra
  if (!site || !frame)
    return html(
      "<head><title>Atendimento</title></head><body><p>Este atendimento não está disponível.</p></body>",
      DENY_FRAME,
      404,
    );
  const attributes = Object.entries({
    channel: id,
    site,
    ticket: frame.ticket,
    color: frame.color,
    "text-color": frame.text_color,
  })
    .map(([name, value]) => `data-${name}="${escapeHtml(value)}"`)
    .join(" ");
  const title = escapeHtml(frame.title);
  return html(
    `<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${title}</title>
<link rel="stylesheet" href="/widget-chat.css">
<script src="/widget-chat.js" defer></script>
</head>
<body ${attributes}>
<header>
<h1>${title}</h1>
<button type="button" id="close" aria-label="Fechar conversa">&#10005;</button>
</header>
<p class="notice">Você fala com um assistente automático, com inteligência artificial. Ele pode errar.</p>
<main id="log" tabindex="0" aria-label="Mensagens">
<ol id="messages" role="log" aria-live="polite"></ol>
<p id="typing" role="status" hidden>Escrevendo…</p>
<div id="problem" role="alert"></div>
</main>
<form id="form">
<label for="text" class="visually-hidden">Sua mensagem</label>
<textarea id="text" rows="1" maxlength="4000" placeholder="Escreva sua mensagem" disabled></textarea>
<button type="submit" id="send" disabled>Enviar</button>
</form>
<details>
<summary>Seus dados</summary>
<p>Para pedir a cópia ou a exclusão desta conversa, informe este código à empresa:</p>
<p><code id="code"></code></p>
</details>
<noscript><p>Ative o JavaScript para conversar.</p></noscript>
</body>`,
    allowFrame(frame.origins, `${panel}/api/widget/${id}/`),
  );
}
