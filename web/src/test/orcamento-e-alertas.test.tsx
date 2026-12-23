import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  AgentAlertLimitsSection,
  InstanceAlertLimitsSection,
  limitsText,
} from "@/components/alert-limits";
import { BudgetSection } from "@/components/budget-section";
import { AccessForm } from "@/components/integration-credentials";
import { PriceTableSection } from "@/components/price-table";
import { RunsPanel } from "@/components/runs-panel";
import { auditLabel } from "@/lib/audit-labels";
import { parseUsd } from "@/lib/usd-input";

vi.mock("@/lib/api/client", () => ({
  default: { GET: vi.fn(), POST: vi.fn(), PUT: vi.fn(), DELETE: vi.fn() },
}));

import client from "@/lib/api/client";

function wrapper({ children }: { children: React.ReactNode }) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>;
}

const instance = {
  error_rate_percent: 50,
  p95_ms: null,
  min_runs: 5,
  window_minutes: 15,
  is_default: true,
};
const own = {
  error_rate_percent: 10,
  p95_ms: 2500,
  min_runs: 20,
  window_minutes: 60,
  config_id: "a1",
  config_name: "Atendimento",
  config_kind: "agent",
  updated_by: "ana@exemplo.com",
  updated_at: "2026-12-22T10:00:00Z",
};

function respond(data: unknown) {
  return { data, error: undefined } as never;
}

beforeEach(() => vi.clearAllMocks());

describe("limites de aviso", () => {
  it("descreve os limites e o aviso desligado", () => {
    expect(limitsText(own)).toBe(
      "avisa com erro a partir de 10% ou 95% das respostas acima de 2,5 s, com 20 execuções ou mais em 60 min",
    );
    expect(limitsText({ ...instance, error_rate_percent: null })).toBe("não avisa");
  });

  it("salva os limites da instância em segundos e desliga o de erro", async () => {
    vi.mocked(client.GET).mockResolvedValue(respond({ instance, agents: [] }));
    vi.mocked(client.PUT).mockResolvedValue(respond({ instance, agents: [] }));
    const user = userEvent.setup();
    render(<InstanceAlertLimitsSection />, { wrapper });
    await user.click(await screen.findByLabelText("Avisar de erro a partir de"));
    await user.click(screen.getByLabelText(/Avisar de lentidão/));
    const seconds = screen.getByLabelText("Tempo de resposta, em segundos");
    await user.clear(seconds);
    await user.type(seconds, "2.5");
    await user.click(screen.getByRole("button", { name: "Salvar limites" }));
    await waitFor(() => expect(client.PUT).toHaveBeenCalled());
    expect(vi.mocked(client.PUT).mock.calls[0]).toEqual([
      "/api/v1/alert-thresholds/instance",
      { body: { error_rate_percent: null, p95_ms: 2500, min_runs: 5, window_minutes: 15 } },
    ]);
  });

  it("lista quem tem limite próprio e devolve ao da instância", async () => {
    vi.mocked(client.GET).mockResolvedValue(respond({ instance, agents: [own] }));
    vi.mocked(client.DELETE).mockResolvedValue(respond({ instance, agents: [] }));
    const user = userEvent.setup();
    render(<InstanceAlertLimitsSection />, { wrapper });
    const list = await screen.findByRole("list", { name: "Limites próprios" });
    expect(within(list).getByRole("link", { name: "Atendimento" })).toHaveAttribute(
      "href",
      "/agents/a1",
    );
    await user.click(screen.getByRole("button", { name: /Usar o limite da instância em/ }));
    await waitFor(() => expect(screen.queryByRole("list")).not.toBeInTheDocument());
  });

  it("no agente parte dos valores da instância e grava a exceção", async () => {
    vi.mocked(client.GET).mockResolvedValue(respond({ instance, agents: [] }));
    vi.mocked(client.PUT).mockResolvedValue(respond({ instance, agents: [own] }));
    const user = userEvent.setup();
    render(<AgentAlertLimitsSection configId="a1" />, { wrapper });
    expect(await screen.findByText("limite da instância")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Definir limite próprio" }));
    await user.click(screen.getByRole("button", { name: "Salvar limites" }));
    expect(await screen.findByText("limite próprio")).toBeInTheDocument();
    expect(vi.mocked(client.PUT).mock.calls[0][1]).toMatchObject({
      params: { path: { config_id: "a1" } },
      body: { error_rate_percent: 50, p95_ms: null },
    });
  });

  it("tem rótulo próprio na auditoria", () => {
    expect(auditLabel("PUT /api/v1/alert-thresholds/instance")).toBe("Mudou limite de aviso");
    expect(auditLabel("DELETE /api/v1/alert-thresholds/configs/{config_id}")).toBe(
      "Tirou limite próprio de aviso",
    );
  });
});

describe("tabela de preços", () => {
  it("põe primeiro o modelo em uso sem preço e avisa", async () => {
    vi.mocked(client.GET).mockResolvedValue(
      respond([
        {
          model_id: "claude-haiku-4-5",
          input: 1,
          output: 5,
          source: "table",
          priced: true,
          in_use: true,
        },
        {
          model_id: "modelo-extra",
          input: null,
          output: null,
          source: null,
          priced: false,
          in_use: true,
        },
      ]),
    );
    render(<PriceTableSection />, { wrapper });
    expect(await screen.findByRole("status")).toHaveTextContent("Em uso sem preço: modelo-extra");
    const rows = screen.getAllByRole("row").slice(1);
    expect(rows[0]).toHaveTextContent("modelo-extra");
    expect(rows[0]).toHaveTextContent("sem preço");
    expect(rows[1]).toHaveTextContent("tabela do Automata");
  });
});

describe("limite por pessoa", () => {
  const integration = {
    id: "i1",
    name: "loja",
    agent_ids: ["a1"],
    team_ids: [],
    workflow_ids: [],
    eval_ids: [],
    data_subjects: false,
    person_monthly_usd: 2.5,
  };

  async function submit(typed: string) {
    vi.mocked(client.PUT).mockResolvedValue(respond(integration));
    const user = userEvent.setup();
    render(
      <AccessForm
        integration={integration as never}
        agents={[{ id: "a1", name: "Atendimento" }]}
        teams={[]}
        workflows={[]}
        testable={[]}
        onClose={vi.fn()}
      />,
      { wrapper },
    );
    const field = screen.getByLabelText("Limite por pessoa no mês, em US$");
    expect(field).toHaveValue("2,5");
    await user.clear(field);
    if (typed) await user.type(field, typed);
    await user.click(screen.getByRole("button", { name: "Salvar acesso" }));
  }

  it("aceita vírgula", async () => {
    await submit("0,75");
    await waitFor(() => expect(client.PUT).toHaveBeenCalled());
    expect(vi.mocked(client.PUT).mock.calls[0][1]).toMatchObject({
      body: { person_monthly_usd: 0.75 },
    });
  });

  it("vazio tira o limite", async () => {
    await submit("");
    await waitFor(() => expect(client.PUT).toHaveBeenCalled());
    expect(vi.mocked(client.PUT).mock.calls[0][1]).toMatchObject({
      body: { person_monthly_usd: null },
    });
  });

  it("texto é recusado em vez de apagar o limite", async () => {
    await submit("dez");
    expect(await screen.findByRole("alert")).toHaveTextContent("só com números");
    expect(client.PUT).not.toHaveBeenCalled();
    expect(() => parseUsd("0")).toThrow();
  });
});

it("orçamento do workflow explica a parada no meio do fluxo", async () => {
  vi.mocked(client.GET).mockImplementation(((path: string) =>
    Promise.resolve(
      path.endsWith("/budget")
        ? {
            data: {
              monthly_usd: 10,
              alert_percent: 80,
              hard_stop: true,
              spent_usd: 1,
              percent: 10,
              level: "ok",
              models_without_price: [],
            },
          }
        : { data: { scopes: ["configs:write"] } },
    )) as never);
  render(<BudgetSection configId="w1" kind="workflow" />, { wrapper });
  expect(await screen.findByText(/para antes da próxima etapa/)).toBeInTheDocument();
  expect(screen.getByText(/o que as etapas gastam/)).toBeInTheDocument();
});

it("execução do time mostra a parte de cada membro", async () => {
  const run = {
    id: "r1",
    agent_config_id: "t1",
    user_id: "u",
    run_id: "run-1",
    status: "success",
    duration_ms: 10,
    error: null,
    created_at: "2026-12-22T10:00:00Z",
    member_usage: [
      { agent_id: "a1", name: "Cadastro", runs: 2, total_tokens: 1500, cost: 0.0123 },
      { agent_id: "a2", name: "Entrega", runs: 1, total_tokens: 10, cost: null },
    ],
  };
  vi.mocked(client.GET).mockImplementation(((path: string) =>
    Promise.resolve(
      path === "/api/v1/configs/{config_id}/runs"
        ? { data: { items: [run], total: 1, page: 1, page_size: 25 } }
        : path.includes("trace")
          ? { data: { tree: [] } }
          : { data: [] },
    )) as never);
  const user = userEvent.setup();
  render(<RunsPanel agentId="t1" />, { wrapper });
  await user.click(await screen.findByRole("button", { name: /Sucesso/ }));
  const shares = within(await screen.findByRole("list", { name: "Consumo por membro" }));
  expect(shares.getByText(/Cadastro: 2 chamadas · 1\.500 tokens · US\$\s0,0123/)).toBeVisible();
  expect(shares.getByText(/Entrega: 1 chamada · 10 tokens · —/)).toBeVisible();
});
