import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import { KnowledgeGaps } from "@/components/knowledge-gaps";
import { RunSources } from "@/components/run-sources";

vi.mock("@/lib/api/client", () => ({ default: { GET: vi.fn(), DELETE: vi.fn() } }));
import client from "@/lib/api/client";

const gap = {
  group_key: "k1",
  question: "Tem vaga no estacionamento?",
  times: 4,
  conversations: 1,
  first_seen_at: "2026-12-01T12:00:00Z",
  last_seen_at: "2026-12-20T12:00:00Z",
};

beforeEach(() => vi.resetAllMocks());

it("lista as perguntas sem resposta e tira uma da lista", async () => {
  vi.mocked(client.GET)
    .mockResolvedValueOnce({ data: [gap] } as never)
    .mockResolvedValue({ data: [] } as never);
  vi.mocked(client.DELETE).mockResolvedValue({ data: undefined } as never);
  render(
    <QueryClientProvider client={new QueryClient()}>
      <KnowledgeGaps baseId="b1" />
    </QueryClientProvider>,
  );
  expect(await screen.findByText(gap.question)).toBeInTheDocument();
  expect(screen.getByText(/1 conversa · 4 buscas · última em 20\/12\/2026/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: `Tirar da lista: ${gap.question}` }));
  expect(await screen.findByText("Nenhuma pergunta ficou sem resposta no período.")).toBeVisible();
  expect(client.DELETE).toHaveBeenCalledWith("/api/v1/knowledge-bases/{base_id}/gaps/{group_key}", {
    params: { path: { base_id: "b1", group_key: "k1" } },
  });
  await userEvent.selectOptions(screen.getByLabelText("Período"), "90");
  await waitFor(() =>
    expect(client.GET).toHaveBeenLastCalledWith(
      "/api/v1/knowledge-bases/{base_id}/gaps",
      expect.objectContaining({ params: { path: { base_id: "b1" }, query: { days: 90 } } }),
    ),
  );
});

it("mostra a versão do documento usado e o que aconteceu com ele", () => {
  const source = { base_name: "RH", content_name: "Férias", content_hash: "abcdef0123456789" };
  render(
    <RunSources
      sources={[
        { ...source, state: "changed" },
        { ...source, content_name: "Ponto", state: "removed" },
        { ...source, content_name: "Folha", state: "current" },
      ]}
    />,
  );
  const [changed, removed, current] = screen.getAllByRole("listitem");
  expect(changed).toHaveTextContent("Férias · RH · versão abcdef01 · mudou depois");
  expect(removed).toHaveTextContent(/saiu da base$/);
  expect(current).toHaveTextContent(/versão abcdef01$/);
});
