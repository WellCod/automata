// @vitest-environment node
import { NextRequest } from "next/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import { POST as acceptInvite } from "@/app/api/auth/invite/route";
import { POST as login } from "@/app/api/auth/login/route";
import { POST as renew } from "@/app/api/auth/renew/route";
import { proxy } from "@/proxy";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function post(path: string, body?: unknown, headers: Record<string, string> = {}) {
  return new NextRequest(`http://painel${path}`, {
    method: "POST",
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

const cookie = { cookie: "automata_token=velho" };

describe("POST /api/auth/renew", () => {
  it("grava o token novo só no cookie, nunca no corpo", async () => {
    const fetchMock = vi.fn().mockResolvedValue(json({ access_token: "novo" }));
    vi.stubGlobal("fetch", fetchMock);
    const res = await renew(post("/api/auth/renew", undefined, cookie));
    expect(res.status).toBe(204);
    expect(await res.text()).toBe("");
    expect(res.cookies.get("automata_token")?.value).toBe("novo");
    expect(res.headers.get("set-cookie")).toMatch(/HttpOnly/i);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("http://localhost:8000/api/v1/auth/session/renew");
    expect(init.headers.Authorization).toBe("Bearer velho");
  });

  it.each([
    ["o token atual ainda serve", json({ access_token: null }), 204],
    ["o token não é renovável", json({ detail: "x" }, 409), 204],
    ["a sessão acabou", json({ detail: "x" }, 401), 401],
    ["a API falhou", json({ detail: "x" }, 503), 502],
  ])("não mexe no cookie quando %s", async (_, upstream, status) => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(upstream));
    const res = await renew(post("/api/auth/renew", undefined, cookie));
    expect(res.status).toBe(status);
    // o cookie pode já ser de um login feito em outra aba: apagar derrubaria a sessão nova
    expect(res.headers.get("set-cookie")).toBeNull();
  });

  it("API fora do ar não derruba a sessão", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("ECONNREFUSED")));
    const res = await renew(post("/api/auth/renew", undefined, cookie));
    expect(res.status).toBe(502);
    expect(res.headers.get("set-cookie")).toBeNull();
  });

  it("sem cookie não chama a API", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    expect((await renew(post("/api/auth/renew"))).status).toBe(401);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("outro site não renova a sessão da pessoa", async () => {
    const res = await proxy(
      post("/api/auth/renew", undefined, {
        ...cookie,
        host: "painel",
        origin: "https://atacante.example.com",
      }),
    );
    expect(res.status).toBe(403);
  });
});

describe("POST /api/auth/invite", () => {
  it("cria a conta e já grava a sessão", async () => {
    const fetchMock = vi.fn().mockResolvedValue(json({ access_token: "tok" }));
    vi.stubGlobal("fetch", fetchMock);
    const res = await acceptInvite(
      post("/api/auth/invite", { token: "segredo", new_password: "x", role: "owner" }),
    );
    expect(await res.json()).toEqual({ ok: true });
    expect(res.cookies.get("automata_token")?.value).toBe("tok");
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("http://localhost:8000/api/v1/auth/invite/accept");
    expect(JSON.parse(init.body)).toEqual({ token: "segredo", new_password: "x" });
  });

  it("link recusado devolve o motivo sem cookie", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json({ detail: "Convite inválido" }, 400)));
    const res = await acceptInvite(post("/api/auth/invite", { token: "x", new_password: "y" }));
    expect(res.status).toBe(400);
    expect(await res.json()).toEqual({ detail: "Convite inválido" });
    expect(res.headers.get("set-cookie")).toBeNull();
  });

  it("a página abre sem sessão", async () => {
    const res = await proxy(new NextRequest("http://painel/convite"));
    expect(res.headers.get("location")).toBeNull();
  });
});

it("login leva o navegador da pessoa à API, para a lista de sessões", async () => {
  const fetchMock = vi.fn().mockResolvedValue(json({ access_token: "t" }));
  vi.stubGlobal("fetch", fetchMock);
  await login(
    post(
      "/api/auth/login",
      { email: "a@exemplo.com", password: "x" },
      { "user-agent": "Firefox/1" },
    ),
  );
  expect(fetchMock.mock.calls[0][1].headers["User-Agent"]).toBe("Firefox/1");
});
