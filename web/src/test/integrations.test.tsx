import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import IntegrationsPage from "@/app/integracoes/page";
import { auditLabel } from "@/lib/audit-labels";
import { integrationExample } from "@/lib/integration-examples";
import { mcpSnippet } from "@/lib/mcp-snippet";

vi.mock("@/lib/api/client", () => ({
  default: { GET: vi.fn(), POST: vi.fn(), PUT: vi.fn(), DELETE: vi.fn() },
}));

import client from "@/lib/api/client";

function wrapper({ children }: { children: React.ReactNode }) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={qc}>{children}</QueryClientProvider>;
}

describe("integrações", () => {
  beforeEach(() => {
    vi.mocked(client.GET).mockImplementation(async (path: string, opts?: unknown) => {
      if (path === "/api/v1/integrations") return { data: [], error: undefined } as never;
      const kind = (opts as { params: { query: { kind: string } } }).params.query.kind;
      const items = kind === "agent" ? [{ id: "a1", name: "Cobrança", description: "x" }] : [];
      return { data: { items, total: items.length }, error: undefined } as never;
    });
  });

  it("monta configuração MCP com url e token", () => {
    const parsed = JSON.parse(mcpSnippet("https://api.x/mcp", "tok"));
    expect(parsed.mcpServers.automata).toEqual({
      url: "https://api.x/mcp",
      headers: { Authorization: "Bearer tok" },
    });
  });

  it("quem não é owner vê por que não pode emitir, sem formulário nem erro", async () => {
    vi.mocked(client.GET).mockImplementation((async (path: string) =>
      path === "/api/v1/me"
        ? {
            data: { id: "u2", email: "ana@exemplo.com", role: "editor", scopes: ["configs:write"] },
          }
        : { error: { detail: "x" } }) as never);
    render(<IntegrationsPage />, { wrapper });
    expect(await screen.findByText(/peça a um owner/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Emitir token" })).not.toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("emite token para os agentes marcados e mostra uma vez", async () => {
    vi.mocked(client.POST).mockResolvedValue({
      data: {
        id: "i1",
        name: "zendesk",
        agent_ids: ["a1"],
        team_ids: [],
        workflow_ids: [],
        eval_ids: [],
        created_by: "owner",
        created_at: "2026-10-15T00:00:00Z",
        expires_at: "2026-11-14T00:00:00Z",
        revoked_at: null,
        token: "jwt-secreto",
        mcp_url: "https://api.x/mcp",
      },
      error: undefined,
    } as never);
    const user = userEvent.setup();
    render(<IntegrationsPage />, { wrapper });

    const emitir = screen.getByRole("button", { name: "Emitir token" });
    expect(emitir).toBeDisabled();
    await user.type(screen.getByLabelText("Sistema consumidor"), "zendesk");
    const agentes = await screen.findByRole("group", { name: "Agentes" });
    await user.click(await within(agentes).findByRole("checkbox", { name: "Cobrança" }));
    await user.click(emitir);

    await waitFor(() => expect(client.POST).toHaveBeenCalled());
    expect(vi.mocked(client.POST).mock.calls[0][1]).toEqual({
      body: {
        name: "zendesk",
        agent_ids: ["a1"],
        team_ids: [],
        workflow_ids: [],
        eval_ids: [],
        data_subjects: false,
        expires_in_days: 30,
        person_monthly_usd: null,
      },
    });
    const dialog = await screen.findByRole("alertdialog", { name: /token emitido/i });
    expect(dialog).toHaveTextContent("jwt-secreto");
    expect(dialog).toHaveTextContent("https://api.x/mcp");

    await user.click(screen.getByRole("button", { name: "Já copiei" }));
    expect(screen.queryByText("jwt-secreto")).not.toBeInTheDocument();
  });

  it("token só de suíte para o CI de quem consome o agente", async () => {
    vi.mocked(client.POST).mockResolvedValue({
      data: {
        id: "i2",
        name: "ci",
        agent_ids: [],
        team_ids: [],
        workflow_ids: [],
        eval_ids: ["a1"],
        created_by: "owner",
        created_at: "2026-10-21T00:00:00Z",
        expires_at: "2026-11-20T00:00:00Z",
        revoked_at: null,
        token: "jwt-ci",
        mcp_url: null,
      },
      error: undefined,
    } as never);
    const user = userEvent.setup();
    render(<IntegrationsPage />, { wrapper });

    await user.type(screen.getByLabelText("Sistema consumidor"), "ci");
    const suite = await screen.findByRole("group", { name: "Suíte de testes (CI)" });
    await user.click(await within(suite).findByRole("checkbox", { name: "Cobrança" }));
    await user.click(screen.getByRole("button", { name: "Emitir token" }));

    await waitFor(() => expect(client.POST).toHaveBeenCalled());
    expect(vi.mocked(client.POST).mock.calls.at(-1)![1]).toMatchObject({
      body: { agent_ids: [], team_ids: [], eval_ids: ["a1"] },
    });
    const dialog = await screen.findByRole("alertdialog", { name: /token emitido/i });
    expect(within(dialog).getByRole("button", { name: "Copiar token" })).toBeInTheDocument();
    expect(within(dialog).queryByRole("button", { name: "Copiar configuração" })).toBeNull();
  });
});

describe("credenciais da integração", () => {
  const day = 24 * 60 * 60 * 1000;
  const inDays = (days: number) => new Date(Date.now() + days * day).toISOString();

  function credential(id: string, status: string, validDays: number) {
    return {
      id,
      status,
      created_by: "owner",
      created_at: "2026-10-01T10:00:00Z",
      expires_at: inDays(validDays),
      revoked_at: null,
      on_current_key: true,
    };
  }

  function integration(credentials: ReturnType<typeof credential>[]) {
    return {
      id: "i1",
      name: "loja",
      agent_ids: ["a1", "removido"],
      team_ids: [],
      workflow_ids: [],
      eval_ids: [],
      data_subjects: false,
      created_by: "owner",
      created_at: "2026-10-01T10:00:00Z",
      expires_at: credentials[0].expires_at,
      revoked_at: null,
      on_current_key: true,
      credentials,
    };
  }

  function mockList(credentials: ReturnType<typeof credential>[]) {
    vi.mocked(client.GET).mockImplementation(async (path: string, opts?: unknown) => {
      if (path === "/api/v1/integrations")
        return { data: [integration(credentials)], error: undefined } as never;
      if (path === "/api/v1/caller-budgets") return { data: [], error: undefined } as never;
      const kind = (opts as { params: { query: { kind: string } } }).params.query.kind;
      const items =
        kind === "agent"
          ? [
              { id: "a1", name: "Cobrança", description: "x" },
              { id: "a2", name: "Vendas", description: "x" },
            ]
          : [];
      return { data: { items, total: items.length }, error: undefined } as never;
    });
  }

  beforeEach(() => vi.clearAllMocks());

  it("mostra a credencial em sobreposição e o vencimento da atual", async () => {
    mockList([credential("nova", "active", 10), credential("velha", "overlap", 3)]);
    render(<IntegrationsPage />, { wrapper });
    const list = await screen.findByRole("list", { name: "Credenciais de loja" });
    const [current, previous] = within(list).getAllByRole("listitem");
    expect(current).toHaveTextContent("ativa até");
    expect(current).toHaveTextContent("faltam 10 dias");
    expect(within(current).getByText(/faltam 10 dias/)).toHaveClass("text-amber-600");
    expect(previous).toHaveTextContent("substituída, ainda vale até");
    // a substituída vence de propósito: não chama atenção
    expect(within(previous).getByText(/faltam 3 dias/)).not.toHaveClass("text-amber-600");
  });

  it("renova com a sobreposição escolhida e mostra o token uma vez", async () => {
    mockList([credential("atual", "active", 10)]);
    vi.mocked(client.POST).mockResolvedValue({
      data: {
        ...integration([credential("nova", "active", 30)]),
        token: "jwt-renovado",
        mcp_url: null,
        resources: [],
      },
      error: undefined,
    } as never);
    const user = userEvent.setup();
    render(<IntegrationsPage />, { wrapper });
    await user.click(await screen.findByRole("button", { name: "Renovar loja" }));

    const overlap = screen.getByLabelText("A anterior ainda vale por (dias)");
    expect(overlap).toHaveValue(7);
    // vazio não pode virar zero, que derrubaria a anterior na hora
    await user.clear(overlap);
    expect(screen.getByRole("button", { name: "Emitir nova credencial" })).toBeDisabled();
    await user.type(overlap, "0");
    await user.click(screen.getByRole("button", { name: "Emitir nova credencial" }));

    await waitFor(() => expect(client.POST).toHaveBeenCalled());
    expect(vi.mocked(client.POST).mock.calls[0]).toEqual([
      "/api/v1/integrations/{integration_id}/credentials",
      {
        params: { path: { integration_id: "i1" } },
        body: { expires_in_days: 30, overlap_days: 0 },
      },
    ]);
    expect(await screen.findByRole("alertdialog", { name: /token emitido/i })).toHaveTextContent(
      "jwt-renovado",
    );
  });

  it("mostra por que a terceira credencial foi recusada", async () => {
    mockList([credential("nova", "active", 10), credential("velha", "overlap", 3)]);
    vi.mocked(client.POST).mockResolvedValue({
      data: undefined,
      error: { detail: "A integração já tem duas credenciais ativas" },
    } as never);
    const user = userEvent.setup();
    render(<IntegrationsPage />, { wrapper });
    await user.click(await screen.findByRole("button", { name: "Renovar loja" }));
    await user.click(screen.getByRole("button", { name: "Emitir nova credencial" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("duas credenciais ativas");
  });

  it("muda o acesso sem emitir token e mantém o liberado que saiu da lista", async () => {
    mockList([credential("atual", "active", 60)]);
    vi.mocked(client.PUT).mockResolvedValue({ data: {}, error: undefined } as never);
    const user = userEvent.setup();
    render(<IntegrationsPage />, { wrapper });
    await user.click(await screen.findByRole("button", { name: "Editar acesso de loja" }));
    const agents = await screen.findByRole("group", { name: "Agentes liberados" });
    expect(within(agents).getByRole("checkbox", { name: "removido" })).toBeChecked();
    await user.click(within(agents).getByRole("checkbox", { name: "Vendas" }));
    await user.click(screen.getByRole("button", { name: "Salvar acesso" }));

    await waitFor(() => expect(client.PUT).toHaveBeenCalled());
    expect(vi.mocked(client.PUT).mock.calls[0][1]).toMatchObject({
      params: { path: { integration_id: "i1" } },
      body: { name: "loja", agent_ids: ["a1", "removido", "a2"], data_subjects: false },
    });
    expect(client.POST).not.toHaveBeenCalled();
  });

  it("revoga uma credencial só, depois de confirmar", async () => {
    mockList([credential("nova", "active", 60), credential("velha", "overlap", 3)]);
    vi.mocked(client.DELETE).mockResolvedValue({ data: {}, error: undefined } as never);
    const user = userEvent.setup();
    render(<IntegrationsPage />, { wrapper });
    const list = await screen.findByRole("list", { name: "Credenciais de loja" });
    const previous = within(list).getAllByRole("listitem")[1];
    await user.click(within(previous).getByRole("button", { name: /revogar credencial/i }));
    expect(client.DELETE).not.toHaveBeenCalled();
    await user.click(
      within(previous).getByRole("button", { name: "Confirmar revogação da credencial" }),
    );
    await waitFor(() => expect(client.DELETE).toHaveBeenCalled());
    expect(vi.mocked(client.DELETE).mock.calls[0]).toEqual([
      "/api/v1/integrations/{integration_id}/credentials/{credential_id}",
      { params: { path: { integration_id: "i1", credential_id: "velha" } } },
    ]);
  });
});

describe("workflow, webhook e kit", () => {
  // valor inventado para o teste, sem formato de segredo de verdade
  const SHOWN_ONCE = "mostrado-uma-vez";
  const ADDRESS = "https://api.exemplo.com";

  function mockIntegration(changes: Record<string, unknown> = {}, address: unknown = null) {
    const item = {
      id: "i1",
      name: "loja",
      agent_ids: ["a1"],
      team_ids: [],
      workflow_ids: ["w1"],
      eval_ids: [],
      data_subjects: false,
      created_by: "owner",
      created_at: "2026-10-01T10:00:00Z",
      expires_at: "2027-10-01T10:00:00Z",
      revoked_at: null,
      on_current_key: true,
      credentials: [],
      webhook: null,
      ...changes,
    };
    vi.mocked(client.GET).mockImplementation(async (path: string, opts?: unknown) => {
      if (path === "/api/v1/integrations") return { data: [item] } as never;
      if (path === "/api/v1/caller-budgets") return { data: [] } as never;
      if (path === "/api/v1/integrations/kit/address")
        return { data: address ?? { base_url: ADDRESS, status: "ok" } } as never;
      const kind = (opts as { params: { query: { kind: string } } }).params.query.kind;
      const names: Record<string, { id: string; name: string }[]> = {
        agent: [{ id: "a1", name: "Cobrança" }],
        workflow: [{ id: "w1", name: "Triagem" }],
      };
      const items = names[kind] ?? [];
      return { data: { items, total: items.length } } as never;
    });
  }

  beforeEach(() => vi.clearAllMocks());

  it("libera workflow publicado no token", async () => {
    mockIntegration();
    vi.mocked(client.POST).mockResolvedValue({ error: { detail: "parou aqui" } } as never);
    const user = userEvent.setup();
    render(<IntegrationsPage />, { wrapper });
    await user.type(screen.getByLabelText("Sistema consumidor"), "erp");
    const workflows = await screen.findByRole("group", { name: "Workflows" });
    await user.click(await within(workflows).findByRole("checkbox", { name: "Triagem" }));
    await user.click(screen.getByRole("button", { name: "Emitir token" }));
    await waitFor(() => expect(client.POST).toHaveBeenCalled());
    expect(vi.mocked(client.POST).mock.calls[0][1]).toMatchObject({
      body: { agent_ids: [], workflow_ids: ["w1"] },
    });
  });

  it("grava o webhook e mostra o segredo uma vez", async () => {
    mockIntegration();
    vi.mocked(client.PUT).mockResolvedValue({
      data: { host: "erp.exemplo.com", events: [], secret: SHOWN_ONCE },
    } as never);
    const user = userEvent.setup();
    render(<IntegrationsPage />, { wrapper });
    await user.click(await screen.findByRole("button", { name: "Webhook de loja" }));
    const save = screen.getByRole("button", { name: "Salvar webhook" });
    expect(save).toBeDisabled();
    await user.type(screen.getByLabelText("URL do webhook"), "https://erp.exemplo.com/avisos");
    await user.click(screen.getByRole("checkbox", { name: /passou para um atendente/ }));
    await user.click(save);
    await waitFor(() => expect(client.PUT).toHaveBeenCalled());
    expect(vi.mocked(client.PUT).mock.calls[0]).toEqual([
      "/api/v1/integrations/{integration_id}/webhook",
      {
        params: { path: { integration_id: "i1" } },
        body: { url: "https://erp.exemplo.com/avisos", events: ["run.finished", "run.paused"] },
      },
    ]);
    const dialog = await screen.findByRole("alertdialog", { name: "Segredo do webhook" });
    expect(dialog).toHaveTextContent(SHOWN_ONCE);
    await user.click(within(dialog).getByRole("button", { name: "Já guardei" }));
    expect(screen.queryByText(SHOWN_ONCE)).not.toBeInTheDocument();
  });

  it("muda só os eventos sem trocar o segredo e mostra o último envio", async () => {
    mockIntegration({
      webhook: {
        host: "erp.exemplo.com",
        events: ["run.finished"],
        last_status: "HTTP 503",
        last_at: "2026-12-20T10:00:00Z",
      },
    });
    vi.mocked(client.PUT).mockResolvedValue({ data: { secret: null } } as never);
    const user = userEvent.setup();
    render(<IntegrationsPage />, { wrapper });
    await user.click(await screen.findByRole("button", { name: "Webhook de loja" }));
    expect(screen.getByText(/Último envio: HTTP 503/)).toHaveClass("text-destructive");
    await user.click(screen.getByRole("checkbox", { name: /à espera de aprovação/ }));
    await user.click(screen.getByRole("button", { name: "Salvar webhook" }));
    await waitFor(() => expect(client.PUT).toHaveBeenCalled());
    expect(vi.mocked(client.PUT).mock.calls[0][1]).toMatchObject({
      body: { url: null, events: ["run.finished", "run.paused"] },
    });
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
  });

  it("monta o exemplo do recurso escolhido e testa sem receber token", async () => {
    mockIntegration();
    vi.mocked(client.POST).mockResolvedValue({
      data: {
        status: "success",
        http_status: 200,
        content: "Tudo certo.",
        run_id: "r1",
        session_id: "s1",
      },
    } as never);
    const user = userEvent.setup();
    render(<IntegrationsPage />, { wrapper });
    await user.click(await screen.findByRole("button", { name: "Como chamar loja" }));
    const kit = screen.getByRole("region", { name: "Como chamar loja" });
    const example = within(kit).getByLabelText("Exemplo de chamada");
    await waitFor(() => expect(example).toHaveTextContent(`${ADDRESS}/agents/a1/runs`));
    await user.selectOptions(within(kit).getByLabelText("Recurso"), "w1");
    await user.click(within(kit).getByRole("button", { name: "Python" }));
    expect(example).toHaveTextContent(`${ADDRESS}/workflows/w1/runs`);
    expect(example).toHaveTextContent("AUTOMATA_TOKEN");

    await user.click(within(kit).getByRole("button", { name: "Testar agora" }));
    expect(await within(kit).findByText("Tudo certo.")).toBeInTheDocument();
    expect(vi.mocked(client.POST).mock.calls[0]).toEqual([
      "/api/v1/integrations/{integration_id}/test",
      {
        params: { path: { integration_id: "i1" } },
        body: { config_id: "w1", message: "Olá" },
      },
    ]);
  });

  it.each([
    [{ base_url: null, status: "not_configured" }, /não tem endereço público/],
    [{ base_url: ADDRESS, status: "unreachable" }, /não respondeu em/],
  ])("avisa quando a API não é alcançável", async (address, notice) => {
    mockIntegration({}, address);
    const user = userEvent.setup();
    render(<IntegrationsPage />, { wrapper });
    await user.click(await screen.findByRole("button", { name: "Como chamar loja" }));
    expect(await screen.findByText(notice)).toBeInTheDocument();
  });

  it("todo exemplo lê o token do ambiente e traz o usuário final", () => {
    for (const language of ["curl", "python", "javascript"] as const) {
      const example = integrationExample(language, null, "team", "t1");
      expect(example).toContain("https://SUA-API/teams/t1/runs");
      expect(example).toContain("AUTOMATA_TOKEN");
      expect(example).toContain("cliente-42");
    }
  });

  it("nomeia as ações novas na trilha", () => {
    const base = "/api/v1/integrations/{integration_id}";
    expect(auditLabel(`PUT ${base}/webhook`)).toBe("Mudou webhook de integração");
    expect(auditLabel(`DELETE ${base}/webhook`)).toBe("Removeu webhook de integração");
    expect(auditLabel(`POST ${base}/test`)).toBe("Testou integração pelo painel");
    expect(auditLabel(`PUT ${base}`)).toBe("Mudou acesso de integração");
  });
});
