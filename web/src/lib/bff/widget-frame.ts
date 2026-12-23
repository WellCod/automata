// Endereços do chat do site (ADR-0060), lidos pelo next.config, pelo proxy e pela página.
// Sem import do Next: o next.config carrega este arquivo antes do build.

const UUID_PATTERN = "[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}";

export const WIDGET_PAGE_PATTERN = `widget/${UUID_PATTERN}`;

const WIDGET_PAGE = new RegExp(`^/${WIDGET_PAGE_PATTERN}$`);
const CHANNEL_ID = new RegExp(`^${UUID_PATTERN}$`);

// script que o cliente cola no site e os dois arquivos que a página do iframe carrega
export const WIDGET_FILES = ["/widget.js", "/widget-chat.js", "/widget-chat.css"];

export const isWidgetPage = (pathname: string): boolean => WIDGET_PAGE.test(pathname);
export const isChannelId = (id: string): boolean => CHANNEL_ID.test(id);

const COMMON = {
  "X-Content-Type-Options": "nosniff",
  "X-Robots-Tag": "noindex, nofollow",
  "Cache-Control": "no-store",
  "Referrer-Policy": "no-referrer",
  "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
  ...(process.env.NODE_ENV === "production"
    ? { "Strict-Transport-Security": "max-age=31536000; includeSubDomains" }
    : {}),
};

/** Resposta que nenhum site enquadra: a de todo caso que não é um canal ligado. */
export const DENY_FRAME: Record<string, string> = {
  ...COMMON,
  "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
  "X-Frame-Options": "DENY",
};

// só o que cabe numa origem: um valor estranho no banco não acrescenta diretiva ao CSP
const ORIGIN = /^https?:\/\/[a-z0-9.-]+(:[0-9]{1,5})?$/;

/**
 * Cabeçalhos da página do canal ligado: só os sites dele a enquadram.
 *
 * O `X-Frame-Options` sai porque não sabe listar origens. O `sandbox` do CSP vale mesmo se o
 * site montar o iframe sem o atributo: a página não navega a janela de fora nem baixa nada.
 */
export function allowFrame(origins: string[], apiPrefix: string): Record<string, string> {
  const ancestors = origins.filter((origin) => ORIGIN.test(origin));
  if (ancestors.length === 0) return DENY_FRAME;
  return {
    ...COMMON,
    "Content-Security-Policy": [
      "default-src 'none'",
      "script-src 'self'",
      "style-src 'self'",
      // só as rotas deste canal: a página não alcança o resto do painel
      `connect-src ${apiPrefix}`,
      "base-uri 'none'",
      "form-action 'none'",
      `frame-ancestors ${ancestors.join(" ")}`,
      "sandbox allow-scripts allow-same-origin allow-forms allow-popups allow-popups-to-escape-sandbox",
    ].join("; "),
  };
}
