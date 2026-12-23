import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import SessionPage from "@/app/sessoes/[id]/page";

vi.mock("@/lib/api/client", () => ({ default: { GET: vi.fn() } }));
vi.mock("next/navigation", () => ({ useParams: () => ({ id: "s1" }) }));
import client from "@/lib/api/client";

const turn = (id: string, message: string) => ({
  id,
  run_id: `run-${id}`,
  agent_config_id: "a1",
  config_name: "Atendimento",
  kind: "agent",
  version_number: 3,
  user_id: "ana",
  status: "success",
  message,
  answer: `Resposta de ${message}`,
  truncated: false,
  duration_ms: 900,
  total_tokens: 1200,
  cost: 0.02,
  cost_partial: false,
  feedback: [],
  sources: [],
  can_rate: false,
  created_at: "2026-12-22T12:00:00Z",
});
const detail = {
  session_id: "s1",
  channel_kind: "whatsapp",
  total_turns: 2,
  started_at: "2026-12-22T11:00:00Z",
  last_at: "2026-12-22T12:00:00Z",
  total_tokens: 2400,
  cost: 0.04,
  cost_partial: true,
};

function show() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <SessionPage />
    </QueryClientProvider>,
  );
}

beforeEach(() => vi.resetAllMocks());

it("mostra os turnos na ordem em que aconteceram e carrega os anteriores", async () => {
  vi.mocked(client.GET)
    .mockResolvedValueOnce({
      data: { ...detail, turns: [turn("t2", "B")], next_before: "t2" },
    } as never)
    .mockResolvedValueOnce({
      data: { ...detail, turns: [turn("t1", "A")], next_before: null },
    } as never);
  show();
  expect(await screen.findByText(/2\.400 tokens · US\$\s0,04 \(parcial\)/)).toBeInTheDocument();
  expect(screen.getByText(/Veio do WhatsApp/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Carregar mensagens anteriores" }));
  await screen.findByText("A");
  const items = screen.getAllByRole("listitem");
  expect(within(items[0]).getByText("A")).toBeInTheDocument();
  expect(within(items[1]).getByText("B")).toBeInTheDocument();
  expect(within(items[0]).getByText(/versão 3/)).toBeInTheDocument();
  expect(within(items[0]).getByRole("link", { name: "Ver execução" })).toHaveAttribute(
    "href",
    "/agents/a1?aba=runs&execucao=t1",
  );
  expect(client.GET).toHaveBeenLastCalledWith(
    "/api/v1/sessions/{session_id}",
    expect.objectContaining({
      params: { path: { session_id: "s1" }, query: { before: "t2" } },
    }),
  );
  expect(screen.queryByRole("button", { name: /anteriores/ })).toBeNull();
});

it("diz que a conversa não foi encontrada sem revelar se existe", async () => {
  vi.mocked(client.GET).mockResolvedValue({ error: {}, response: { status: 404 } } as never);
  show();
  expect(await screen.findByRole("alert")).toHaveTextContent("Conversa não encontrada");
});
