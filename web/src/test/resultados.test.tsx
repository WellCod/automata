import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import ResultsPage from "@/app/resultados/page";

vi.mock("@/lib/api/client", () => ({ default: { GET: vi.fn() } }));
import client from "@/lib/api/client";

const row = {
  config_id: "a1",
  name: "Atendimento",
  kind: "agent",
  conversations: 40,
  runs: 90,
  cost: 2,
  cost_per_conversation: 0.05,
  cost_events: 90,
  unpriced_events: 3,
  good: 2,
  bad: 1,
  satisfaction: null,
  reasons: { incomplete: 1 },
  team_good: 0,
  team_bad: 1,
  channel_conversations: 20,
  without_attendant: 15,
  resolution: 0.75,
};
const results = {
  start: "2026-12-01",
  end: "2026-12-22",
  min_for_rate: 10,
  total: { ...row, config_id: null, name: "", kind: "" },
  items: [row],
  topics: [{ base_id: "b1", name: "Trocas", answers: 12, unanswered: 3 }],
};

function show(data: object) {
  vi.mocked(client.GET).mockImplementation((async (path: string) =>
    path === "/api/v1/results" ? { data } : { data: { items: [], total: 0 } }) as never);
  render(
    <QueryClientProvider client={new QueryClient()}>
      <ResultsPage />
    </QueryClientProvider>,
  );
}

const card = (label: string) => screen.getByText(label, { selector: "dt" }).parentElement!;

beforeEach(() => {
  vi.resetAllMocks();
  window.history.replaceState(null, "", "/resultados?periodo=2026-12-01..2026-12-22");
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => Response.json({ app_name: "x", app_logo: null, brl_per_usd: null })),
  );
});

it("mostra a taxa só com base suficiente, e a contagem quando há poucas avaliações", async () => {
  show(results);
  await screen.findByText("Trocas");
  expect(card("Resolvidas sem atendente")).toHaveTextContent("75%");
  expect(card("Satisfação")).toHaveTextContent("2 de 3");
  expect(card("Satisfação")).toHaveTextContent("taxa a partir de 10 avaliações");
  expect(card("Custo por conversa")).toHaveTextContent(/US\$\s0,0500 · parcial/);
  expect(screen.getByText(/Resposta incompleta \(1\)/)).toBeInTheDocument();
  expect(screen.getByText(/12 respostas · 3 sem resposta/)).toBeInTheDocument();
  const table = screen.getByRole("region", { name: "Tabela de resultados por recurso" });
  expect(within(table).getByRole("link", { name: "Atendimento" })).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Exportar CSV" })).toHaveAttribute(
    "href",
    "/api/api/v1/results/export?start=2026-12-01&end=2026-12-22",
  );
});

it("sem movimento não inventa taxa", async () => {
  const empty = {
    ...row,
    conversations: 0,
    runs: 0,
    cost: null,
    cost_per_conversation: null,
    unpriced_events: 0,
    good: 0,
    bad: 0,
    reasons: {},
    team_bad: 0,
    channel_conversations: 0,
    without_attendant: 0,
    resolution: null,
  };
  show({ ...results, total: empty, items: [], topics: [] });
  expect(await screen.findByText("Nenhum movimento neste período.")).toBeInTheDocument();
  expect(card("Resolvidas sem atendente")).toHaveTextContent("Nenhuma conversa de canal");
  expect(card("Satisfação")).toHaveTextContent("—");
});
