import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, onTestFinished, vi } from "vitest";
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
    localStorage.removeItem("automata-otlp-isolated-warning-hours");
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

  it("aplica cada tipo de recurso aos indicadores, às tabelas e ao CSV", async () => {
    const resources = [
      { id: "00000000-0000-4000-8000-000000000001", name: "Agente A", kind: "agent" },
      { id: "00000000-0000-4000-8000-000000000002", name: "Time A", kind: "team" },
      { id: "00000000-0000-4000-8000-000000000003", name: "Workflow A", kind: "workflow" },
    ];
    const metrics = {
      start: "2026-03-12",
      end: "2026-03-12",
      total_runs: 1,
      error_rate: 0,
      p50_ms: 400,
      p95_ms: 600,
      total_tokens: 10,
      total_cost: 0.01,
    };
    vi.mocked(client.GET).mockImplementation(async (path: string) => {
      if (path === "/api/v1/configs") return { data: { items: resources, total: 3 } } as never;
      if (path.endsWith("/summary")) return { data: metrics } as never;
      if (path.endsWith("/comparison")) {
        return { data: { current: metrics, previous: metrics, partial_day: false } } as never;
      }
      return {
        data: path.endsWith("/reconciliation") ? { providers: ["openai"], rows: [] } : [],
      } as never;
    });
    render(<AnalyticsPage />, { wrapper });
    const select = screen.getByRole("combobox", { name: "Recurso" });
    const button = await screen.findByRole("button", { name: "Comparar com período anterior" });
    fireEvent.click(button);
    await screen.findByRole("option", { name: "Workflow A" });
    for (const item of resources) {
      fireEvent.change(select, { target: { value: item.id } });
      expect(new URLSearchParams(window.location.search).get("recurso")).toBe(item.id);
      expect(screen.getByRole("link", { name: "Exportar recorte (CSV)" })).toHaveAttribute(
        "href",
        expect.stringContaining("agent_id=" + item.id),
      );
      await waitFor(() => {
        for (const endpoint of ["summary", "timeseries", "comparison", "by-agent", "costs"]) {
          expect(client.GET).toHaveBeenCalledWith("/api/v1/metrics/" + endpoint, {
            params: { query: expect.objectContaining({ agent_id: item.id }) },
          });
        }
      });
    }
    expect(screen.getByText(/O filtro de recurso não se aplica/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Modelo"), { target: { value: "gpt" } });
    fireEvent.click(screen.getByRole("button", { name: "Filtrar custos" }));
    const csv = screen.getByRole("link", { name: "Exportar recorte (CSV)" });
    expect(csv).toHaveAttribute("href", expect.stringContaining("model=gpt"));
    expect(csv).toHaveAttribute("href", expect.stringContaining("agent_id=" + resources[2].id));

    fireEvent.change(select, { target: { value: "" } });
    expect(new URLSearchParams(window.location.search).has("recurso")).toBe(false);
    expect(csv).not.toHaveAttribute("href", expect.stringContaining("agent_id="));
    expect(csv).toHaveAttribute("href", expect.stringContaining("model=gpt"));
  });

  it("lista e filtra a origem do custo com o mesmo recorte no CSV", async () => {
    const origins = [
      ["openai", "OpenAI direta"],
      ["azure_openai", "Azure OpenAI"],
      ["external", "Endpoint personalizado ou conta separada"],
      ["unknown", "Origem desconhecida"],
    ] as const;
    vi.mocked(client.GET).mockImplementation(async (path: string, options?: unknown) => {
      if (!path.endsWith("/costs")) return { data: undefined } as never;
      const query = (options as { params: { query: { billing_origin?: string } } }).params.query;
      return {
        data: origins
          .filter(([origin]) => !query.billing_origin || query.billing_origin === origin)
          .map(([billing_origin]) => ({
            source: "runs",
            billing_origin,
            config_id: null,
            name: "Agente fictício",
            model: "gpt-4o",
            version: null,
            tokens: null,
            total_cost: 0.01,
            cost_events: 1,
            unpriced_events: 0,
          })),
      } as never;
    });
    render(<AnalyticsPage />, { wrapper });
    const select = screen.getByRole("combobox", { name: "Origem do custo" });
    const csv = screen.getByRole("link", { name: "Exportar recorte (CSV)" });
    expect(await screen.findByRole("cell", { name: "OpenAI direta" })).toBeInTheDocument();
    expect(screen.getByText(/os tokens ficam em branco/)).toBeInTheDocument();

    for (const [origin, label] of origins) {
      fireEvent.change(select, { target: { value: origin } });
      fireEvent.click(screen.getByRole("button", { name: "Filtrar custos" }));
      expect(csv).toHaveAttribute("href", expect.stringContaining("billing_origin=" + origin));
      await waitFor(() => {
        expect(screen.getByRole("cell", { name: label })).toBeInTheDocument();
        for (const [, other] of origins.filter(([key]) => key !== origin)) {
          expect(screen.queryByRole("cell", { name: other })).not.toBeInTheDocument();
        }
      });
    }

    fireEvent.change(select, { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Filtrar custos" }));
    expect(csv).not.toHaveAttribute("href", expect.stringContaining("billing_origin="));
    for (const [, label] of origins) {
      expect(await screen.findByRole("cell", { name: label })).toBeInTheDocument();
    }
  });

  it("mostra a saúde da fila e os resultados parciais", async () => {
    vi.mocked(client.GET).mockImplementation(async (path: string) => {
      if (path.endsWith("/otlp-queue")) {
        return {
          data: {
            status: "pending",
            pending_batches: 2,
            oldest_pending_at: "2026-03-12T11:00:00Z",
            accepted_spans: 12,
            rejected_spans: 3,
            partial_batches: 1,
            discarded_batches: 4,
          },
        } as never;
      }
      return { data: undefined, error: { detail: "x" } } as never;
    });
    render(<AnalyticsPage />, { wrapper });
    const panel = await screen.findByRole("region", { name: "Saúde da fila OTLP" });
    expect(await screen.findByText("Envios pendentes")).toBeInTheDocument();
    expect(panel).toHaveTextContent("Spans rejeitados3");
    expect(panel).toHaveTextContent("Lotes descartados4");
    expect(panel).toHaveTextContent("11:00 UTC");
  });

  it("mostra a idade dos lotes isolados mesmo com a fila ativa vazia", async () => {
    const oldestIsolated = new Date(Date.now() - 150 * 60_000).toISOString();
    vi.mocked(client.GET).mockImplementation(async (path: string) => {
      if (path.endsWith("/otlp-queue")) {
        return {
          data: {
            status: "idle",
            pending_batches: 0,
            isolated_batches: 2,
            oldest_isolated_at: oldestIsolated,
          },
        } as never;
      }
      return { data: undefined, error: { detail: "x" } } as never;
    });

    render(<AnalyticsPage />, { wrapper });
    const panel = await screen.findByRole("region", { name: "Saúde da fila OTLP" });
    expect(await screen.findByText("Fila ativa sem pendências")).toBeInTheDocument();
    expect(panel).toHaveTextContent("Lotes pendentes0");
    expect(panel).toHaveTextContent("Lotes isolados2");
    expect(panel).toHaveTextContent("Os lotes isolados pertencem a outras configurações OTLP.");
    expect(screen.getByText("há 2 horas")).toHaveAttribute("datetime", oldestIsolated);
  });

  it.each([
    { platform: "Win32", modifier: "Control", label: "Ctrl" },
    { platform: "MacIntel", modifier: "Meta", label: "Cmd" },
  ])(
    "mantém o limite salvo e aplica os atalhos do $platform",
    async ({ platform, modifier, label }) => {
      const platformMock = vi.spyOn(navigator, "platform", "get").mockReturnValue(platform);
      onTestFinished(() => {
        platformMock.mockRestore();
      });
      const keys = modifier === "Meta" ? { metaKey: true } : { ctrlKey: true };
      const otherKeys = modifier === "Meta" ? { ctrlKey: true } : { metaKey: true };
      const oldestIsolated = new Date(Date.now() - 30 * 60 * 60 * 1000).toISOString();
      vi.mocked(client.GET).mockImplementation(
        async (path) =>
          (path === "/api/v1/operations/otlp-queue"
            ? {
                data: {
                  status: "idle",
                  pending_batches: 0,
                  isolated_batches: 2,
                  oldest_isolated_at: oldestIsolated,
                },
              }
            : { data: undefined, error: { detail: "x" } }) as never,
      );

      const view = render(<AnalyticsPage />, { wrapper });
      expect(await screen.findByText(/espera há mais de 24 horas/)).toBeVisible();
      fireEvent.click(screen.getByText("Limite do aviso · 24 horas"));
      fireEvent.change(screen.getByLabelText("Limite em horas"), { target: { value: "48" } });
      fireEvent.click(screen.getByRole("button", { name: "Salvar limite" }));
      expect(screen.queryByText(/espera há mais de/)).not.toBeInTheDocument();
      view.unmount();

      const reopened = render(<AnalyticsPage />, { wrapper });
      fireEvent.click(await screen.findByText("Limite do aviso · 48 horas"));
      expect(screen.getByLabelText("Limite em horas")).toHaveValue(48);
      expect(screen.queryByText(/espera há mais de/)).not.toBeInTheDocument();
      fireEvent.change(screen.getByLabelText("Limite em horas"), { target: { value: "1" } });
      fireEvent.click(screen.getByRole("button", { name: "Salvar limite" }));
      expect(screen.getByText(/espera há mais de 1 hora\./)).toBeVisible();
      fireEvent.change(screen.getByLabelText("Limite em horas"), { target: { value: "48" } });
      fireEvent.click(screen.getByRole("button", { name: "Salvar limite" }));
      expect(screen.queryByText(/espera há mais de/)).not.toBeInTheDocument();

      fireEvent.click(screen.getByRole("button", { name: "Restaurar 24 horas" }));
      expect(screen.getByText(/espera há mais de 24 horas/)).toBeVisible();
      expect(screen.getByLabelText("Limite em horas")).toHaveValue(24);
      expect(screen.getByText("Limite restaurado para 24 horas.")).toHaveAttribute(
        "role",
        "status",
      );

      const restore = screen.getByRole("button", { name: "Restaurar 24 horas" });
      fireEvent.click(restore);
      const undo = screen.getByRole("button", { name: "Desfazer" });
      expect(undo).toHaveAttribute("aria-keyshortcuts", modifier + "+Z");
      expect(undo).toHaveTextContent(label + "+Z");
      const limitField = screen.getByLabelText("Limite em horas");
      expect(fireEvent.keyDown(limitField, { key: "z", ...keys })).toBe(true);
      expect(limitField).toHaveValue(24);
      undo.focus();
      expect(fireEvent.keyDown(undo, { key: "z", ...otherKeys })).toBe(true);
      expect(fireEvent.keyDown(undo, { key: "Z", ...keys, shiftKey: true })).toBe(true);
      expect(fireEvent.keyDown(undo, { key: "z", ...keys })).toBe(false);
      expect(screen.getByText("Limite do aviso · 48 horas")).toBeVisible();
      expect(screen.getByLabelText("Limite em horas")).toHaveValue(48);
      expect(screen.queryByText(/espera há mais de/)).not.toBeInTheDocument();
      expect(screen.queryByRole("button", { name: "Desfazer" })).not.toBeInTheDocument();
      expect(screen.getByText("Limite voltou para 48 horas.")).toHaveAttribute("role", "status");

      const redo = screen.getByRole("button", { name: "Refazer" });
      expect(redo).toHaveFocus();
      expect(redo).toHaveAttribute("aria-keyshortcuts", modifier + "+Shift+Z");
      expect(redo).toHaveTextContent(label + "+Shift+Z");
      expect(fireEvent.keyDown(redo, { key: "Z", ...keys, shiftKey: true })).toBe(false);
      expect(screen.getByLabelText("Limite em horas")).toHaveValue(24);
      expect(screen.getByText(/espera há mais de 24 horas/)).toBeVisible();
      expect(screen.getByRole("button", { name: "Desfazer" })).toHaveFocus();
      expect(screen.queryByRole("button", { name: "Refazer" })).not.toBeInTheDocument();

      reopened.unmount();

      render(<AnalyticsPage />, { wrapper });
      expect(await screen.findByText(/espera há mais de 24 horas/)).toBeVisible();
      fireEvent.click(screen.getByText("Limite do aviso · 24 horas"));
      const field = screen.getByLabelText("Limite em horas");
      expect(screen.queryByText("Limite restaurado para 24 horas.")).not.toBeInTheDocument();
      expect(screen.queryByRole("button", { name: "Refazer" })).not.toBeInTheDocument();
      fireEvent.change(field, { target: { value: "0" } });
      fireEvent.click(screen.getByRole("button", { name: "Restaurar 24 horas" }));
      expect(field).toHaveValue(24);
      expect(screen.getByText("Limite restaurado para 24 horas.")).toBeVisible();
      expect(screen.queryByRole("button", { name: "Desfazer" })).not.toBeInTheDocument();
      fireEvent.change(field, { target: { value: "36" } });
      expect(screen.queryByText("Limite restaurado para 24 horas.")).not.toBeInTheDocument();
    },
  );

  it.each([
    ["abaixo do limite", -1, false],
    ["no limite", 0, false],
    ["acima do limite", 1, true],
  ])("controla o aviso de lote isolado %s de 24 horas", async (_, offsetMs, showWarning) => {
    const now = Date.parse("2026-03-12T12:00:00Z");
    const oldestIsolated = new Date(now - 24 * 60 * 60 * 1000 - offsetMs).toISOString();
    const clock = vi.spyOn(Date, "now").mockReturnValue(now);
    try {
      vi.mocked(client.GET).mockImplementation(
        async (path: string) =>
          (path.endsWith("/otlp-queue")
            ? {
                data: {
                  status: "idle",
                  pending_batches: 0,
                  isolated_batches: 2,
                  oldest_isolated_at: oldestIsolated,
                },
              }
            : { data: undefined, error: { detail: "x" } }) as never,
      );

      render(<AnalyticsPage />, { wrapper });
      await screen.findByText("Fila ativa sem pendências");
      const warning = screen.queryByText("O lote isolado mais antigo espera há mais de 24 horas.");
      if (showWarning) {
        expect(warning).toBeVisible();
        expect(warning).toHaveAttribute("role", "status");
      } else {
        expect(warning).not.toBeInTheDocument();
      }
    } finally {
      clock.mockRestore();
    }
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
