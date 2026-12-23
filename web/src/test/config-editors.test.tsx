import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import AgentEditPage from "@/app/agents/[id]/page";
import TeamEditPage from "@/app/times/[id]/page";
import WorkflowEditPage from "@/app/workflows/[id]/page";

const CONFIG_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa";

vi.mock("next/navigation", () => ({
  useParams: () => ({ id: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa" }),
  useRouter: () => ({ push: vi.fn() }),
}));
vi.mock("@/lib/api/client", () => ({
  default: { GET: vi.fn(), PUT: vi.fn(), POST: vi.fn() },
}));

import client from "@/lib/api/client";

const version = (id: string, number: number, status: string) => ({
  id,
  version_number: number,
  label: null,
  status,
  author: "ana@exemplo.com",
  created_at: "2026-01-01T00:00:00Z",
});

const base = {
  id: CONFIG_ID,
  name: "Atendimento",
  description: "Responde clientes",
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
  current_version: null,
  draft_version: version("v1", 1, "draft"),
};
const instructions = { persona: "", situation: "", tone: "", objective: "", guardrails: "" };
const leader = {
  schema_version: 2,
  model_id: "claude-sonnet-4-6",
  instructions,
  mcp_servers: [],
  capabilities: { extended_thinking: false, structured_output: false, vision: false },
  metadata: {},
};
const step = {
  type: "step",
  name: "triagem",
  agent_id: "a1",
  on_error: "stop",
  max_retries: 0,
  input: "previous",
};

const EDITORS = [
  { kind: "agente", Page: AgentEditPage, list: "/", payload: leader },
  {
    kind: "time",
    Page: TeamEditPage,
    list: "/times",
    payload: { ...leader, team: { mode: "coordinate", members: [{ agent_id: "a1" }] } },
  },
  {
    kind: "workflow",
    Page: WorkflowEditPage,
    list: "/workflows",
    payload: { schema_version: 2, metadata: {}, workflow: { steps: [step], history_runs: 0 } },
  },
];

describe.each(EDITORS)("editor de $kind", ({ Page, payload, list }) => {
  // resposta do GET do config; cada teste troca para simular publicação, reversão ou falha
  let loadConfig: () => unknown;
  let queryClient: QueryClient;

  beforeEach(() => {
    window.history.replaceState({}, "", `${list === "/" ? "/agents" : list}/${CONFIG_ID}`);
    loadConfig = () => ({ data: { ...base, payload } });
    vi.mocked(client.GET).mockImplementation((async (path: string) => {
      if (path === "/api/v1/configs/{config_id}") return loadConfig();
      if (path === "/api/v1/models/capabilities")
        return {
          data: {
            "claude-sonnet-4-6": {
              extended_thinking: false,
              structured_output: true,
              vision: true,
            },
          },
        };
      if (path === "/api/v1/configs")
        return { data: { items: [{ id: "a1", name: "Triagem", description: "" }], total: 1 } };
      if (path === "/api/v1/me") return { data: { role: "owner", scopes: [] } };
      return { data: [] };
    }) as never);
    vi.mocked(client.PUT).mockReset();
    vi.mocked(client.PUT).mockResolvedValue({ data: version("v2", 2, "draft") } as never);
    queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={queryClient}>
        <Page />
      </QueryClientProvider>,
    );
  });

  // o mesmo que publicar, reverter e mexer no canário fazem ao terminar
  const reload = () =>
    act(async () => {
      await queryClient.invalidateQueries({ queryKey: ["config", CONFIG_ID] });
      // o TanStack avisa a tela num setTimeout: sem esperar, a conferência passaria cedo demais
      await new Promise((resolve) => setTimeout(resolve, 20));
    });
  // o editor de workflow tem outros campos "Nome", um por etapa; o do config vem primeiro
  const nameField = () => screen.getAllByLabelText(/^Nome/)[0];
  const typeName = async (suffix: string) =>
    userEvent.type(await screen.findByDisplayValue("Atendimento"), suffix);

  it("recarga depois de publicar não apaga o que não foi salvo", async () => {
    await typeName(" 24 horas");
    loadConfig = () => ({
      data: {
        ...base,
        current_version: version("v1", 1, "published"),
        draft_version: null,
        payload,
      },
    });
    await reload();
    expect(nameField()).toHaveValue("Atendimento 24 horas");
  });

  it("sem alteração pendente a recarga atualiza o formulário", async () => {
    await screen.findByDisplayValue("Atendimento");
    loadConfig = () => ({ data: { ...base, name: "Atendimento revertido", payload } });
    await reload();
    expect(await screen.findByDisplayValue("Atendimento revertido")).toBeInTheDocument();
  });

  it("desfazer a edição mostra o que foi recarregado no meio dela", async () => {
    await typeName("x");
    loadConfig = () => ({ data: { ...base, name: "Atendimento revertido", payload } });
    await reload();
    expect(nameField()).toHaveValue("Atendimentox");
    await userEvent.type(nameField(), "{Backspace}");
    expect(nameField()).toHaveValue("Atendimento revertido");
  });

  it("salvar volta a acompanhar o servidor", async () => {
    await typeName(" 2");
    loadConfig = () => ({ data: { ...base, name: "Atendimento 2 (servidor)", payload } });
    await userEvent.click(screen.getByRole("button", { name: /salvar rascunho/i }));
    expect(await screen.findByDisplayValue("Atendimento 2 (servidor)")).toBeInTheDocument();
    expect(screen.queryByText(/alterações não salvas/i)).not.toBeInTheDocument();
  });

  it("o que foi digitado durante o salvamento continua pendente", async () => {
    let finishSave: (value: unknown) => void = () => {};
    vi.mocked(client.PUT).mockReturnValue(
      new Promise((resolve) => {
        finishSave = resolve;
      }) as never,
    );
    await typeName(" 2");
    await userEvent.click(screen.getByRole("button", { name: /salvar rascunho/i }));
    await waitFor(() => expect(client.PUT).toHaveBeenCalled());
    await userEvent.type(nameField(), "3");
    loadConfig = () => ({ data: { ...base, name: "Atendimento 2", payload } });
    await act(async () => finishSave({ data: version("v2", 2, "draft") }));
    expect(nameField()).toHaveValue("Atendimento 23");
    expect(await screen.findByText(/alterações não salvas/i)).toBeInTheDocument();
  });

  it("avisa ao sair com alteração não salva", async () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    await typeName(" 2");
    const back = screen
      .getAllByRole("link")
      .find((link) => link.getAttribute("href") === list) as HTMLElement;
    await userEvent.click(back);
    expect(confirm).toHaveBeenCalledOnce();
    confirm.mockRestore();
  });

  it("falha na recarga não troca o formulário por erro", async () => {
    await typeName(" 2");
    loadConfig = () => ({ error: { detail: "x" } });
    await reload();
    expect(nameField()).toHaveValue("Atendimento 2");
  });
});

describe.each(EDITORS)("editor de $kind que não carrega", ({ Page, payload }) => {
  it("mostra o erro sem formulário nem salvar, e tenta de novo", async () => {
    let failing = true;
    vi.mocked(client.GET).mockImplementation((async (path: string) => {
      if (path !== "/api/v1/configs/{config_id}") return { data: [] };
      return failing ? { error: { detail: "x" } } : { data: { ...base, payload } };
    }) as never);
    render(
      <QueryClientProvider
        client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
      >
        <Page />
      </QueryClientProvider>,
    );
    const retry = await screen.findByRole("button", { name: "Tentar de novo" });
    expect(screen.getByRole("alert")).toHaveTextContent(/erro ao carregar/i);
    expect(screen.queryByRole("button", { name: /salvar rascunho/i })).not.toBeInTheDocument();
    failing = false;
    await userEvent.click(retry);
    expect(await screen.findByDisplayValue("Atendimento")).toBeInTheDocument();
  });
});
