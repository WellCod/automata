import { NextRequest } from "next/server";
import { describe, expect, it, vi } from "vitest";

import { POST } from "@/app/hooks/channels/[id]/route";
import { bodyLimit, proxyPath } from "@/lib/bff/body";

describe("limites de corpo no painel", () => {
  it("reserva o teto de upload para os dois caminhos de arquivo", () => {
    expect(bodyLimit("api/v1/knowledge-bases/base-ficticia/contents/file", "POST")).toBe(
      25 * 1024 * 1024,
    );
    expect(bodyLimit("api/v1/configs/agente-ficticio/eval-cases/import", "POST")).toBe(
      25 * 1024 * 1024,
    );
    expect(bodyLimit("api/v1/configs/agente-ficticio", "POST")).toBe(1024 * 1024);
  });

  it("normaliza caminhos de versão e exige segmentos simples", () => {
    expect(proxyPath(["v1", "configs", "agente fictício"])).toBe(
      "api/v1/configs/agente%20fict%C3%ADcio",
    );
    expect(proxyPath(["v1", "auth", "login"])).toBeNull();
    expect(proxyPath(["v1", "", "configs"])).toBeNull();
    expect(proxyPath(["v1", "pastas/agentes"])).toBeNull();
  });

  it("recusa webhook de 1 MB interrompendo a leitura", async () => {
    let emitted = 0;
    const cancel = vi.fn();
    const stream = new ReadableStream<Uint8Array>(
      {
        pull(controller) {
          emitted += 1;
          controller.enqueue(new Uint8Array(64 * 1024));
          if (emitted === 16) controller.close();
        },
        cancel,
      },
      { highWaterMark: 0 },
    );
    const id = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee";
    const init = { method: "POST", body: stream, duplex: "half" as const };
    const response = await POST(new NextRequest("http://painel/hooks/channels/" + id, init), {
      params: Promise.resolve({ id }),
    });
    expect(response.status).toBe(413);
    expect(emitted).toBeLessThan(16);
    expect(cancel).toHaveBeenCalledOnce();
  });
});
