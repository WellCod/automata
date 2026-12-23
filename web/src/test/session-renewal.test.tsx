import { act, render } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useSessionRenewal } from "@/lib/session-renewal";
import { useSessionExpired } from "@/lib/session";

const FIVE_MINUTES = 5 * 60_000;
let fetchMock: ReturnType<typeof vi.fn>;

function Panel() {
  useSessionRenewal();
  return <p>{useSessionExpired() ? "sessão vencida" : "painel"}</p>;
}

async function advance(ms: number) {
  await act(() => vi.advanceTimersByTimeAsync(ms));
}

async function use() {
  await act(async () => {
    window.dispatchEvent(new KeyboardEvent("keydown", { key: "a" }));
  });
}

beforeEach(() => {
  vi.useFakeTimers();
  fetchMock = vi.fn().mockResolvedValue(new Response(null, { status: 204 }));
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("renovação por uso", () => {
  it("tela aberta sem ninguém usando não renova", async () => {
    render(<Panel />);
    await advance(3 * 60 * 60_000);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("uso contínuo vira uma chamada a cada 5 minutos, com o último uso incluído", async () => {
    render(<Panel />);
    await advance(FIVE_MINUTES);
    await use();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock).toHaveBeenCalledWith("/api/auth/renew", {
      method: "POST",
      // a troca do cookie não pode se perder quando a pessoa muda de página
      keepalive: true,
    });
    for (let i = 0; i < 50; i++) await use();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    await advance(FIVE_MINUTES);
    expect(fetchMock).toHaveBeenCalledTimes(2);
    await advance(60 * 60_000);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("sessão encerrada abre o login por cima da tela", async () => {
    fetchMock.mockResolvedValue(new Response(null, { status: 401 }));
    const { container } = render(<Panel />);
    await advance(FIVE_MINUTES);
    await use();
    await advance(0);
    expect(container.textContent).toBe("sessão vencida");
    // com o login aberto, digitar a senha não é uso da sessão que acabou
    await advance(FIVE_MINUTES);
    await use();
    await advance(FIVE_MINUTES);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("resposta perdida é repetida dentro da folga do token anterior", async () => {
    fetchMock.mockRejectedValueOnce(new Error("rede"));
    render(<Panel />);
    await advance(FIVE_MINUTES);
    await use();
    await advance(59_000);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("API fora do ar não vira consulta sem fim", async () => {
    fetchMock.mockResolvedValue(new Response(null, { status: 502 }));
    render(<Panel />);
    await use();
    await advance(60 * 60_000);
    expect(fetchMock).toHaveBeenCalledTimes(4);
  });

  it("sair da tela solta os ouvintes", async () => {
    const { unmount } = render(<Panel />);
    await advance(FIVE_MINUTES);
    unmount();
    await use();
    await advance(FIVE_MINUTES);
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
