import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import NotFound from "@/app/not-found";
import { PageTitle } from "@/components/layout/page-title";

function renderTitle(pathname: string) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={queryClient}>
      <PageTitle pathname={pathname} />
    </QueryClientProvider>,
  );
  return queryClient;
}

describe("título da aba", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => Response.json({ app_name: "Loja", app_logo: null, brl_per_usd: null })),
    );
  });
  afterEach(() => vi.unstubAllGlobals());

  it("traz a página e o nome da instância", async () => {
    renderTitle("/aprovacoes");
    await waitFor(() => expect(document.title).toBe("Aprovações · Loja"));
  });

  it("no editor usa o nome do item quando ele carrega e quando muda", async () => {
    const queryClient = renderTitle("/times/t1");
    await waitFor(() => expect(document.title).toBe("Time · Loja"));
    act(() => void queryClient.setQueryData(["config", "t1"], { name: "Cobrança" }));
    await waitFor(() => expect(document.title).toBe("Cobrança · Loja"));
  });

  it("endereço desconhecido", async () => {
    renderTitle("/nao-existe");
    await waitFor(() => expect(document.title).toBe("Página não encontrada · Loja"));
  });

  it("a página 404 está em português e leva de volta ao painel", () => {
    render(<NotFound />);
    expect(screen.getByRole("heading", { name: "Página não encontrada" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ir para Agentes" })).toHaveAttribute("href", "/");
  });
});

it("toda página do painel tem título próprio", async () => {
  const pages = Object.keys(import.meta.glob("../app/**/page.tsx")).map(
    (file) => file.replace("../app", "").replace("/page.tsx", "") || "/",
  );
  expect(pages.length).toBeGreaterThan(20);
  for (const page of pages) {
    renderTitle(page.replace("[id]", "x"));
    await waitFor(() => expect(document.title).not.toBe(""));
    expect(document.title, page).not.toContain("não encontrada");
    cleanup();
  }
});
