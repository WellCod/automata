import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import { RunsPanel } from "@/components/runs-panel";

vi.mock("@/lib/api/client", () => ({
  default: { GET: vi.fn(), POST: vi.fn(), DELETE: vi.fn() },
}));
import client from "@/lib/api/client";

const run = {
  id: "r1",
  agent_config_id: "a1",
  user_id: "ana",
  run_id: "run-1",
  status: "success",
  duration_ms: 900,
  error: null,
  created_at: "2026-12-22T12:00:00Z",
  can_rate: true,
  session_id: "s/1",
  feedback: [],
};

function show(item: object, onMakeCase = vi.fn()) {
  vi.mocked(client.GET).mockImplementation((async (path: string) =>
    path === "/api/v1/configs/{config_id}/runs"
      ? { data: { items: [item], total: 1 } }
      : path.endsWith("/trace")
        ? { error: {}, response: { status: 404 } }
        : { data: [] }) as never);
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={queryClient}>
      <RunsPanel agentId="a1" onMakeCase={onMakeCase} />
    </QueryClientProvider>,
  );
  return onMakeCase;
}

beforeEach(() => vi.resetAllMocks());

it("avalia como ruim, explica o motivo e desfaz", async () => {
  vi.mocked(client.POST).mockResolvedValue({ data: {} } as never);
  vi.mocked(client.DELETE).mockResolvedValue({ data: undefined } as never);
  show(run);
  await userEvent.click(await screen.findByRole("button", { name: /Sucesso/ }));
  expect(screen.getByRole("link", { name: "Ver a conversa inteira" })).toHaveAttribute(
    "href",
    "/sessoes/s%2F1",
  );
  await userEvent.click(screen.getByRole("button", { name: "Resposta ruim" }));

  await userEvent.selectOptions(await screen.findByLabelText(/O que faltou/), "incomplete");
  await userEvent.type(screen.getByLabelText(/Comentário/), "Faltou o prazo");
  await userEvent.click(screen.getByRole("button", { name: "Salvar motivo" }));
  await waitFor(() =>
    expect(client.POST).toHaveBeenLastCalledWith("/api/v1/runs/{run_id}/feedback", {
      params: { path: { run_id: "run-1" } },
      body: { rating: "bad", reason: "incomplete", comment: "Faltou o prazo" },
    }),
  );

  const bad = screen.getByRole("button", { name: "Resposta ruim" });
  await waitFor(() => expect(bad).toBeEnabled());
  expect(bad).toHaveAttribute("aria-pressed", "true");
  await userEvent.click(bad);
  await waitFor(() => expect(client.DELETE).toHaveBeenCalled());
  await waitFor(() => expect(bad).toHaveAttribute("aria-pressed", "false"));
});

it("mostra a avaliação ruim e leva a conversa para caso de teste", async () => {
  const makeCase = show({
    ...run,
    can_rate: false,
    feedback: [
      { rating: "bad", reason: "incorrect", comment: "Prazo errado", own: true, mine: false },
    ],
  });
  await userEvent.click(await screen.findByRole("button", { name: /avaliada como ruim/i }));
  const list = screen.getByRole("list", { name: "Avaliações" });
  expect(within(list).getByText(/Informação errada · Prazo errado/)).toBeInTheDocument();
  expect(screen.queryByRole("group", { name: "Avaliação da resposta" })).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: /Virar caso de teste/ }));
  expect(makeCase).toHaveBeenCalledWith("run-1");
});

it("filtra as respostas avaliadas como ruins", async () => {
  show(run);
  await userEvent.selectOptions(await screen.findByLabelText("Filtrar por status"), "rated_bad");
  await waitFor(() =>
    expect(client.GET).toHaveBeenCalledWith("/api/v1/configs/{config_id}/runs", {
      params: {
        path: { config_id: "a1" },
        query: { page: 1, page_size: 25, feedback: "bad", since: undefined },
      },
    }),
  );
});
