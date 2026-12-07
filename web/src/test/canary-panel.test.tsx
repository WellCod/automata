import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { CanaryPanel } from "@/components/canary-panel";
import type { components } from "@/lib/api/schema.d.ts";

vi.mock("@/lib/api/client", () => ({
  default: { GET: vi.fn(), POST: vi.fn(), PATCH: vi.fn(), DELETE: vi.fn() },
}));

import client from "@/lib/api/client";

const ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa";

const payload = {
  schema_version: 2 as const,
  model_id: "claude-sonnet-4-6",
  instructions: { persona: "", situation: "", tone: "", objective: "", guardrails: "" },
  mcp_servers: [],
  capabilities: { extended_thinking: false, structured_output: false, vision: false },
  metadata: {},
};

function version(id: string, n: number, status: "draft" | "published") {
  return {
    id,
    version_number: n,
    label: null,
    status,
    author: "panel",
    created_at: "2026-11-01T10:00:00Z",
    name: "Agente",
    description: "Descrição fictícia",
    payload,
  };
}

const versions = [version("v3", 3, "draft"), version("v2", 2, "published")];

function stats(id: string, n: number, extra: object = {}) {
  return {
    version_id: id,
    version_number: n,
    runs: 40,
    errors: 2,
    error_rate: 0.05,
    p50_ms: 900,
    p95_ms: 2400,
    avg_cost: 0.0031,
    suite: null,
    ...extra,
  };
}

const inactive = { active: false, percent: null, started_at: null, current: null, canary: null };
const active = {
  active: true,
  percent: 20,
  started_at: "2026-11-10T10:00:00Z",
  current: stats("v2", 2),
  canary: stats("v4", 4, {
    runs: 10,
    errors: 0,
    error_rate: 0,
    suite: { status: "completed", total: 5, passed: 5, failed: 0, created_at: "x" },
  }),
};

function renderPanel(
  options: {
    choices?: components["schemas"]["AgentConfigVersionDetail"][];
    current?: string;
    draft?: string;
  } = { draft: "v3" },
) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <CanaryPanel
        configId={ID}
        versions={options.choices ?? versions}
        currentVersionId={options.current ?? "v2"}
        draftVersionId={options.draft}
      />
    </QueryClientProvider>,
  );
}

beforeEach(() => vi.resetAllMocks());

describe("CanaryPanel", () => {
  it("liga o canário a partir do rascunho com o percentual escolhido", async () => {
    vi.mocked(client.GET).mockResolvedValue({ data: inactive } as never);
    vi.mocked(client.POST).mockResolvedValue({ data: active } as never);
    renderPanel();

    const percent = await screen.findByRole("spinbutton");
    await userEvent.clear(percent);
    await userEvent.type(percent, "20");
    await userEvent.click(screen.getByRole("button", { name: "Ligar canário" }));

    await waitFor(() =>
      expect(client.POST).toHaveBeenCalledWith("/api/v1/configs/{config_id}/canary", {
        params: { path: { config_id: ID } },
        body: { percent: 20, version_id: null },
      }),
    );
  });

  const publishedChoices = [
    version("v5", 5, "published"),
    {
      ...version("v3", 3, "published"),
      payload: { ...payload, mcp_servers: [{ server_id: ID, tools: ["consultar_status"] }] },
    },
    version("v1", 1, "published"),
  ];
  const unavailable = "Ferramentas MCP indisponíveis em 'crm_ficticio': consultar_status.";

  it("mostra a ferramenta ausente e bloqueia a liberação gradual da versão selecionada", async () => {
    vi.mocked(client.GET).mockImplementation(
      async (path: string) =>
        (path.endsWith("/mcp-check")
          ? { data: { issues: [unavailable] } }
          : { data: inactive }) as never,
    );
    renderPanel({ choices: publishedChoices, current: "v5" });

    expect(await screen.findByText(unavailable)).toBeInTheDocument();
    const start = screen.getByRole("button", { name: "Ligar canário" });
    expect(start).toBeDisabled();
    await userEvent.click(start);
    expect(client.POST).not.toHaveBeenCalled();
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Versão" }), "v1");
    expect(screen.queryByText(unavailable)).not.toBeInTheDocument();
    expect(start).toBeEnabled();
  });

  it("revalida o catálogo da versão selecionada e libera o canário quando a ferramenta volta", async () => {
    let issues = [unavailable];
    vi.mocked(client.GET).mockImplementation(
      async (path: string) =>
        (path.endsWith("/mcp-check") ? { data: { issues } } : { data: inactive }) as never,
    );
    renderPanel({ choices: publishedChoices, current: "v5" });

    const retry = await screen.findByRole("button", { name: "Verificar novamente" });
    const start = screen.getByRole("button", { name: "Ligar canário" });
    await userEvent.click(retry);
    await waitFor(() => expect(retry).toBeEnabled());
    expect(start).toBeDisabled();
    expect(screen.getByRole("alert")).toHaveTextContent(unavailable);

    issues = [];
    await userEvent.click(retry);
    await waitFor(() => expect(start).toBeEnabled());
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Versão" })).toHaveValue("v3");
    expect(client.POST).not.toHaveBeenCalled();
  });

  it("mostra na própria liberação uma falha detectada depois da checagem", async () => {
    vi.mocked(client.GET).mockImplementation(
      async (path: string) =>
        (path.endsWith("/mcp-check") ? { data: { issues: [] } } : { data: inactive }) as never,
    );
    vi.mocked(client.POST).mockResolvedValue({ error: { detail: unavailable } } as never);
    renderPanel({ choices: publishedChoices, current: "v5" });

    const start = await screen.findByRole("button", { name: "Ligar canário" });
    await waitFor(() => expect(start).toBeEnabled());
    await userEvent.click(start);
    expect(await screen.findByRole("alert")).toHaveTextContent(unavailable);
    expect(client.POST).toHaveBeenCalledWith("/api/v1/configs/{config_id}/canary", {
      params: { path: { config_id: ID } },
      body: { percent: 10, version_id: "v3" },
    });
  });

  it("mostra a comparação e promove depois de confirmar", async () => {
    vi.mocked(client.GET).mockImplementation(
      async (path: string) =>
        (path.endsWith("/mcp-check") ? { data: { issues: [] } } : { data: active }) as never,
    );
    vi.mocked(client.POST).mockResolvedValue({ data: inactive } as never);
    renderPanel();

    expect(await screen.findByText("Canário: v4 em 20% das conversas")).toBeInTheDocument();
    expect(screen.getByText("v2 (vigente)")).toBeInTheDocument();
    expect(screen.getByText("5 de 5")).toBeInTheDocument();
    expect(screen.getAllByText("2,4 s")).toHaveLength(2);

    await userEvent.click(screen.getByRole("button", { name: "Promover v4" }));
    expect(client.POST).not.toHaveBeenCalled();
    const confirm = screen.getByRole("button", { name: "Confirmar promoção" });
    await waitFor(() => expect(confirm).toBeEnabled());
    await userEvent.click(confirm);
    await waitFor(() =>
      expect(client.POST).toHaveBeenCalledWith("/api/v1/configs/{config_id}/canary/promote", {
        params: { path: { config_id: ID } },
      }),
    );
  });

  const v3Canary = { ...active, current: stats("v5", 5), canary: stats("v3", 3) };

  it("mostra a ferramenta removida na confirmação e bloqueia a promoção", async () => {
    vi.mocked(client.GET).mockImplementation(
      async (path: string) =>
        (path.endsWith("/mcp-check")
          ? { data: { issues: [unavailable] } }
          : { data: v3Canary }) as never,
    );
    renderPanel({ choices: publishedChoices, current: "v5" });

    await userEvent.click(await screen.findByRole("button", { name: "Promover v3" }));
    const confirmation = within(screen.getByRole("alertdialog"));
    expect(await confirmation.findByText(unavailable)).toBeInTheDocument();
    const confirm = confirmation.getByRole("button", { name: "Confirmar promoção" });
    expect(confirm).toBeDisabled();
    await userEvent.click(confirm);
    expect(client.POST).not.toHaveBeenCalled();
    expect(screen.getByText("v5 (vigente)")).toBeInTheDocument();

    await userEvent.click(confirmation.getByRole("button", { name: "Cancelar" }));
    await userEvent.click(screen.getByRole("button", { name: "Desligar" }));
    expect(
      within(screen.getByRole("alertdialog")).getByRole("button", { name: /^Confirmar$/ }),
    ).toBeEnabled();
  });

  it("mostra na confirmação o bloqueio detectado pela API após a checagem", async () => {
    vi.mocked(client.GET).mockImplementation(
      async (path: string) =>
        (path.endsWith("/mcp-check") ? { data: { issues: [] } } : { data: v3Canary }) as never,
    );
    vi.mocked(client.POST).mockResolvedValue({ error: { detail: unavailable } } as never);
    renderPanel({ choices: publishedChoices, current: "v5" });

    await userEvent.click(await screen.findByRole("button", { name: "Promover v3" }));
    const confirmation = within(screen.getByRole("alertdialog"));
    const confirm = confirmation.getByRole("button", { name: "Confirmar promoção" });
    await waitFor(() => expect(confirm).toBeEnabled());
    await userEvent.click(confirm);
    expect(await confirmation.findByRole("alert")).toHaveTextContent(unavailable);
    expect(screen.getByText("v5 (vigente)")).toBeInTheDocument();

    const retry = confirmation.getByRole("button", { name: "Verificar novamente" });
    await waitFor(() => expect(retry).toBeEnabled());
    await userEvent.click(retry);
    await waitFor(() => expect(confirmation.queryByRole("alert")).not.toBeInTheDocument());
    expect(confirm).toBeEnabled();
    expect(client.POST).toHaveBeenCalledTimes(1);
  });

  it("bloqueia aumentar o percentual com ferramenta ausente e permite reduzir e desligar", async () => {
    let canaryState = v3Canary;
    vi.mocked(client.GET).mockImplementation(
      async (path: string) =>
        (path.endsWith("/mcp-check")
          ? { data: { issues: [unavailable] } }
          : { data: canaryState }) as never,
    );
    vi.mocked(client.PATCH).mockImplementation(async () => {
      canaryState = { ...v3Canary, percent: 5 };
      return { data: canaryState } as never;
    });
    vi.mocked(client.DELETE).mockImplementation(async () => {
      canaryState = { ...v3Canary, active: false };
      return { data: canaryState } as never;
    });
    renderPanel({ choices: publishedChoices, current: "v5" });

    const percent = await screen.findByRole("spinbutton");
    await userEvent.clear(percent);
    await userEvent.type(percent, "40");
    expect(await screen.findByText(unavailable)).toBeInTheDocument();
    const adjust = screen.getByRole("button", { name: "Ajustar" });
    expect(adjust).toBeDisabled();
    await userEvent.click(adjust);
    expect(client.PATCH).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Desligar" })).toBeEnabled();

    await userEvent.clear(percent);
    await userEvent.type(percent, "5");
    expect(adjust).toBeEnabled();
    await userEvent.click(adjust);
    expect(await screen.findByText("Canário: v3 em 5% das conversas")).toBeInTheDocument();
    expect(screen.getByText("v5 (vigente)")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Desligar" }));
    await userEvent.click(
      within(screen.getByRole("alertdialog")).getByRole("button", { name: /^Confirmar$/ }),
    );
    expect(await screen.findByText("Liberação gradual")).toBeInTheDocument();
  });

  it("mostra o erro do aumento se a ferramenta sumir depois da checagem", async () => {
    vi.mocked(client.GET).mockImplementation(
      async (path: string) =>
        (path.endsWith("/mcp-check") ? { data: { issues: [] } } : { data: v3Canary }) as never,
    );
    vi.mocked(client.PATCH).mockResolvedValue({ error: { detail: unavailable } } as never);
    renderPanel({ choices: publishedChoices, current: "v5" });

    const percent = await screen.findByRole("spinbutton");
    await userEvent.clear(percent);
    await userEvent.type(percent, "40");
    const adjust = screen.getByRole("button", { name: "Ajustar" });
    await waitFor(() => expect(adjust).toBeEnabled());
    await userEvent.click(adjust);
    expect(await screen.findByRole("alert")).toHaveTextContent(unavailable);
    expect(screen.getByText("Canário: v3 em 20% das conversas")).toBeInTheDocument();
  });

  it("ajusta o percentual e desliga", async () => {
    vi.mocked(client.GET).mockImplementation(
      async (path: string) =>
        (path.endsWith("/mcp-check") ? { data: { issues: [] } } : { data: active }) as never,
    );
    vi.mocked(client.PATCH).mockResolvedValue({ data: { ...active, percent: 40 } } as never);
    vi.mocked(client.DELETE).mockResolvedValue({ data: inactive } as never);
    renderPanel();

    const percent = await screen.findByRole("spinbutton");
    await userEvent.clear(percent);
    await userEvent.type(percent, "40");
    const adjust = screen.getByRole("button", { name: "Ajustar" });
    await waitFor(() => expect(adjust).toBeEnabled());
    await userEvent.click(adjust);
    await waitFor(() =>
      expect(client.PATCH).toHaveBeenCalledWith("/api/v1/configs/{config_id}/canary", {
        params: { path: { config_id: ID } },
        body: { percent: 40 },
      }),
    );

    await userEvent.click(screen.getByRole("button", { name: "Desligar" }));
    await userEvent.click(screen.getByRole("button", { name: "Confirmar" }));
    await waitFor(() => expect(client.DELETE).toHaveBeenCalled());
  });
});
