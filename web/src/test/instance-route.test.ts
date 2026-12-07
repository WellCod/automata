// @vitest-environment node
import { NextRequest } from "next/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import { GET } from "@/app/api/auth/instance/route";
import { proxy } from "@/proxy";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("marca da instância no BFF", () => {
  it("abre sem sessão e busca a rota /api/v1/auth/instance da API", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue(
        new Response(JSON.stringify({ app_name: "Acme", app_logo: null, brl_per_usd: 5.4 })),
      );
    vi.stubGlobal("fetch", fetchMock);

    const open = await proxy(new NextRequest("http://painel/api/auth/instance"));
    expect(open.headers.get("location")).toBeNull();

    const res = await GET();
    expect(res.status).toBe(200);
    expect(await res.json()).toEqual({ app_name: "Acme", app_logo: null, brl_per_usd: 5.4 });
    expect(String(fetchMock.mock.calls[0][0])).toMatch(/\/api\/v1\/auth\/instance$/);
  });

  it("API fora responde 502 e o painel fica com a marca padrão", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("fetch failed")));
    const res = await GET();
    expect(res.status).toBe(502);
  });
});
