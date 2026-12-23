import { afterEach, describe, expect, it, vi } from "vitest";

async function headersFor(nodeEnv: string): Promise<Record<string, string>> {
  vi.stubEnv("NODE_ENV", nodeEnv);
  vi.resetModules();
  const { default: config } = await import("../../next.config");
  const rules = await config.headers!();
  return Object.fromEntries(rules[0].headers.map((h) => [h.key, h.value]));
}

describe("headers de segurança do painel", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
  });

  it("produção envia CSP sem unsafe-eval e HSTS", async () => {
    const headers = await headersFor("production");
    const csp = headers["Content-Security-Policy"];
    expect(csp).toContain("frame-ancestors 'none'");
    expect(csp).toContain("connect-src 'self'");
    expect(csp).not.toContain("unsafe-eval");
    expect(headers["Strict-Transport-Security"]).toMatch(/^max-age=\d+/);
  });

  it("link de teste fica fora dos buscadores e do Referer, com o resto igual", async () => {
    const { default: config } = await import("../../next.config");
    const [everything, share] = await config.headers!();
    expect(everything.source).toBe("/:path*");
    expect(share.source).toBe("/teste/:path*");
    expect(share.headers).toEqual([
      { key: "X-Robots-Tag", value: "noindex, nofollow" },
      { key: "Referrer-Policy", value: "no-referrer" },
    ]);
  });

  it("dev libera unsafe-eval e não envia HSTS", async () => {
    const headers = await headersFor("development");
    expect(headers["Content-Security-Policy"]).toContain("'unsafe-eval'");
    expect(headers["Strict-Transport-Security"]).toBeUndefined();
  });
});
