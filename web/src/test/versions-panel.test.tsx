import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { VersionsPanel } from "@/components/versions-panel";
import { compareVersion, type ComparisonResult } from "@/lib/run-comparison";

vi.mock("@/lib/api/client", () => ({
  default: { GET: vi.fn(), POST: vi.fn() },
}));
// tem o próprio teste; aqui o GET falso devolve versões para qualquer rota
vi.mock("@/components/share-links", () => ({ ShareLinks: () => null }));
vi.mock("@/lib/run-comparison", () => ({ compareVersion: vi.fn() }));

import client from "@/lib/api/client";

const AGENT_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa";

const basePayload = {
  schema_version: 2 as const,
  model_id: "claude-sonnet-4-6",
  instructions: { persona: "A", situation: "", tone: "", objective: "", guardrails: "" },
  mcp_servers: [],
  capabilities: { extended_thinking: false, structured_output: false, vision: false },
  metadata: {},
};

const mockVersions = [
  {
    id: "v3",
    version_number: 3,
    label: null,
    status: "draft",
    author: "panel",
    created_at: "2025-06-03T10:00:00Z",
    name: "Nome do rascunho",
    description: "Descrição do rascunho",
    payload: { ...basePayload, model_id: "claude-opus-4-7" },
  },
  {
    id: "v2",
    version_number: 2,
    label: null,
    status: "published",
    author: "panel",
    created_at: "2025-06-02T10:00:00Z",
    name: "Nome publicado",
    description: "Descrição publicada",
    payload: basePayload,
  },
  {
    id: "v1",
    version_number: 1,
    label: null,
    status: "published",
    author: "panel",
    created_at: "2025-06-01T10:00:00Z",
    payload: basePayload,
  },
];

function makeQueryClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false } } });
}

function wrapper({ children }: { children: React.ReactNode }) {
  return <QueryClientProvider client={makeQueryClient()}>{children}</QueryClientProvider>;
}

describe("VersionsPanel", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(client.GET).mockResolvedValue({ data: mockVersions, error: undefined } as never);
    vi.mocked(client.POST).mockResolvedValue({
      data: {
        id: "v2",
        version_number: 2,
        label: null,
        status: "published",
        author: "panel",
        created_at: "2025-06-02T10:00:00Z",
      },
      error: undefined,
    } as never);
  });

  it("exibe a lista de versões", async () => {
    render(<VersionsPanel agentId={AGENT_ID} currentVersionId="v2" />, { wrapper });
    await waitFor(() => {
      expect(screen.getByText("v3")).toBeInTheDocument();
    });
    expect(screen.getByText("v2")).toBeInTheDocument();
    expect(screen.getByText("v1")).toBeInTheDocument();
  });

  it("exibe botão publicar quando há rascunho", async () => {
    render(<VersionsPanel agentId={AGENT_ID} currentVersionId="v2" />, { wrapper });
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Prévia de publicação" })).toBeInTheDocument();
    });
  });

  it("versão antiga com status de rascunho não conta como rascunho do config", async () => {
    render(<VersionsPanel agentId={AGENT_ID} currentVersionId="v2" draftVersionId={null} />, {
      wrapper,
    });
    await waitFor(() => expect(screen.getByText("v3")).toBeInTheDocument());
    expect(screen.queryByRole("button", { name: "Prévia de publicação" })).not.toBeInTheDocument();
  });

  it("não exibe botão publicar sem rascunho", async () => {
    vi.mocked(client.GET).mockResolvedValue({
      data: [mockVersions[1], mockVersions[2]],
      error: undefined,
    } as never);
    render(<VersionsPanel agentId={AGENT_ID} currentVersionId="v2" />, { wrapper });
    await waitFor(() => {
      expect(screen.getByText("v2")).toBeInTheDocument();
    });
    expect(screen.queryByRole("button", { name: "Prévia de publicação" })).not.toBeInTheDocument();
  });

  it("exibe diff de campos alterados no rascunho", async () => {
    render(<VersionsPanel agentId={AGENT_ID} currentVersionId="v2" />, { wrapper });
    await waitFor(() => {
      expect(screen.getByText(/modelo:/i)).toBeInTheDocument();
    });
    await userEvent.click(screen.getByRole("button", { name: "Prévia de publicação" }));
    const preview = screen.getByRole("dialog");
    expect(within(preview).getByText("Nome publicado")).toBeInTheDocument();
    expect(within(preview).getByText("Nome do rascunho")).toBeInTheDocument();
    expect(within(preview).getByText("Descrição publicada")).toBeInTheDocument();
    expect(within(preview).getByText("Descrição do rascunho")).toBeInTheDocument();
  });

  it("exibe botão reverter em versão publicada anterior", async () => {
    render(<VersionsPanel agentId={AGENT_ID} currentVersionId="v2" />, { wrapper });
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /reverter/i })).toBeInTheDocument();
    });
  });

  it("chama publish ao clicar em publicar rascunho", async () => {
    render(<VersionsPanel agentId={AGENT_ID} currentVersionId="v2" />, { wrapper });
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Prévia de publicação" })).toBeInTheDocument();
    });
    await userEvent.click(screen.getByRole("button", { name: "Prévia de publicação" }));
    expect(client.POST).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: /confirmar publicação/i }));
    await waitFor(() => {
      expect(client.POST).toHaveBeenCalledWith(
        "/api/v1/configs/{config_id}/publish",
        expect.objectContaining({
          params: { path: { config_id: AGENT_ID } },
          body: { draft_version_id: "v3", current_version_id: "v2" },
        }),
      );
    });
  });

  it("chama rollback ao clicar em reverter", async () => {
    render(<VersionsPanel agentId={AGENT_ID} currentVersionId="v2" />, { wrapper });
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /reverter/i })).toBeInTheDocument();
    });
    await userEvent.click(screen.getByRole("button", { name: /reverter/i }));
    expect(client.POST).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: /confirmar reversão/i }));
    await waitFor(() => {
      expect(client.POST).toHaveBeenCalledWith(
        "/api/v1/configs/{config_id}/rollback",
        expect.objectContaining({
          params: { path: { config_id: AGENT_ID } },
          body: { version_id: "v1" },
        }),
      );
    });
  });

  it("identifica a ferramenta MCP ausente e bloqueia a confirmação", async () => {
    const issue = "Ferramentas MCP indisponíveis em 'crm_ficticio': consultar_status.";
    vi.mocked(client.GET).mockImplementation((async (path: string) => {
      if (path.endsWith("/mcp-check")) return { data: { issues: [issue] } };
      return {
        data: [
          ...mockVersions.slice(0, 2),
          {
            ...mockVersions[2],
            payload: {
              ...basePayload,
              mcp_servers: [{ server_id: "crm", tools: ["consultar_status"] }],
            },
          },
        ],
      };
    }) as never);

    render(<VersionsPanel agentId={AGENT_ID} currentVersionId="v2" />, { wrapper });
    await userEvent.click(await screen.findByRole("button", { name: /^Reverter$/ }));
    const dialog = within(await screen.findByRole("alertdialog", { name: "Confirmar" }));
    expect(await dialog.findByText(issue)).toBeVisible();
    expect(dialog.getByRole("button", { name: "Confirmar reversão" })).toBeDisabled();
    expect(screen.getByText("Ativa")).toBeVisible();
    expect(client.POST).not.toHaveBeenCalled();
  });

  it("mantém a confirmação aberta se o catálogo mudar antes do rollback", async () => {
    vi.mocked(client.POST).mockResolvedValue({
      error: { detail: "Ferramentas MCP indisponíveis em 'crm_ficticio': consultar_status." },
    } as never);
    render(<VersionsPanel agentId={AGENT_ID} currentVersionId="v2" />, { wrapper });
    await userEvent.click(await screen.findByRole("button", { name: /^Reverter$/ }));
    const dialog = within(await screen.findByRole("alertdialog", { name: "Confirmar" }));
    await userEvent.click(dialog.getByRole("button", { name: "Confirmar reversão" }));
    expect(await dialog.findByRole("alert")).toHaveTextContent("consultar_status");
    expect(dialog.getByRole("button", { name: "Confirmar reversão" })).toBeDisabled();
  });

  it("cancelar a confirmação não publica", async () => {
    render(<VersionsPanel agentId={AGENT_ID} currentVersionId="v2" />, { wrapper });
    await userEvent.click(await screen.findByRole("button", { name: "Prévia de publicação" }));
    await userEvent.click(screen.getByRole("button", { name: /cancelar/i }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(client.POST).not.toHaveBeenCalled();
  });

  it("mostra links do impacto sem sair da prévia de publicação", async () => {
    vi.mocked(client.GET).mockImplementation((async (path: string) => {
      if (path === "/api/v1/configs/{config_id}/publication-impact") {
        return {
          data: {
            teams: [{ id: "team", name: "Time de suporte", versions: ["current"] }],
            workflows: [
              {
                id: "workflow",
                name: "Triagem",
                versions: ["current"],
                direct: false,
                via_teams: ["Time de suporte"],
              },
            ],
          },
        };
      }
      return { data: path === "/api/v1/configs/{config_id}/versions" ? mockVersions : {} };
    }) as never);
    render(<VersionsPanel agentId={AGENT_ID} currentVersionId="v2" showPublicationImpact />, {
      wrapper,
    });
    await userEvent.click(await screen.findByRole("button", { name: "Prévia de publicação" }));
    const impact = within(await screen.findByRole("region", { name: "Impacto da publicação" }));
    const team = await impact.findByRole("link", { name: /^Time de suporte.*Versão ativa/ });
    expect(team).toHaveAttribute("href", "/times/team");
    expect(team).toHaveAttribute("target", "_blank");
    expect(impact.getByRole("link", { name: /Triagem.*Via time Time de suporte/ })).toHaveAttribute(
      "href",
      "/workflows/workflow",
    );
    expect(client.POST).not.toHaveBeenCalled();
  });

  it("avisa que alterações não salvas ficam fora da publicação", async () => {
    render(<VersionsPanel agentId={AGENT_ID} currentVersionId="v2" hasUnsavedChanges />, {
      wrapper,
    });
    await userEvent.click(await screen.findByRole("button", { name: "Prévia de publicação" }));
    expect(screen.getByText(/alterações não salvas/i)).toBeInTheDocument();
  });

  it("compara as versões da prévia e libera a publicação quando as duas terminam", async () => {
    let finish!: (value: ComparisonResult) => void;
    const execution = new Promise<ComparisonResult>((resolve) => {
      finish = resolve;
    });
    vi.mocked(compareVersion).mockImplementation(async ({ version }) => ({
      ...(await execution),
      response: `Resposta da versão ${version.id}`,
    }));

    const user = userEvent.setup();
    render(<VersionsPanel agentId={AGENT_ID} currentVersionId="v2" comparisonKind="agents" />, {
      wrapper,
    });
    await user.click(await screen.findByRole("button", { name: "Prévia de publicação" }));
    const preview = within(await screen.findByRole("dialog", { name: "Prévia de publicação" }));
    expect(preview.queryByRole("textbox", { name: "Mensagem de teste" })).not.toBeInTheDocument();
    await user.click(preview.getByRole("button", { name: "Comparar versões" }));
    await user.type(preview.getByRole("textbox", { name: "Mensagem de teste" }), "Qual é o prazo?");
    await user.click(preview.getByRole("button", { name: "Executar comparação" }));
    expect(
      vi.mocked(compareVersion).mock.calls.map(([run]) => [run.version.id, run.message]),
    ).toEqual([
      ["v2", "Qual é o prazo?"],
      ["v3", "Qual é o prazo?"],
    ]);
    expect(preview.getByRole("button", { name: "Confirmar publicação" })).toBeDisabled();
    await user.keyboard("{Escape}");
    expect(screen.getByRole("dialog", { name: "Prévia de publicação" })).toBeInTheDocument();

    finish({
      status: "done",
      response: "",
      tools: ["consultar_pedido"],
      duration: 800,
      observedTime: false,
      cost: 0.004,
    });
    expect(await preview.findByText("Resposta da versão v2")).toBeInTheDocument();
    expect(await preview.findByText("Resposta da versão v3")).toBeInTheDocument();
    await waitFor(() =>
      expect(preview.getByRole("button", { name: "Confirmar publicação" })).toBeEnabled(),
    );
    await user.click(preview.getByRole("button", { name: "Recolher comparação" }));
    await user.click(preview.getByRole("button", { name: "Comparar versões" }));
    expect(preview.getByText("Resposta da versão v3")).toBeVisible();
    expect(client.POST).not.toHaveBeenCalled();
  });

  it("oferece a comparação depois da primeira publicação", async () => {
    const user = userEvent.setup();
    render(<VersionsPanel agentId={AGENT_ID} draftVersionId="v3" comparisonKind="agents" />, {
      wrapper,
    });
    await user.click(await screen.findByRole("button", { name: "Prévia de publicação" }));
    const preview = within(screen.getByRole("dialog", { name: "Prévia de publicação" }));
    expect(preview.getByText("Esta será a primeira versão em produção.")).toBeVisible();
    expect(preview.queryByRole("button", { name: "Comparar versões" })).not.toBeInTheDocument();
  });

  it("roda a suíte no rascunho revisado e atualiza o gate dentro da prévia", async () => {
    const user = userEvent.setup();
    const run = {
      id: "run-draft",
      version_id: "v3",
      status: "queued",
      passed: 0,
      failed: 0,
      not_evaluated: 0,
      total: 2,
    };
    let settings = {
      require_passing_evals: true,
      draft_version_id: "v3",
      draft_run: null as typeof run | null,
      can_publish: false,
      reason: "a suíte ainda não rodou no rascunho atual" as string | null,
    };
    vi.mocked(client.GET).mockImplementation((async (path: string) => {
      const data: Record<string, unknown> = {
        "/api/v1/configs/{config_id}/versions": mockVersions,
        "/api/v1/configs/{config_id}/eval-settings": settings,
        "/api/v1/configs/{config_id}/eval-cases": [{ id: "case", checks: [{ type: "judge" }] }],
        "/api/v1/models/capabilities": { "gpt-4o-mini": { structured_output: true } },
      };
      return { data: data[path] };
    }) as never);
    vi.mocked(client.POST).mockImplementation((async () => {
      settings = { ...settings, draft_run: run, reason: "a suíte está em andamento" };
      return { data: run };
    }) as never);

    render(<VersionsPanel agentId={AGENT_ID} currentVersionId="v2" suite canRunSuite />, {
      wrapper,
    });
    await user.click(await screen.findByRole("button", { name: "Prévia de publicação" }));
    const preview = within(screen.getByRole("dialog", { name: "Prévia de publicação" }));
    const judge = await preview.findByRole("combobox", { name: "Modelo do juiz" });
    const start = preview.getByRole("button", { name: "Rodar suíte" });
    expect(start).toBeDisabled();
    await preview.findByRole("option", { name: "gpt-4o-mini" });
    await user.selectOptions(judge, "gpt-4o-mini");
    await user.click(start);

    expect(client.POST).toHaveBeenCalledWith("/api/v1/configs/{config_id}/eval-runs", {
      params: { path: { config_id: AGENT_ID } },
      body: { version_id: "v3", judge_model: "gpt-4o-mini" },
    });
    expect(await preview.findByText("A suíte está na fila para este rascunho.")).toBeVisible();
    expect(preview.getByRole("button", { name: "Suíte em andamento" })).toBeDisabled();
    expect(preview.getByRole("button", { name: "Confirmar publicação" })).toBeDisabled();

    settings = {
      ...settings,
      draft_run: { ...run, status: "completed", passed: 2 },
      can_publish: true,
      reason: null,
    };
    expect(await preview.findByText("2 de 2 passaram", {}, { timeout: 6_000 })).toBeVisible();
    expect(preview.getByRole("button", { name: "Confirmar publicação" })).toBeEnabled();
    expect(client.POST).toHaveBeenCalledTimes(1);
  }, 10_000);

  it("usa a versão ativa do agente, não a publicada mais recente", async () => {
    // depois de reverter para v1, v2 continua publicada mas não está ativa
    render(<VersionsPanel agentId={AGENT_ID} currentVersionId="v1" />, { wrapper });
    const v1 = (await screen.findByText("v1")).closest("li")!;
    const v2 = screen.getByText("v2").closest("li")!;
    expect(within(v1).getByText(/ativa/i)).toBeInTheDocument();
    expect(within(v1).queryByRole("button", { name: /reverter/i })).not.toBeInTheDocument();
    expect(within(v2).getByRole("button", { name: /reverter/i })).toBeInTheDocument();
  });

  it("exibe estado de lista vazia", async () => {
    vi.mocked(client.GET).mockResolvedValue({ data: [], error: undefined } as never);
    render(<VersionsPanel agentId={AGENT_ID} currentVersionId="v2" />, { wrapper });
    await waitFor(() => {
      expect(screen.getByText("Nenhuma versão salva.")).toBeInTheDocument();
    });
  });

  it("exibe erro quando API falha", async () => {
    vi.mocked(client.GET).mockResolvedValue({
      data: undefined,
      error: { detail: "erro" },
    } as never);
    render(<VersionsPanel agentId={AGENT_ID} currentVersionId="v2" />, { wrapper });
    await waitFor(() => {
      expect(screen.getByText("Erro ao carregar versões.")).toBeInTheDocument();
    });
  });
});

describe("VersionsPanel com suíte", () => {
  const settings = (overrides: object) => ({
    require_passing_evals: true,
    draft_version_id: "v3",
    draft_run: null,
    can_publish: false,
    reason: "a suíte ainda não rodou no rascunho atual",
    ...overrides,
  });

  function mockGet(evalSettings: object, evalDetail?: object) {
    vi.mocked(client.GET).mockImplementation(async (path: string) => {
      const data: Record<string, unknown> = {
        "/api/v1/configs/{config_id}/versions": mockVersions,
        "/api/v1/configs/{config_id}/eval-settings": evalSettings,
        "/api/v1/configs/{config_id}/eval-runs/{run_id}": evalDetail,
        "/api/v1/configs/{config_id}/eval-cases": [{ id: "c1" }],
        "/api/v1/models/prices": { "claude-opus-4-7": { input: 15, output: 75 } },
      };
      return { data: data[path], error: undefined } as never;
    });
  }

  beforeEach(() => vi.clearAllMocks());
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("gate bloqueia o publicar enquanto a suíte não passa no rascunho", async () => {
    mockGet(settings({}));
    render(<VersionsPanel agentId={AGENT_ID} currentVersionId="v2" suite />, { wrapper });
    await userEvent.click(await screen.findByRole("button", { name: "Prévia de publicação" }));
    const preview = await screen.findByRole("dialog", { name: "Prévia de publicação" });
    expect(
      await within(preview).findByText("A suíte ainda não rodou neste rascunho."),
    ).toBeInTheDocument();
    expect(within(preview).getByRole("status")).toHaveTextContent(
      "Publicação bloqueada pela regra de testes",
    );
    expect(within(preview).getByRole("button", { name: "Confirmar publicação" })).toBeDisabled();
  });

  it("permite consultar o esperado, a resposta e o motivo de cada falha na prévia", async () => {
    mockGet(
      settings({
        draft_run: { id: "run-v3", status: "completed", passed: 1, failed: 3, total: 4 },
      }),
      {
        status: "completed",
        results: [
          {
            id: "fail-text",
            case_name: "Prazo de devolução",
            status: "failed",
            output: "Você tem 7 dias para devolver o produto.",
            checks: [
              {
                type: "text",
                passed: false,
                rules: [
                  { kind: "contains", value: "30 dias", passed: false },
                  { kind: "contains", value: "nota fiscal", passed: true },
                ],
              },
              { type: "judge", passed: true, reason: "Tom cordial" },
            ],
          },
          {
            id: "fail-tools",
            case_name: "Consultar pedido",
            status: "failed",
            checks: [{ type: "tools", passed: false, expected: ["buscar_pedido"] }],
            tools_called: ["buscar_cliente"],
          },
          {
            id: "error",
            case_name: "Atendimento fora do horário",
            status: "error",
            checks: [
              { type: "text", passed: null, rules: [{ kind: "contains", value: "horário" }] },
            ],
            output: null,
            error: "tempo esgotado",
          },
          { id: "pass", case_name: "Saudação inicial", status: "passed", checks: [] },
        ],
      },
    );
    render(<VersionsPanel agentId={AGENT_ID} currentVersionId="v2" suite />, { wrapper });
    await userEvent.click(await screen.findByRole("button", { name: "Prévia de publicação" }));
    const preview = within(await screen.findByRole("dialog", { name: "Prévia de publicação" }));
    const failures = within(await preview.findByRole("list", { name: "Testes com falha" }));
    const textCase = failures.getByText("Prazo de devolução").closest("details")!;
    const toolCase = failures.getByText("Consultar pedido").closest("details")!;
    const errorCase = failures.getByText("Atendimento fora do horário").closest("details")!;
    for (const testCase of [textCase, toolCase, errorCase]) {
      expect(testCase).not.toHaveAttribute("open");
      expect(within(testCase).getByText("Resultado esperado")).not.toBeVisible();
    }
    await userEvent.click(within(textCase).getByText("Prazo de devolução"));
    expect(within(textCase).getByText("contém “30 dias”")).toBeVisible();
    expect(within(textCase).getByText("Você tem 7 dias para devolver o produto.")).toBeVisible();
    expect(toolCase).not.toHaveAttribute("open");

    await userEvent.click(within(toolCase).getByText("Consultar pedido"));
    expect(within(toolCase).getByText("buscar_pedido")).toBeVisible();
    expect(within(toolCase).getByText("Ferramentas chamadas: buscar_cliente")).toBeVisible();

    await userEvent.click(within(errorCase).getByText("Atendimento fora do horário"));
    expect(within(errorCase).getByText("contém “horário”")).toBeVisible();
    expect(within(errorCase).getByText("Nenhuma resposta registrada.")).toBeVisible();
    expect(within(errorCase).getByText("tempo esgotado")).toBeVisible();

    await userEvent.click(within(textCase).getByText("Prazo de devolução"));
    expect(within(textCase).getByText("Resposta original")).not.toBeVisible();
    expect(
      failures.queryByText(/nota fiscal|Tom cordial|Saudação inicial/),
    ).not.toBeInTheDocument();
    expect(client.GET).toHaveBeenCalledWith("/api/v1/configs/{config_id}/eval-runs/{run_id}", {
      params: { path: { config_id: AGENT_ID, run_id: "run-v3" } },
    });
  });

  it("mantém o resumo sem oferecer detalhes de testes expirados", async () => {
    mockGet(
      settings({
        draft_run: {
          id: "run-v3",
          status: "completed",
          passed: 1,
          failed: 1,
          total: 2,
          content_expired_at: "2026-12-07T00:00:00Z",
        },
      }),
    );
    render(<VersionsPanel agentId={AGENT_ID} currentVersionId="v2" suite />, { wrapper });
    await userEvent.click(await screen.findByRole("button", { name: "Prévia de publicação" }));
    const preview = within(await screen.findByRole("dialog", { name: "Prévia de publicação" }));
    expect(await preview.findByText(/Os detalhes expiraram/)).toBeVisible();
    expect(preview.getByRole("status")).toHaveTextContent("1 de 2");
    expect(preview.queryByRole("list", { name: "Testes com falha" })).toBeNull();
  });

  async function checkRetryShortcuts({
    platform,
    modifier,
    shortcutLabel,
  }: {
    platform: string;
    modifier: string;
    shortcutLabel: string;
  }) {
    vi.spyOn(window.navigator, "platform", "get").mockReturnValue(platform);
    const pointer = Object.assign(new EventTarget(), { matches: false });
    vi.stubGlobal("matchMedia", () => pointer);
    const otherModifier = modifier === "Meta" ? "Control" : "Meta";
    const isWindows = platform === "Win32";
    const undoKeys = "{" + modifier + ">}z{/" + modifier + "}";
    const redoKeys = "{" + modifier + ">}{Shift>}Z{/Shift}{/" + modifier + "}";
    localStorage.clear();
    localStorage.setItem("automata-retest-context-words", "3");
    const user = userEvent.setup();
    const checks = [
      {
        type: "text",
        passed: false,
        rules: [{ kind: "contains", value: "30 dias", passed: false }],
      },
    ];
    const result = {
      id: "suite-result",
      case_id: "case-1",
      case_name: "Prazo de devolução",
      status: "failed",
      checks,
      output:
        "A regra antiga foi revisada e diz que são 7 dias para devolver o produto desta compra.",
    };
    const queued = { id: "retry-run", total: 1, status: "queued", version_id: "v3" };
    let retryRun: object = queued;
    const secondCase = {
      ...result,
      id: "suite-second",
      case_id: "case-2",
      case_name: "Prazo de troca",
    };
    const secondRetryRun = {
      id: "retry-second",
      status: "completed",
      results: [{ ...secondCase, status: "passed", output: result.output.replace("7", "30") }],
    };
    vi.mocked(client.GET).mockImplementation((async (
      path: string,
      options?: { params: { path: { run_id: string } } },
    ) => {
      if (path === "/api/v1/configs/{config_id}/eval-runs/{run_id}") {
        return {
          data:
            options?.params.path.run_id === queued.id
              ? retryRun
              : options?.params.path.run_id === secondRetryRun.id
                ? secondRetryRun
                : { status: "completed", results: [result, secondCase] },
        };
      }
      const data: Record<string, unknown> = {
        "/api/v1/configs/{config_id}/versions": mockVersions,
        "/api/v1/configs/{config_id}/eval-settings": settings({
          draft_run: { id: "suite-run", status: "completed", passed: 0, failed: 2, total: 2 },
        }),
        "/api/v1/configs/{config_id}/eval-cases": [
          { id: result.case_id, checks: [{ type: "text" }] },
        ],
      };
      return { data: data[path] };
    }) as never);
    vi.mocked(client.POST).mockResolvedValue({ data: queued } as never);

    render(
      <VersionsPanel
        agentId={AGENT_ID}
        currentVersionId="v2"
        suite
        canRunSuite
        comparisonKind="agents"
      />,
      {
        wrapper,
      },
    );
    await user.click(await screen.findByRole("button", { name: "Prévia de publicação" }));
    const preview = within(screen.getByRole("dialog", { name: "Prévia de publicação" }));
    await user.click(await preview.findByText(result.case_name));
    const item = within(preview.getByText(result.case_name).closest("details")!);
    const original = within(item.getByText("Resposta original").parentElement!);
    expect(original.getByText("falhou")).toBeVisible();
    expect(
      original.getByText(
        "A regra antiga foi revisada e diz que são 7 dias para devolver o produto desta compra.",
      ),
    ).toBeVisible();
    expect(item.queryByText("Resposta do reteste")).not.toBeInTheDocument();
    expect(item.queryByRole("button", { name: "Mostrar só diferenças" })).not.toBeInTheDocument();
    const run = item.getByRole("button", { name: "Rodar só este teste" });
    await user.click(run);

    expect(client.POST).toHaveBeenCalledWith(
      "/api/v1/configs/{config_id}/eval-runs/{run_id}/cases/{case_id}/retry",
      { params: { path: { config_id: AGENT_ID, run_id: "suite-run", case_id: "case-1" } } },
    );
    expect(await item.findByText("Teste na fila…")).toBeVisible();
    expect(run).toBeDisabled();

    retryRun = {
      ...queued,
      status: "completed",
      results: [
        {
          ...result,
          id: "retry-result",
          status: "passed",
          output:
            "A regra antiga foi revisada e diz que são 30 dias para devolver o produto desta compra.",
          checks: [{ type: "text", passed: true }],
        },
      ],
    };
    expect(await item.findByText("30", {}, { timeout: 6_000 })).toBeVisible();
    expect(item.getByText("passou no reteste")).toBeVisible();
    expect(item.getByText("contém “30 dias”")).toBeVisible();
    const retest = within(item.getByText("Resposta do reteste").parentElement!);
    expect(original.getByText("falhou")).toBeVisible();
    const removed = original.getByText("7", { selector: "del" });
    const added = retest.getByText("30", { selector: "ins" });
    expect(removed.parentElement).toHaveTextContent(
      "A regra antiga foi revisada e diz que são 7 dias para devolver o produto desta compra.",
    );
    expect(added.parentElement).toHaveTextContent(
      "A regra antiga foi revisada e diz que são 30 dias para devolver o produto desta compra.",
    );

    await user.click(item.getByRole("button", { name: "Mostrar só diferenças" }));
    expect(original.getByText("7", { selector: "del" }).parentElement?.textContent).toBe("7");
    expect(retest.getByText("30", { selector: "ins" }).parentElement?.textContent).toBe("30");
    expect(item.getByText("contém “30 dias”")).toBeVisible();
    expect(item.getByText("passou no reteste")).toBeVisible();

    const context = item.getByRole("checkbox", { name: "Mostrar contexto" });
    expect(context).not.toBeChecked();
    const selectName = { name: "Palavras de contexto antes e depois" };
    expect(item.queryByRole("combobox", selectName)).not.toBeInTheDocument();
    await user.click(context);
    expect(context).toBeChecked();
    const wordCount = item.getByRole("combobox", selectName);
    expect(wordCount).toHaveValue("3");
    await user.selectOptions(wordCount, "5");
    expect(
      within(wordCount)
        .getAllByRole("option")
        .map((option) => option.textContent),
    ).toEqual(["3 palavras", "5 palavras", "10 palavras"]);
    expect(original.getByText("7", { selector: "del" }).parentElement).toHaveTextContent(
      "… revisada e diz que são 7 dias para devolver o produto …",
    );
    expect(retest.getByText("30", { selector: "ins" }).parentElement).toHaveTextContent(
      "… revisada e diz que são 30 dias para devolver o produto …",
    );
    await user.selectOptions(wordCount, "3");
    expect(original.getByText("7", { selector: "del" }).parentElement).toHaveTextContent(
      "… diz que são 7 dias para devolver …",
    );
    expect(retest.getByText("30", { selector: "ins" }).parentElement).toHaveTextContent(
      "… diz que são 30 dias para devolver …",
    );
    await user.selectOptions(wordCount, "10");
    expect(original.getByText("7", { selector: "del" }).parentElement).toHaveTextContent(
      "A regra antiga foi revisada e diz que são 7 dias para devolver o produto desta compra.",
    );
    expect(retest.getByText("30", { selector: "ins" }).parentElement).toHaveTextContent(
      "A regra antiga foi revisada e diz que são 30 dias para devolver o produto desta compra.",
    );
    await user.click(context);
    expect(original.getByText("7", { selector: "del" }).parentElement?.textContent).toBe("7");

    await user.click(item.getByRole("button", { name: "Mostrar texto completo" }));
    expect(item.queryByRole("checkbox", { name: "Mostrar contexto" })).not.toBeInTheDocument();
    expect(original.getByText("7", { selector: "del" }).parentElement).toHaveTextContent(
      "A regra antiga foi revisada e diz que são 7 dias para devolver o produto desta compra.",
    );
    expect(retest.getByText("30", { selector: "ins" }).parentElement).toHaveTextContent(
      "A regra antiga foi revisada e diz que são 30 dias para devolver o produto desta compra.",
    );
    expect(retest.getByText("passou")).toBeVisible();
    expect(preview.getByText("0 de 2 passaram")).toBeVisible();
    expect(preview.getByRole("button", { name: "Confirmar publicação" })).toBeDisabled();

    vi.mocked(client.POST).mockResolvedValue({ data: secondRetryRun } as never);
    await user.click(item.getByRole("button", { name: "Mostrar só diferenças" }));
    await user.click(item.getByRole("checkbox", { name: "Mostrar contexto" }));

    async function retrySecondCase(dialog: HTMLElement) {
      const name = await within(dialog).findByText(secondCase.case_name);
      const second = within(name.closest("details")!);
      await user.click(name);
      await user.click(second.getByRole("button", { name: "Rodar só este teste" }));
      await second.findByText("passou no reteste");
      return second;
    }
    const second = await retrySecondCase(screen.getByRole("dialog"));
    expect(second.getByRole("button", { name: "Mostrar texto completo" })).toBeVisible();
    expect(second.getByRole("checkbox", { name: "Mostrar contexto" })).toBeChecked();
    const secondCount = second.getByRole("combobox", selectName);
    expect(secondCount).toHaveValue("10");
    await user.selectOptions(secondCount, "3");
    expect(item.getByRole("combobox", selectName)).toHaveValue("3");
    await user.click(second.getByRole("button", { name: "Desfazer" }));
    expect(secondCount).toHaveValue("10");

    await user.click(preview.getByRole("button", { name: "Cancelar" }));
    await user.click(await screen.findByRole("button", { name: "Prévia de publicação" }));
    const reopened = await retrySecondCase(screen.getByRole("dialog"));
    expect(reopened.getByRole("button", { name: "Mostrar texto completo" })).toBeVisible();
    expect(reopened.getByRole("checkbox", { name: "Mostrar contexto" })).toBeChecked();
    const reopenedCount = reopened.getByRole("combobox", selectName);
    expect(reopenedCount).toHaveValue("10");
    expect(reopened.getByRole("button", { name: "Desfazer" })).toBeEnabled();
    await user.click(reopened.getByRole("button", { name: "Refazer" }));
    expect(reopenedCount).toHaveValue("3");

    const reset = reopened.getByRole("button", { name: "Restaurar preferências padrão" });
    expect(reopened.queryByText("Preferências padrão restauradas.")).not.toBeInTheDocument();
    await user.click(reset);
    expect(reopened.getByText("Preferências padrão restauradas.")).toBeVisible();
    expect(reopened.getByText("Preferências padrão restauradas.")).toHaveAttribute(
      "role",
      "status",
    );
    expect(reset).toHaveFocus();
    expect(reopened.getByRole("button", { name: "Mostrar só diferenças" })).toBeVisible();
    expect(reopened.queryByRole("checkbox", { name: "Mostrar contexto" })).not.toBeInTheDocument();
    expect(reopened.getByText("30", { selector: "ins" }).parentElement).toHaveTextContent(
      "A regra antiga foi revisada e diz que são 30 dias para devolver o produto desta compra.",
    );
    await user.click(screen.getByRole("button", { name: "Cancelar" }));
    await user.click(await screen.findByRole("button", { name: "Prévia de publicação" }));
    const afterReset = await retrySecondCase(screen.getByRole("dialog"));
    expect(afterReset.getByRole("button", { name: "Desfazer" })).toBeEnabled();
    expect(afterReset.getByRole("button", { name: "Refazer" })).toBeDisabled();
    await user.click(afterReset.getByRole("button", { name: "Mostrar só diferenças" }));
    expect(afterReset.getByRole("checkbox", { name: "Mostrar contexto" })).not.toBeChecked();
    await user.click(afterReset.getByRole("checkbox", { name: "Mostrar contexto" }));
    const changedCount = afterReset.getByRole("combobox", selectName);
    expect(changedCount).toHaveValue("5");
    await user.selectOptions(changedCount, "3");

    changedCount.focus();
    await user.keyboard(undoKeys);
    expect(changedCount).toHaveValue("5");
    expect(changedCount).toHaveFocus();
    await user.keyboard(undoKeys);
    expect(afterReset.queryByRole("combobox", selectName)).not.toBeInTheDocument();
    expect(afterReset.getByRole("checkbox", { name: "Mostrar contexto" })).not.toBeChecked();
    expect(screen.getByRole("dialog")).toHaveFocus();
    await user.keyboard(undoKeys);
    expect(afterReset.getByRole("button", { name: "Mostrar só diferenças" })).toBeVisible();
    expect(afterReset.getByRole("button", { name: "Desfazer" })).toBeEnabled();

    const redoEdit = afterReset.getByRole("button", { name: "Refazer" });
    await user.click(redoEdit);
    expect(afterReset.getByRole("checkbox", { name: "Mostrar contexto" })).not.toBeChecked();
    await user.keyboard(redoKeys);
    expect(afterReset.getByRole("combobox", selectName)).toHaveValue("5");
    await user.keyboard(redoKeys);
    expect(afterReset.getByRole("combobox", selectName)).toHaveValue("3");
    expect(redoEdit).toBeDisabled();

    await user.keyboard(undoKeys);
    expect(redoEdit).toBeEnabled();
    await user.selectOptions(afterReset.getByRole("combobox", selectName), "3");
    expect(redoEdit).toBeDisabled();

    const resetAgain = afterReset.getByRole("button", { name: "Restaurar preferências padrão" });
    await user.click(resetAgain);
    await user.click(resetAgain);
    const undo = afterReset.getByRole("button", { name: "Desfazer" });
    expect(undo).toHaveAttribute("aria-keyshortcuts", modifier + "+Z");
    expect(within(undo).getByText(shortcutLabel + "+Z")).toBeVisible();
    await user.click(
      within(screen.getByRole("dialog")).getByRole("button", { name: "Comparar versões" }),
    );
    const message = screen.getByRole("textbox", { name: /mensagem/i });
    await user.click(message);
    await user.keyboard(undoKeys);
    expect(undo).toBeVisible();
    expect(message).toHaveFocus();

    const close = screen.getByRole("button", { name: "Cancelar" });
    close.focus();
    await user.keyboard("{" + otherModifier + ">}z{/" + otherModifier + "}");
    expect(undo).toBeVisible();
    await user.keyboard(redoKeys);
    expect(undo).toBeVisible();
    await user.keyboard(undoKeys);
    expect(close).toHaveFocus();
    expect(afterReset.getByText("Preferências anteriores recuperadas.")).toBeVisible();
    expect(afterReset.getByRole("checkbox", { name: "Mostrar contexto" })).toBeChecked();
    expect(afterReset.getByRole("combobox", selectName)).toHaveValue("3");
    expect(afterReset.getByRole("button", { name: "Desfazer" })).toBeEnabled();

    const redo = afterReset.getByRole("button", { name: "Refazer" });
    expect(redo).toHaveAttribute(
      "aria-keyshortcuts",
      modifier + "+Shift+Z" + (isWindows ? " Control+Y" : ""),
    );
    const redoLabel = shortcutLabel + "+Shift+Z" + (isWindows ? " / Ctrl+Y" : "");
    expect(within(redo).getByText(redoLabel)).toBeVisible();
    if (isWindows) {
      await user.click(message);
      await user.keyboard("{Control>}y{/Control}");
      expect(redo).toBeVisible();
      close.focus();
    } else {
      await user.keyboard("{" + modifier + ">}y{/" + modifier + "}");
      expect(redo).toBeVisible();
    }
    await user.keyboard(redoKeys);
    expect(close).toHaveFocus();
    expect(afterReset.getByText("Preferências padrão restauradas.")).toBeVisible();
    expect(afterReset.getByRole("button", { name: "Mostrar só diferenças" })).toBeVisible();
    expect(
      afterReset.queryByRole("checkbox", { name: "Mostrar contexto" }),
    ).not.toBeInTheDocument();
    expect(afterReset.getByRole("button", { name: "Refazer" })).toBeDisabled();
    if (isWindows) {
      await user.keyboard(undoKeys);
      await user.keyboard("{Control>}{Shift>}Y{/Shift}{/Control}");
      expect(afterReset.getByRole("button", { name: "Refazer" })).toBeVisible();
      await user.keyboard("{Control>}y{/Control}");
      expect(afterReset.getByText("Preferências padrão restauradas.")).toBeVisible();
      expect(afterReset.getByRole("button", { name: "Desfazer" })).toBeVisible();
    }

    await user.click(afterReset.getByRole("button", { name: "Desfazer" }));
    expect(afterReset.getByRole("checkbox", { name: "Mostrar contexto" })).toBeChecked();
    expect(afterReset.getByRole("combobox", selectName)).toHaveValue("3");

    await user.click(screen.getByRole("button", { name: "Cancelar" }));
    await user.click(await screen.findByRole("button", { name: "Prévia de publicação" }));
    const restored = await retrySecondCase(screen.getByRole("dialog"));
    expect(restored.getByRole("button", { name: "Mostrar texto completo" })).toBeVisible();
    expect(restored.getByRole("checkbox", { name: "Mostrar contexto" })).toBeChecked();
    expect(restored.getByRole("combobox", selectName)).toHaveValue("3");
    expect(restored.getByRole("button", { name: "Desfazer" })).toBeEnabled();
    const restoredRedo = restored.getByRole("button", { name: "Refazer" });
    expect(restoredRedo).toBeEnabled();
    expect(restored.queryByText("Preferências anteriores recuperadas.")).not.toBeInTheDocument();
    await user.click(restoredRedo);
    expect(restored.getByRole("button", { name: "Mostrar só diferenças" })).toBeVisible();
    expect(restored.getByText("Preferências padrão restauradas.")).toBeVisible();

    await user.click(restored.getByRole("button", { name: "Desfazer" }));
    expect(restoredRedo).toBeEnabled();
    const clearHistory = restored.getByRole("button", { name: "Limpar histórico" });
    await user.click(clearHistory);
    const confirmationName = { name: "Limpar o histórico de desfazer e refazer?" };
    const confirmationGroup = restored.getByRole("group", confirmationName);
    expect(confirmationGroup).toHaveAccessibleDescription(
      /^Alterne o foco com Tab, Shift\+Tab ou as setas ← →\..*Clique fora desta confirmação para cancelar a limpeza e manter a prévia aberta\.$/,
    );
    const confirmation = within(confirmationGroup);
    const scrollHint = confirmation.getByText("Rolar ·").closest("p")!;
    const jumpHint = confirmation.getByText("Início e fim ·").closest("p")!;
    expect(scrollHint.nextElementSibling).toBe(jumpHint);
    expect(within(scrollHint).getByText("Page Up")).toBeVisible();
    expect(within(scrollHint).getByText("Page Down")).toBeVisible();
    expect(within(jumpHint).getByText("Home")).toBeVisible();
    expect(within(jumpHint).getByText("End")).toBeVisible();
    if (platform === "MacIntel") {
      expect(scrollHint).toHaveTextContent("Page Up (Fn+↑) ou Page Down (Fn+↓)");
      const pageDownAlternative = within(scrollHint).getByText("ou", { exact: true });
      expect(pageDownAlternative).toHaveClass("whitespace-nowrap");
      expect(pageDownAlternative).toHaveTextContent("ou Page Down (Fn+↓)");
      expect(jumpHint).toHaveTextContent("Home (Fn+←)");
      expect(jumpHint).toHaveTextContent("End (Fn+→)");
    }
    expect(jumpHint).toBeVisible();
    expect(
      confirmation.getByText(
        "Clique fora desta confirmação para cancelar a limpeza e manter a prévia aberta.",
      ),
    ).toBeVisible();
    const cancelClear = confirmation.getByRole("button", { name: "Cancelar limpeza" });
    expect(cancelClear).toHaveFocus();
    expect(cancelClear).toHaveAttribute("aria-keyshortcuts", "Escape");
    const escapeHint = within(cancelClear).getByText("Esc");
    const confirmClear = confirmation.getByRole("button", { name: "Confirmar limpeza" });
    expect(confirmClear).toHaveAttribute("aria-keyshortcuts", "Enter");
    const enterHint = within(confirmClear).getByText("Enter");
    expect(escapeHint).toBeVisible();
    expect(enterHint).toBeVisible();
    await user.keyboard("{ArrowDown}");
    expect(cancelClear).toHaveFocus();
    expect(restoredRedo).toBeEnabled();
    await user.keyboard("{Enter}");
    expect(clearHistory).toHaveFocus();
    expect(restored.queryByRole("group", confirmationName)).not.toBeInTheDocument();
    expect(restored.getByRole("button", { name: "Desfazer" })).toBeEnabled();
    expect(restoredRedo).toBeEnabled();

    await user.click(clearHistory);
    await user.keyboard("{Escape}");
    expect(screen.getByRole("dialog")).toBeVisible();
    expect(restored.queryByRole("group", confirmationName)).not.toBeInTheDocument();
    expect(clearHistory).toHaveFocus();
    expect(restored.getByRole("button", { name: "Desfazer" })).toBeEnabled();
    expect(restoredRedo).toBeEnabled();

    await user.click(clearHistory);
    fireEvent.wheel(clearHistory, { deltaY: 3, deltaMode: WheelEvent.DOM_DELTA_LINE });
    expect(confirmationGroup).toBeVisible();
    fireEvent.wheel(clearHistory, { deltaY: 2, deltaMode: WheelEvent.DOM_DELTA_PIXEL });
    expect(confirmationGroup).toBeVisible();
    expect(cancelClear).toHaveFocus();
    const scrollArea = confirmationGroup.closest<HTMLElement>(".overscroll-contain")!;
    Object.defineProperty(scrollArea, "clientHeight", { configurable: true, value: 400 });
    Object.defineProperty(scrollArea, "scrollHeight", { configurable: true, value: 1600 });
    await user.keyboard("{PageDown}");
    expect(scrollArea.scrollTop).toBe(400);
    expect(confirmationGroup).toBeVisible();
    expect(cancelClear).toHaveFocus();
    await user.keyboard("{PageUp}");
    expect(scrollArea.scrollTop).toBe(0);
    expect(confirmationGroup).toBeVisible();
    expect(cancelClear).toHaveFocus();
    await user.keyboard("{End}");
    expect(scrollArea.scrollTop).toBe(1200);
    expect(confirmationGroup).toBeVisible();
    expect(cancelClear).toHaveFocus();
    await user.keyboard("{Home}");
    expect(scrollArea.scrollTop).toBe(0);
    expect(confirmationGroup).toBeVisible();
    expect(cancelClear).toHaveFocus();
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cancelar" }));
    expect(screen.getByRole("dialog")).toBeVisible();
    expect(restored.queryByRole("group", confirmationName)).not.toBeInTheDocument();
    expect(clearHistory).toHaveFocus();
    expect(restored.getByRole("button", { name: "Desfazer" })).toBeEnabled();
    expect(restoredRedo).toBeEnabled();

    act(() => {
      pointer.matches = true;
      pointer.dispatchEvent(new Event("change"));
    });
    const restoredUndo = restored.getByRole("button", { name: "Desfazer" });
    const undoHint = within(restoredUndo).getByText(shortcutLabel + "+Z");
    const redoHint = within(restoredRedo).getByText(redoLabel);
    const previewTitle = screen.getByRole("heading", { name: "Prévia de publicação" });
    await user.pointer({ keys: "[TouchA]", target: previewTitle });
    expect(restoredUndo).toBeEnabled();
    expect(restoredRedo).toBeEnabled();
    expect(undoHint).not.toBeVisible();
    expect(redoHint).not.toBeVisible();
    await user.pointer({ keys: "[MouseLeft]", target: previewTitle });
    expect(undoHint).toBeVisible();
    expect(redoHint).toBeVisible();
    await user.pointer({ keys: "[TouchA]", target: previewTitle });
    expect(undoHint).not.toBeVisible();
    expect(redoHint).not.toBeVisible();
    previewTitle.focus();
    previewTitle.blur();
    expect(document.body).toHaveFocus();
    await user.tab();
    expect(undoHint).toBeVisible();
    expect(redoHint).toBeVisible();

    vi.spyOn(HTMLElement.prototype, "offsetTop", "get").mockImplementation(function (
      this: HTMLElement,
    ) {
      return this.tagName === "BUTTON" && this.textContent?.includes("Confirmar limpeza") ? 32 : 0;
    });
    await user.pointer({ keys: "[TouchA]", target: clearHistory });
    expect(undoHint).not.toBeVisible();
    expect(redoHint).not.toBeVisible();
    expect(confirmationGroup).toHaveAccessibleDescription(
      "Toque fora desta confirmação para cancelar a limpeza e manter a prévia aberta.",
    );
    const pointerHint = within(confirmationGroup).getByText(
      "Toque fora desta confirmação para cancelar a limpeza e manter a prévia aberta.",
    );
    const keyboardHint = within(confirmationGroup).getByText(/Alterne o foco/);
    expect(pointerHint).toBeVisible();
    expect(keyboardHint).not.toBeVisible();
    expect(scrollHint).not.toBeVisible();
    expect(jumpHint).not.toBeVisible();
    expect(escapeHint).not.toBeVisible();
    expect(enterHint).not.toBeVisible();
    expect(cancelClear).toHaveFocus();
    await user.keyboard("{ArrowDown}");
    expect(confirmClear).toHaveFocus();
    expect(keyboardHint).toBeVisible();
    expect(scrollHint).toBeVisible();
    expect(jumpHint).toBeVisible();
    expect(escapeHint).toBeVisible();
    expect(enterHint).toBeVisible();
    expect(confirmationGroup).toHaveAccessibleDescription(
      /^Alterne o foco com Tab, Shift\+Tab ou as setas ← → ↑ ↓\..*Toque fora desta confirmação para cancelar a limpeza e manter a prévia aberta\.$/,
    );
    await user.keyboard("{ArrowUp}");
    expect(cancelClear).toHaveFocus();
    await user.hover(pointerHint);
    const clickHint =
      "Clique fora desta confirmação para cancelar a limpeza e manter a prévia aberta.";
    expect(pointerHint).toHaveTextContent(clickHint);
    await user.keyboard("{ArrowRight}");
    expect(confirmClear).toHaveFocus();
    expect(confirmationGroup).toHaveAccessibleDescription(
      /^Alterne o foco com Tab, Shift\+Tab ou as setas ← → ↑ ↓\..*Clique fora desta confirmação para cancelar a limpeza e manter a prévia aberta\.$/,
    );
    await user.keyboard("{ArrowLeft}");
    expect(cancelClear).toHaveFocus();
    await user.pointer({ keys: "[TouchA]", target: pointerHint });
    expect(confirmationGroup).toBeVisible();
    expect(confirmationGroup).toHaveAccessibleDescription(
      "Toque fora desta confirmação para cancelar a limpeza e manter a prévia aberta.",
    );
    expect(keyboardHint).not.toBeVisible();
    expect(scrollHint).not.toBeVisible();
    expect(jumpHint).not.toBeVisible();
    expect(escapeHint).not.toBeVisible();
    expect(enterHint).not.toBeVisible();
    fireEvent.pointerMove(pointerHint, { pointerType: "mouse" });
    expect(pointerHint).toHaveTextContent(clickHint);
    act(() => {
      pointer.matches = false;
      pointer.dispatchEvent(new Event("change"));
    });
    fireEvent.pointerDown(pointerHint, { pointerType: "pen" });
    fireEvent.click(pointerHint, { detail: 1 });
    expect(confirmationGroup).toBeVisible();
    await waitFor(() =>
      expect(confirmationGroup).toHaveAccessibleDescription(
        "Toque fora desta confirmação para cancelar a limpeza e manter a prévia aberta.",
      ),
    );
    expect(keyboardHint).not.toBeVisible();
    expect(escapeHint).not.toBeVisible();
    expect(enterHint).not.toBeVisible();
    expect(undoHint).not.toBeVisible();
    expect(redoHint).not.toBeVisible();
    for (const pointerType of ["mouse", "pen", "touch"]) {
      const contact = { pointerType, pointerId: 42, clientX: 20, clientY: 20 };
      const click = () =>
        fireEvent(
          previewTitle,
          new PointerEvent("click", {
            ...contact,
            detail: pointerType === "mouse" ? 1 : 0,
            bubbles: true,
            cancelable: true,
          }),
        );
      fireEvent.pointerDown(previewTitle, contact);
      fireEvent.pointerMove(previewTitle, { ...contact, clientY: 70 });
      fireEvent.pointerUp(previewTitle, contact);
      click();
      expect(confirmationGroup).toBeVisible();

      fireEvent.pointerDown(previewTitle, contact);
      fireEvent.pointerCancel(previewTitle, contact);
      click();
      expect(confirmationGroup).toBeVisible();

      fireEvent.pointerDown(previewTitle, contact);
      fireEvent.pointerUp(previewTitle, { ...contact, clientY: 22 });
      click();
      expect(screen.getByRole("dialog")).toBeVisible();
      expect(restored.queryByRole("group", confirmationName)).not.toBeInTheDocument();
      expect(clearHistory).toHaveFocus();
      expect(restoredUndo).toBeEnabled();
      expect(restoredRedo).toBeEnabled();
      await user.keyboard("{Enter}");
      expect(confirmationGroup).toBeVisible();
    }
    cancelClear.focus();
    await user.keyboard("{ArrowRight}");
    expect(confirmClear).toHaveFocus();
    await user.keyboard("{ArrowLeft}");
    expect(cancelClear).toHaveFocus();
    await user.keyboard("{ArrowLeft}");
    expect(confirmClear).toHaveFocus();
    await user.keyboard("{ArrowRight}");
    expect(cancelClear).toHaveFocus();
    await user.tab({ shift: true });
    expect(confirmClear).toHaveFocus();
    await user.tab({ shift: true });
    expect(cancelClear).toHaveFocus();
    await user.tab();
    expect(confirmClear).toHaveFocus();
    await user.tab();
    expect(cancelClear).toHaveFocus();
    screen.getByRole("button", { name: "Cancelar" }).focus();
    await user.tab();
    expect(cancelClear).toHaveFocus();
    await user.tab();
    expect(confirmClear).toHaveFocus();
    await user.keyboard("{Enter}");
    expect(restored.getByText("Histórico limpo.")).toHaveAttribute("role", "status");
    expect(restored.getByRole("button", { name: "Restaurar preferências padrão" })).toHaveFocus();
    expect(restored.queryByRole("button", { name: "Desfazer" })).not.toBeInTheDocument();
    expect(restored.queryByRole("button", { name: "Refazer" })).not.toBeInTheDocument();
    await user.keyboard(undoKeys);
    await user.keyboard(redoKeys);
    expect(restored.getByRole("checkbox", { name: "Mostrar contexto" })).toBeChecked();
    expect(restored.getByRole("combobox", selectName)).toHaveValue("3");

    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    await user.click(await screen.findByRole("button", { name: "Prévia de publicação" }));
    const cleared = await retrySecondCase(screen.getByRole("dialog"));
    expect(cleared.getByRole("button", { name: "Mostrar texto completo" })).toBeVisible();
    expect(cleared.getByRole("checkbox", { name: "Mostrar contexto" })).toBeChecked();
    const clearedCount = cleared.getByRole("combobox", selectName);
    expect(clearedCount).toHaveValue("3");
    expect(cleared.queryByRole("button", { name: "Limpar histórico" })).not.toBeInTheDocument();
    await user.selectOptions(clearedCount, "5");
    await user.click(cleared.getByRole("button", { name: "Desfazer" }));
    expect(clearedCount).toHaveValue("3");
    expect(cleared.getByRole("button", { name: "Desfazer" })).toBeDisabled();
    localStorage.clear();
  }

  it.each([
    { platform: "Win32", modifier: "Control", shortcutLabel: "Ctrl" },
    { platform: "MacIntel", modifier: "Meta", shortcutLabel: "Cmd" },
    { platform: "Linux x86_64", modifier: "Control", shortcutLabel: "Ctrl" },
  ])("aplica atalhos do reteste no $platform", checkRetryShortcuts, 15_000);

  it("suíte verde libera e mostra o resultado", async () => {
    mockGet(
      settings({
        can_publish: true,
        reason: null,
        draft_run: { status: "completed", passed: 3, total: 3 },
      }),
    );
    render(<VersionsPanel agentId={AGENT_ID} currentVersionId="v2" suite />, { wrapper });
    await userEvent.click(await screen.findByRole("button", { name: "Prévia de publicação" }));
    const preview = await screen.findByRole("dialog", { name: "Prévia de publicação" });
    expect(await within(preview).findByText("3 de 3 passaram")).toBeInTheDocument();
    expect(within(preview).getByRole("status")).not.toHaveTextContent("bloqueada");
    expect(within(preview).getByRole("button", { name: "Confirmar publicação" })).toBeEnabled();
    expect(within(preview).getByText("claude-sonnet-4-6 → claude-opus-4-7")).toBeInTheDocument();
    expect(await within(preview).findByText(/37,50/)).toBeInTheDocument();
    expect(within(preview).getByText(/1.000 tokens de entrada e 300 de saída/)).toBeInTheDocument();
  });

  it("sem a prop suite (workflow) não consulta a suíte", async () => {
    mockGet(settings({}));
    render(<VersionsPanel agentId={AGENT_ID} currentVersionId="v2" />, { wrapper });
    await screen.findByRole("button", { name: "Prévia de publicação" });
    const paths = vi.mocked(client.GET).mock.calls.map((c) => c[0]);
    expect(paths).toEqual(["/api/v1/configs/{config_id}/versions"]);
    expect(screen.queryByRole("status", { name: "Suíte do rascunho" })).toBeNull();
  });
});
