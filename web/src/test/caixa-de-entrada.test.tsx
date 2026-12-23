import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import OperationsPage from "@/app/operacao/page";

vi.mock("@/lib/api/client", () => ({ default: { GET: vi.fn(), POST: vi.fn() } }));

import client from "@/lib/api/client";

it("mostra o canal que não consegue enviar, com o motivo", async () => {
  vi.mocked(client.GET).mockImplementation((async (path: string) => ({
    response: { status: 200 },
    data:
      path === "/api/v1/operations/failed-channels"
        ? [
            {
              id: "ch",
              name: "WhatsApp da loja",
              failures: 3,
              last_error: "WhatsApp recusou (401)",
              last_failure_at: "2026-12-22T12:00:00Z",
            },
          ]
        : [],
  })) as never);
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={queryClient}>
      <OperationsPage />
    </QueryClientProvider>,
  );
  const link = await screen.findByRole("link", { name: /WhatsApp da loja/ });
  expect(link).toHaveAttribute("href", "/canais");
  expect(link).toHaveTextContent("3 mensagens recusadas · WhatsApp recusou (401)");
});

const tool = { name: "buscar_cliente", description: "Busca", input_schema: {} };
const server = (name: string, approved: typeof tool | null) => ({
  id: name,
  name,
  tools: approved ? [approved] : [],
  tool_changes: [{ name: tool.name, approved, observed: tool, revision: "a".repeat(64) }],
});

it("lista só o servidor MCP com ferramenta em uso bloqueada pela mudança de contrato", async () => {
  vi.mocked(client.GET).mockImplementation((async (path: string) => ({
    data: path === "/api/v1/mcp-servers" ? [server("CRM", tool), server("Novo", null)] : [],
    response: { status: 200 },
  })) as never);
  render(
    <QueryClientProvider client={new QueryClient()}>
      <OperationsPage />
    </QueryClientProvider>,
  );
  const link = await screen.findByRole("link", { name: /CRM/ });
  expect(link).toHaveAttribute("href", "/mcp");
  expect(link).toHaveTextContent("bloqueada até a revisão");
  expect(screen.queryByRole("link", { name: /Novo/ })).not.toBeInTheDocument();
});
