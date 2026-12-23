// @vitest-environment node
import { NextRequest } from "next/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { GET as readConfig } from "@/app/api/widget/[id]/config/route";
import { GET as readConversation } from "@/app/api/widget/[id]/conversation/route";
import { PUT as rate } from "@/app/api/widget/[id]/messages/[messageId]/feedback/route";
import { POST as say } from "@/app/api/widget/[id]/messages/route";
import { POST as openSession } from "@/app/api/widget/[id]/session/route";
import { GET as readPage } from "@/app/widget/[id]/route";
import { proxy } from "@/proxy";

const CHANNEL = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const MESSAGE = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb";
const SITE = "https://www.exemplo.com";
const PANEL = "https://painel.exemplo.com";
const PANEL_COOKIE = "automata_token=sessao-do-painel";
const FRAME = {
  title: 'Fale <b>com</b> "a gente"',
  color: "#1d4ed8",
  text_color: "#ffffff",
  position: "right",
  origins: [SITE, "https://loja.exemplo.com"],
  ticket: "prova-de-origem",
};
const ctx = (id = CHANNEL) => ({ params: Promise.resolve({ id }) });

function request(
  url: string,
  init: { method?: string; body?: string; headers?: HeadersInit } = {},
) {
  return new NextRequest(url, {
    ...init,
    headers: { host: "painel.exemplo.com", "x-forwarded-proto": "https", ...init.headers },
  });
}

function stubApi(status: number, body?: unknown) {
  const fetchMock = vi.fn<(url: string, init: RequestInit) => Promise<Response>>(async () =>
    status === 204 ? new Response(null, { status }) : Response.json(body, { status }),
  );
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe("página do iframe", () => {
  const open = (headers: HeadersInit = { referer: `${SITE}/` }, id = CHANNEL) =>
    readPage(request(`${PANEL}/widget/${id}`, { headers }), ctx(id));

  const denied = (response: Response) => {
    expect(response.headers.get("x-frame-options")).toBe("DENY");
    expect(response.headers.get("content-security-policy")).toContain("frame-ancestors 'none'");
  };

  it("canal ligado é enquadrado só pelos sites dele, com CSP próprio", async () => {
    const api = stubApi(200, FRAME);
    const response = await open();
    expect(response.status).toBe(200);
    const csp = response.headers.get("content-security-policy")!;
    expect(csp).toContain(`frame-ancestors ${SITE} https://loja.exemplo.com;`);
    expect(csp).toContain("default-src 'none'");
    expect(csp).toContain(`connect-src ${PANEL}/api/widget/${CHANNEL}/;`);
    expect(csp).not.toContain("unsafe");
    expect(response.headers.get("x-frame-options")).toBeNull();
    expect(response.headers.get("cache-control")).toBe("no-store");
    expect(JSON.parse(String(api.mock.calls[0][1].body))).toEqual({ origin: SITE });
  });

  it("nada do canal vira marcação, e não há script nem estilo inline", async () => {
    stubApi(200, FRAME);
    const page = await (await open()).text();
    expect(page).toContain("Fale &lt;b&gt;com&lt;/b&gt; &quot;a gente&quot;");
    expect(page).not.toContain("<b>");
    expect(page).not.toMatch(/ style=|<style|<script>| on\w+=/);
  });

  it("a sessão do painel não é lida nem repassada", async () => {
    const api = stubApi(200, FRAME);
    const response = await open({ referer: `${SITE}/`, cookie: PANEL_COOKIE });
    expect(JSON.stringify(api.mock.calls)).not.toContain("sessao-do-painel");
    expect(await response.text()).not.toContain("sessao-do-painel");
    expect(response.headers.get("set-cookie")).toBeNull();
  });

  it.each([
    ["canal inexistente, desligado ou site fora da lista", 404, { detail: { code: "x" } }],
    ["API com erro", 500, { detail: "stack trace" }],
    ["API no limite", 429, { detail: { code: "slow_down" } }],
  ])("%s: ninguém enquadra", async (_, status, body) => {
    stubApi(status, body);
    const response = await open();
    expect(response.status).toBe(404);
    denied(response);
    expect(await response.text()).not.toContain("stack");
  });

  it("API fora do ar, sem Referer ou id torto: ninguém enquadra", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("fora")));
    denied(await open());
    const api = stubApi(200, FRAME);
    denied(await open({}));
    denied(await open({ referer: "isto não é um endereço" }));
    denied(await open({ referer: `${SITE}/` }, "../configs"));
    denied(await open({ referer: `${SITE}/` }, CHANNEL.toUpperCase()));
    expect(api).not.toHaveBeenCalled();
  });

  it("origem estranha vinda do banco não acrescenta diretiva", async () => {
    stubApi(200, { ...FRAME, origins: [`${SITE}; script-src *`, "*", "https://*.exemplo.com"] });
    denied(await open());
  });

  it("cabeçalho Host adulterado não abre o connect-src", async () => {
    stubApi(200, FRAME);
    const response = await open({ referer: `${SITE}/`, host: "x.net; script-src *" });
    expect(response.headers.get("content-security-policy") ?? "").not.toContain("script-src *");
  });
});

describe("proxy do painel", () => {
  const through = (path: string) => proxy(request(`${PANEL}${path}`));

  it("só o endereço exato da página e dos arquivos passa sem login", async () => {
    for (const path of [
      `/widget/${CHANNEL}`,
      "/widget.js",
      "/widget-chat.js",
      "/widget-chat.css",
    ]) {
      const response = await through(path);
      expect(response.headers.get("x-middleware-next"), path).toBe("1");
    }
  });

  it("caminho parecido do prefixo responde 404 e não é enquadrado", async () => {
    for (const path of [
      "/widget",
      "/widget/",
      "/widget/canais",
      `/widget/${CHANNEL}/canais`,
      `/widget/${CHANNEL}x`,
      `/WIDGET/${CHANNEL}`,
      `/widget/${CHANNEL.toUpperCase()}`,
      `/widget/${CHANNEL}%2f..%2fcanais`,
    ]) {
      const response = await through(path);
      expect(response.status, path).toBe(404);
      expect(response.headers.get("x-frame-options"), path).toBe("DENY");
      expect(response.headers.get("content-security-policy"), path).toContain(
        "frame-ancestors 'none'",
      );
    }
  });

  it("as outras páginas continuam pedindo login", async () => {
    for (const path of ["/", "/canais", "/widgets", "/widget.json", "/widget.js.map"]) {
      const response = await through(path);
      expect(response.headers.get("location"), path).toContain("/login");
    }
  });
});

describe("configuração do botão", () => {
  const read = (headers: HeadersInit) =>
    readConfig(request(`${PANEL}/api/widget/${CHANNEL}/config`, { headers }), ctx());

  it("só o site da lista lê, sem a prova de origem", async () => {
    stubApi(200, FRAME);
    const response = await read({ origin: SITE });
    expect(response.headers.get("access-control-allow-origin")).toBe(SITE);
    expect(response.headers.get("access-control-allow-credentials")).toBeNull();
    expect(response.headers.get("vary")).toBe("Origin");
    expect(response.headers.get("cache-control")).toContain("max-age=300");
    expect(Object.keys(await response.json())).toEqual([
      "title",
      "color",
      "text_color",
      "position",
    ]);
  });

  it("site fora da lista ou sem Origin não recebe nada", async () => {
    stubApi(404, { detail: { code: "unavailable" } });
    const response = await read({ origin: "https://mal.exemplo.net" });
    expect(response.status).toBe(404);
    expect(response.headers.get("access-control-allow-origin")).toBeNull();
    expect((await read({})).status).toBe(404);
  });
});

describe("chamadas da página do chat", () => {
  const api = `${PANEL}/api/widget/${CHANNEL}`;
  const post = (headers: HeadersInit) =>
    say(request(`${api}/messages`, { method: "POST", body: '{"text":"oi"}', headers }), ctx());

  it("repassa a credencial no cabeçalho e nunca o cookie do painel", async () => {
    const upstream = stubApi(202, { ended: false });
    const response = await post({
      origin: PANEL,
      "x-widget-visitor": "visitante.token",
      cookie: PANEL_COOKIE,
      authorization: "Bearer token-do-painel",
    });
    expect(response.status).toBe(202);
    const [url, init] = upstream.mock.calls[0];
    expect(url).toMatch(new RegExp(`/widget/${CHANNEL}/messages$`));
    expect(init.headers).toMatchObject({ "X-Widget-Visitor": "visitante.token" });
    expect(JSON.stringify(init)).not.toMatch(/sessao-do-painel|token-do-painel/);
    expect(response.headers.get("set-cookie")).toBeNull();
  });

  it("escrita de outra origem, ou sem dizer a origem, é recusada", async () => {
    const upstream = stubApi(202, { ended: false });
    for (const headers of [{ origin: SITE }, { origin: "null" }, {}] as HeadersInit[]) {
      expect((await post({ ...headers, "x-widget-visitor": "v.t" })).status).toBe(403);
    }
    const opened = await openSession(
      request(`${api}/session`, { method: "POST", body: "{}", headers: { origin: SITE } }),
      ctx(),
    );
    expect(opened.status).toBe(403);
    expect(upstream).not.toHaveBeenCalled();
  });

  it("nenhuma resposta libera leitura para outro site", async () => {
    stubApi(200, { messages: [] });
    const response = await readConversation(
      request(`${api}/conversation`, { headers: { origin: SITE } }),
      ctx(),
    );
    expect(response.headers.get("access-control-allow-origin")).toBeNull();
    expect(response.headers.get("cache-control")).toBe("no-store");
  });

  it("erro interno da API não chega ao visitante", async () => {
    stubApi(500, { detail: "psycopg.OperationalError em 10.0.0.3" });
    const response = await post({ origin: PANEL });
    expect(response.status).toBe(502);
    expect(await response.text()).not.toContain("psycopg");
  });

  it("id torto e corpo grande demais param no painel", async () => {
    const upstream = stubApi(204);
    const rated = (messageId: string) =>
      rate(request(`${api}/messages/x/feedback`, { method: "PUT", headers: { origin: PANEL } }), {
        params: Promise.resolve({ id: CHANNEL, messageId }),
      });
    expect((await rated("../../session")).status).toBe(404);
    expect((await rated(MESSAGE)).status).toBe(204);
    expect(upstream).toHaveBeenCalledTimes(1);
    const large = await say(
      request(`${api}/messages`, {
        method: "POST",
        body: "a".repeat(70_000),
        headers: { origin: PANEL },
      }),
      ctx(),
    );
    expect(large.status).toBe(413);
  });
});
