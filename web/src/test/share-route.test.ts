// @vitest-environment node
import { NextRequest } from "next/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import { GET as readConversation } from "@/app/api/share/[id]/conversation/route";
import { PUT as comment } from "@/app/api/share/[id]/messages/[runId]/feedback/route";
import { POST as say } from "@/app/api/share/[id]/messages/route";
import { POST as open } from "@/app/api/share/[id]/open/route";
import { proxy } from "@/proxy";

const LINK = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa";
const RUN = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb";
const ctx = (id = LINK) => ({ params: Promise.resolve({ id }) });

function request(path: string, method: string, body?: unknown, headers: HeadersInit = {}) {
  return new NextRequest(`http://painel/api/share/${LINK}/${path}`, {
    method,
    body: body === undefined ? undefined : JSON.stringify(body),
    headers: { host: "painel", ...headers },
  });
}

function stubApi(status: number, body: unknown) {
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

describe("link de teste no painel", () => {
  it("troca a credencial por um cookie httpOnly só daquele link", async () => {
    vi.stubEnv("NODE_ENV", "production");
    const fetchMock = stubApi(200, {
      credential: "visitante.token",
      title: "Teste",
      expires_at: "2030-01-10T00:00:00Z",
      turns: [],
    });
    const response = await open(request("open", "POST", { secret: "abc", password: null }), ctx());

    expect(response.status).toBe(200);
    expect(await response.text()).not.toContain("token");
    const cookie = response.headers.get("set-cookie")!;
    expect(cookie).toContain("automata_share=visitante.token");
    expect(cookie).toContain(`Path=/api/share/${LINK}`);
    expect(cookie).toMatch(/HttpOnly/i);
    expect(cookie).toMatch(/Secure/i);
    expect(cookie).toMatch(/SameSite=strict/i);
    expect(cookie).toContain("10 Jan 2030");
    // o segredo vai no corpo: nunca na URL, que fica no log
    expect(fetchMock.mock.calls[0][0]).toBe(`http://localhost:8000/share/${LINK}/open`);
  });

  it("manda só a credencial do visitante, sem a sessão do painel", async () => {
    const fetchMock = stubApi(200, { run_id: RUN, status: "answered", text: "Oi" });
    const cookies = "automata_token=sessao-do-painel; automata_share=visitante.token";
    await say(request("messages", "POST", { text: "Oi" }, { cookie: cookies }), ctx());
    const headers = fetchMock.mock.calls[0][1].headers as Record<string, string>;
    expect(headers["X-Share-Visitor"]).toBe("visitante.token");
    expect(JSON.stringify(headers)).not.toContain("sessao-do-painel");
  });

  it("comentário responde 204 e vai para a mensagem certa", async () => {
    const fetchMock = stubApi(204, null);
    const response = await comment(
      request(
        `messages/${RUN}/feedback`,
        "PUT",
        { rating: "bad" },
        { cookie: "automata_share=a.b" },
      ),
      { params: Promise.resolve({ id: LINK, runId: RUN }) },
    );
    expect(response.status).toBe(204);
    expect(fetchMock.mock.calls[0][0]).toBe(
      `http://localhost:8000/share/${LINK}/messages/${RUN}/feedback`,
    );
  });

  it("recusa outra origem, id inválido, falta de cookie e corpo grande sem chamar a API", async () => {
    const fetchMock = stubApi(200, {});
    const cookie = "automata_share=a.b";
    const foreign = await say(
      request("messages", "POST", { text: "Oi" }, { cookie, origin: "https://outro.exemplo.com" }),
      ctx(),
    );
    const badId = await open(request("open", "POST", { secret: "a" }), ctx("../../api/v1"));
    const badRun = await comment(request("messages/x/feedback", "PUT", {}, { cookie }), {
      params: Promise.resolve({ id: LINK, runId: "../open" }),
    });
    const anonymous = await readConversation(request("conversation", "GET"), ctx());
    const huge = await say(
      request("messages", "POST", { text: "a".repeat(70_000) }, { cookie }),
      ctx(),
    );
    expect([foreign, badId, badRun, anonymous, huge].map((r) => r.status)).toEqual([
      403, 404, 404, 401, 413,
    ]);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("falha interna da API não chega ao visitante", async () => {
    stubApi(500, { detail: "psycopg: relation agent_run" });
    const response = await say(
      request("messages", "POST", { text: "Oi" }, { cookie: "automata_share=a.b" }),
      ctx(),
    );
    expect(response.status).toBe(502);
    expect(await response.text()).not.toContain("psycopg");
  });

  it("a página abre sem sessão, e as outras continuam pedindo login", async () => {
    const page = await proxy(new NextRequest(`http://painel/teste/${LINK}`));
    expect(page.headers.get("x-middleware-next")).toBe("1");
    const panel = await proxy(new NextRequest("http://painel/testes"));
    expect(panel.headers.get("location")).toBe("http://painel/login");
  });
});
