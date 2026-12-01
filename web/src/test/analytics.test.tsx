import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import AnalyticsPage from "@/app/analytics/page";

vi.mock("@/lib/api/client", () => ({
  default: { GET: vi.fn() },
}));

import client from "@/lib/api/client";

function wrapper({ children }: { children: React.ReactNode }) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={qc}>{children}</QueryClientProvider>;
}

describe("AnalyticsPage", () => {
  beforeEach(() => {
    window.history.replaceState(null, "", "/");
    vi.clearAllMocks();
  });

  it("mostra erro em vez de zeros quando a API falha", async () => {
    vi.mocked(client.GET).mockResolvedValue({ data: undefined, error: { detail: "x" } } as never);
    render(<AnalyticsPage />, { wrapper });
    expect(await screen.findByText("Erro ao carregar o resumo do período.")).toBeInTheDocument();
    expect(screen.getByText("Erro ao carregar o uso por recurso.")).toBeInTheDocument();
    expect(screen.queryByText("Taxa de falha")).not.toBeInTheDocument();
    expect(screen.getByText("Erro ao carregar os gráficos.")).toBeInTheDocument();
  });

  it("aplica apenas datas válidas e mantém o custo parcial visível", async () => {
    vi.mocked(client.GET).mockImplementation(async (path: string) => {
      if (!path.endsWith("/summary")) {
        return {
          data: path.endsWith("/reconciliation") ? { providers: [], rows: [] } : [],
        } as never;
      }
      return {
        data: {
          total_runs: 4,
          error_rate: 0.25,
          p50_ms: 100,
          p95_ms: 800,
          total_tokens: 200,
          total_cost: 0.01,
          cost_events: 2,
          unpriced_events: 1,
        },
      } as never;
    });
    render(<AnalyticsPage />, { wrapper });
    expect(await screen.findByText(/parcial/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Data inicial"), { target: { value: "2026-03-12" } });
    fireEvent.change(screen.getByLabelText("Data final"), { target: { value: "2026-03-11" } });
    fireEvent.click(screen.getByRole("button", { name: "Aplicar datas" }));
    expect(screen.getByRole("alert")).toHaveTextContent("1 a 366 dias");
    expect(window.location.search).toBe("");
    fireEvent.change(screen.getByLabelText("Data final"), { target: { value: "2026-03-12" } });
    fireEvent.click(screen.getByRole("button", { name: "Aplicar datas" }));
    await waitFor(() =>
      expect(client.GET).toHaveBeenCalledWith("/api/v1/metrics/timeseries", {
        params: { query: { start: "2026-03-12", end: "2026-03-12", agent_id: undefined } },
      }),
    );
    expect(window.location.search).toContain("periodo=2026-03-12..2026-03-12");
    expect(screen.getByRole("link", { name: "Exportar recorte (CSV)" })).toHaveAttribute(
      "href",
      expect.stringContaining("start=2026-03-12&end=2026-03-12"),
    );
  });

  it("mostra o resumo quando a API responde", async () => {
    vi.mocked(client.GET).mockImplementation(async (path: string) => {
      if (path.includes("by-agent")) return { data: [], error: undefined } as never;
      if (path.includes("timeseries") || path.endsWith("/costs"))
        return { data: [], error: undefined } as never;
      return {
        data: {
          total_runs: 42,
          error_rate: 0.05,
          p50_ms: 800,
          p95_ms: 2500,
          total_tokens: 1200,
          total_cost: 0.5,
        },
        error: undefined,
      } as never;
    });
    render(<AnalyticsPage />, { wrapper });
    expect(await screen.findByText("42")).toBeInTheDocument();
    // pt-BR, como o custo (Fase 44)
    expect(screen.getByText("5%")).toBeInTheDocument();
  });
});
