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
