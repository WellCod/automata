import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { InstanceBudgetSection } from "@/components/instance-budget";
import { InstanceHealth } from "@/components/instance-health";
import { InstanceSetup, SetupNotice } from "@/components/instance-setup";
import { auditLabel } from "@/lib/audit-labels";

vi.mock("@/lib/api/client", () => ({ default: { GET: vi.fn(), PUT: vi.fn() } }));

import client from "@/lib/api/client";

function wrapper({ children }: { children: React.ReactNode }) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>;
}

const budget = {
  monthly_usd: 100,
  hard_stop: false,
  period: "202612",
  spent_usd: 60,
  daily_average_usd: 5,
  forecast_usd: 105,
  percent: 60,
  level: "ok",
  models_without_price: [],
};

const steps = [
  { key: "password_changed", done: true },
  { key: "model_key", done: false },
  { key: "alert_destination", done: false },
];

function mockApi(responses: Record<string, unknown>) {
  vi.mocked(client.GET).mockImplementation(((path: string) =>
    Promise.resolve({ data: responses[path], response: { status: 200 } })) as never);
}

beforeEach(() => vi.clearAllMocks());

describe("situação das partes", () => {
  it("separa desligado de falha e mostra a última vez", async () => {
    mockApi({
      "/api/v1/instance/health": {
        version: "v1.0.0",
        migration: "0082",
        checked_at: "2026-12-22T12:00:00Z",
        parts: [
          {
            key: "backup",
            status: "failing",
            message: "Parou de rodar.",
            last_ok_at: "2026-12-20T03:00:00Z",
          },
          {
            key: "channels",
            status: "off",
            message: "Nenhum canal ligado.",
            last_ok_at: null,
          },
        ],
      },
    });
    render(<InstanceHealth />, { wrapper });
    const [backup, channels] = await screen.findAllByRole("listitem");
    expect(backup).toHaveTextContent("Com falha");
    expect(backup).toHaveTextContent(/Funcionou pela última vez em 20\/12\/2026/);
    expect(channels).toHaveTextContent("Desligado");
    expect(channels).not.toHaveTextContent("Com falha");
    expect(screen.getByText(/Versão v1.0.0 · migration 0082/)).toBeInTheDocument();
    // a página só mostra: nada para clicar
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });
});

describe("teto de custo", () => {
  it("mostra a previsão acima do teto e salva o bloqueio com o efeito escrito", async () => {
    mockApi({ "/api/v1/instance/budget": budget });
    vi.mocked(client.PUT).mockResolvedValue({
      data: { ...budget, monthly_usd: 99.9, hard_stop: true },
    } as never);
    const user = userEvent.setup();
    render(<InstanceBudgetSection />, { wrapper });
    expect(await screen.findByText(/passa do teto/)).toBeInTheDocument();
    expect(screen.queryByText(/vale para todos os agentes/)).not.toBeInTheDocument();
    await user.click(screen.getByRole("checkbox", { name: "Barrar runs ao estourar" }));
    expect(screen.getByText(/vale para todos os agentes/)).toBeInTheDocument();
    const input = screen.getByRole("textbox", { name: "Teto em US$" });
    await user.clear(input);
    await user.type(input, "99,90");
    await user.click(screen.getByRole("button", { name: "Salvar teto" }));
    await waitFor(() =>
      expect(client.PUT).toHaveBeenCalledWith("/api/v1/instance/budget", {
        body: { monthly_usd: 99.9, hard_stop: true },
      }),
    );
  });

  it("texto no lugar do valor não apaga o teto", async () => {
    mockApi({ "/api/v1/instance/budget": budget });
    const user = userEvent.setup();
    render(<InstanceBudgetSection />, { wrapper });
    const input = await screen.findByRole("textbox", { name: "Teto em US$" });
    await user.clear(input);
    await user.type(input, "cem");
    await user.click(screen.getByRole("button", { name: "Salvar teto" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("só com números");
    expect(client.PUT).not.toHaveBeenCalled();
  });
});

describe("implantação", () => {
  it("lista o que falta e leva para onde se resolve", async () => {
    mockApi({ "/api/v1/me": { role: "owner", scopes: [] }, "/api/v1/instance/setup": steps });
    render(<InstanceSetup />, { wrapper });
    expect(await screen.findByText("1 de 3 prontos")).toBeInTheDocument();
    const [done, modelKey, alert] = screen.getAllByRole("listitem");
    expect(done).toHaveTextContent("(pronto)");
    expect(modelKey).toHaveTextContent("ANTHROPIC_API_KEY");
    expect(within(alert!).getByRole("link")).toHaveAttribute("href", "/alertas");
  });

  it("aviso da página inicial aparece para o owner e some com tudo pronto", async () => {
    mockApi({ "/api/v1/me": { role: "owner", scopes: [] }, "/api/v1/instance/setup": steps });
    const { unmount } = render(<SetupNotice />, { wrapper });
    expect(await screen.findByRole("link")).toHaveTextContent("Faltam 2 passos");
    unmount();
    mockApi({
      "/api/v1/me": { role: "owner", scopes: [] },
      "/api/v1/instance/setup": steps.map((step) => ({ ...step, done: true })),
    });
    render(<SetupNotice />, { wrapper });
    await waitFor(() => expect(client.GET).toHaveBeenCalledWith("/api/v1/instance/setup"));
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
  });

  it("editor não consulta a rota do owner", async () => {
    mockApi({ "/api/v1/me": { role: "editor", scopes: [] } });
    render(<SetupNotice />, { wrapper });
    await waitFor(() => expect(client.GET).toHaveBeenCalledWith("/api/v1/me"));
    expect(client.GET).not.toHaveBeenCalledWith("/api/v1/instance/setup");
  });
});

it("trilha nomeia a mudança do teto", () => {
  expect(auditLabel("PUT /api/v1/instance/budget")).toBe("Mudou o teto de custo da instância");
});
