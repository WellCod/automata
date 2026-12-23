import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { McpToolReview } from "@/components/mcp-tool-review";
import McpServersPage from "@/app/mcp/page";
import { McpContractDiff } from "@/components/mcp-contract-diff";
import { McpServerForm, slugify } from "@/components/mcp-server-form";
import { type McpBinding, type McpServer, McpToolsSelector } from "@/components/mcp-tools-selector";

vi.mock("@/lib/api/client", () => ({
  default: { GET: vi.fn(), POST: vi.fn() },
}));

import client from "@/lib/api/client";

const crm: McpServer = {
  id: "s1",
  name: "CRM",
  slug: "crm",
  url: "https://crm.exemplo.com/mcp",
  timeout_seconds: 30,
  header_names: ["Authorization"],
  tools: [
    { name: "buscar_cliente", description: "Busca cliente", input_schema: {} },
    { name: "cancelar_assinatura", description: "Cancela", input_schema: {} },
  ],
  tools_discovered_at: "2026-10-15T12:00:00Z",
  updated_by: "owner",
  created_at: "2026-10-15T12:00:00Z",
  updated_at: "2026-10-15T12:00:00Z",
};

function wrapper({ children }: { children: React.ReactNode }) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={qc}>{children}</QueryClientProvider>;
}

function Harness({
  onValue,
  initial = [],
}: {
  onValue: (v: McpBinding[]) => void;
  initial?: McpBinding[];
}) {
  const [value, setValue] = useState(initial);
  return (
    <McpToolsSelector
      value={value}
      onChange={(v) => {
        setValue(v);
        onValue(v);
      }}
    />
  );
}

describe("McpToolsSelector", () => {
  beforeEach(() => {
    vi.mocked(client.GET).mockResolvedValue({ data: [crm], error: undefined } as never);
  });

  it("liga o servidor sem nenhuma tool e o owner escolhe (#417)", async () => {
    const onValue = vi.fn();
    const user = userEvent.setup();
    render(<Harness onValue={onValue} />, { wrapper });

    await user.click(await screen.findByLabelText("CRM"));
    expect(onValue).toHaveBeenLastCalledWith([
      { server_id: "s1", tools: [], require_confirmation: [] },
    ]);
    expect(screen.getByText(/Marque as ferramentas que o agente pode chamar/)).toBeInTheDocument();

    await user.click(screen.getByLabelText("Liberar buscar_cliente"));
    expect(onValue).toHaveBeenLastCalledWith([
      { server_id: "s1", tools: ["buscar_cliente"], require_confirmation: ["buscar_cliente"] },
    ]);
    expect(screen.getByLabelText("Liberar cancelar_assinatura")).not.toBeChecked();
    expect(screen.queryByLabelText("Todas")).not.toBeInTheDocument();
  });

  it("confirmação só para tool liberada e some ao desliberar", async () => {
    const onValue = vi.fn();
    const user = userEvent.setup();
    render(<Harness onValue={onValue} />, { wrapper });

    await user.click(await screen.findByLabelText("CRM"));
    await user.click(screen.getByLabelText("Liberar buscar_cliente"));
    await user.click(screen.getByLabelText("Liberar cancelar_assinatura"));
    await user.click(screen.getByLabelText("Pedir confirmação antes de buscar_cliente"));
    expect(onValue).toHaveBeenLastCalledWith([
      {
        server_id: "s1",
        tools: ["buscar_cliente", "cancelar_assinatura"],
        require_confirmation: ["cancelar_assinatura"],
      },
    ]);

    await user.click(screen.getByLabelText("Liberar cancelar_assinatura"));
    expect(onValue).toHaveBeenLastCalledWith([
      { server_id: "s1", tools: ["buscar_cliente"], require_confirmation: [] },
    ]);
    expect(screen.getByLabelText("Pedir confirmação antes de cancelar_assinatura")).toBeDisabled();
  });

  it("mantém o vínculo antigo sem ferramentas liberadas até escolher cada uma", async () => {
    const onValue = vi.fn();
    const user = userEvent.setup();
    render(
      <Harness
        onValue={onValue}
        initial={[{ server_id: "s1", tools: null, require_confirmation: [] }]}
      />,
      { wrapper },
    );

    expect(await screen.findByText(/vínculo antigo está sem permissões/)).toBeVisible();
    expect(screen.getByLabelText("Liberar buscar_cliente")).not.toBeChecked();
    await user.click(screen.getByLabelText("Liberar cancelar_assinatura"));
    expect(onValue).toHaveBeenLastCalledWith([
      {
        server_id: "s1",
        tools: ["cancelar_assinatura"],
        require_confirmation: ["cancelar_assinatura"],
      },
    ]);
  });

  it("orienta quando não há servidor cadastrado", async () => {
    vi.mocked(client.GET).mockResolvedValue({ data: [], error: undefined } as never);
    render(<McpToolsSelector value={[]} onChange={vi.fn()} />, { wrapper });
    await waitFor(() => {
      expect(screen.getByText(/nenhum servidor mcp cadastrado/i)).toBeInTheDocument();
    });
  });
});

describe("McpServerForm", () => {
  it("gera slug a partir do nome", () => {
    expect(slugify("CRM Vendas São Paulo")).toBe("crm_vendas_sao_paulo");
    expect(slugify("123 api")).toBe("mcp_123_api");
  });

  it("na edição não reenvia headers salvos sem pedido explícito", async () => {
    const onSubmit = vi.fn();
    const user = userEvent.setup();
    render(<McpServerForm server={crm} pending={false} onSubmit={onSubmit} onCancel={vi.fn()} />);

    expect(screen.getByText("Salvos: Authorization")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Salvar" }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalled());
    expect(onSubmit.mock.calls[0][0].headers).toBeNull();
  });

  it("no cadastro envia os headers digitados", async () => {
    const onSubmit = vi.fn();
    const user = userEvent.setup();
    render(<McpServerForm pending={false} onSubmit={onSubmit} onCancel={vi.fn()} />);

    await user.type(screen.getByLabelText("Nome"), "ERP");
    const url = screen.getByLabelText("URL (streamable HTTP)");
    await user.clear(url);
    await user.type(url, "https://erp.exemplo.com/mcp");
    await user.click(screen.getByRole("button", { name: "Adicionar header" }));
    await user.type(screen.getByLabelText("Nome do header 1"), "Authorization");
    await user.type(screen.getByLabelText("Valor do header 1"), "Bearer x");
    await user.click(screen.getByRole("button", { name: "Salvar" }));

    await waitFor(() => expect(onSubmit).toHaveBeenCalled());
    expect(onSubmit.mock.calls[0][0]).toEqual({
      name: "ERP",
      slug: "erp",
      url: "https://erp.exemplo.com/mcp",
      timeout_seconds: 30,
      headers: { Authorization: "Bearer x" },
    });
  });
});

describe("McpToolReview", () => {
  it("mostra os contratos e o impacto, e envia a revisão apresentada ao aprovar", async () => {
    vi.mocked(client.GET).mockImplementation(
      async (path: string) =>
        (path.endsWith("/tool-impact")
          ? {
              data: [
                { id: "a1", name: "Agente fictício", kind: "agent", versions: [2] },
                { id: "w1", name: "Fluxo fictício", kind: "workflow", versions: [4] },
              ],
            }
          : { data: { role: "owner" } }) as never,
    );
    vi.mocked(client.POST).mockResolvedValue({ data: {} } as never);
    const name = "buscar_cliente";
    const revision = "a".repeat(64);
    render(
      <McpToolReview
        serverId="s1"
        change={{
          name,
          revision,
          approved: { name, description: "Busca anterior", input_schema: {} },
          observed: { name, description: "Busca atual", input_schema: { type: "object" } },
        }}
      />,
      { wrapper },
    );

    const summary = screen.getByText(/Ferramenta alterada/);
    await userEvent.click(summary);
    expect(await screen.findByText("Busca anterior")).toBeInTheDocument();
    expect(screen.getByText("Busca atual")).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: "Agente fictício" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Fluxo fictício" })).toBeInTheDocument();
    await userEvent.click(await screen.findByRole("button", { name: "Aprovar novo contrato" }));
    expect(client.POST).toHaveBeenCalledWith(
      "/api/v1/mcp-servers/{server_id}/approve-tool-change",
      {
        params: { path: { server_id: "s1" } },
        body: { name, revision },
      },
    );
  });
});

it("apresenta uma ferramenta nova sem contrato anterior", async () => {
  const name = "consultar_pedido";
  render(
    <McpToolReview
      serverId="s1"
      change={{
        name,
        approved: null,
        observed: {
          name,
          description: "Consulta um pedido fictício",
          input_schema: { properties: { pedido: { type: "string" } } },
        },
        revision: "a".repeat(64),
      }}
    />,
    { wrapper },
  );

  await userEvent.click(screen.getByText(/Nova ferramenta/));
  expect(await screen.findAllByText("Adicionado", { exact: true })).toHaveLength(2);
  await userEvent.click(screen.getByText("Ver contratos completos"));
  expect(await screen.findByText("Ainda sem aprovação")).toBeInTheDocument();
});

it("verifica o contrato mais recente sem fechar a revisão nem aprovar automaticamente", async () => {
  const name = "buscar_cliente";
  const previous = { name, description: "Contrato original", input_schema: {} };
  const stale = {
    name,
    approved: previous,
    observed: { ...previous, description: "Primeira alteração" },
    revision: "a".repeat(64),
  };
  const recent = {
    ...stale,
    observed: { ...previous, description: "Alteração mais recente" },
    revision: "b".repeat(64),
  };
  let server = { ...crm, tool_changes: [stale] };
  vi.mocked(client.GET).mockImplementation(
    async (path: string) =>
      (path.endsWith("/me")
        ? { data: { role: "owner" } }
        : path.endsWith("/tool-impact")
          ? { data: [{ id: "a1", name: "Agente fictício", kind: "agent", versions: [2] }] }
          : { data: [server] }) as never,
  );
  const approvals: string[] = [];
  vi.mocked(client.POST).mockImplementation(async (path: string, args: unknown) => {
    if (path.endsWith("/discover")) {
      server = { ...server, tool_changes: [recent] };
      return { data: server } as never;
    }
    const { body } = args as { body: { revision: string } };
    approvals.push(body.revision);
    if (body.revision === stale.revision) {
      return { error: { detail: "O contrato mudou." }, response: { status: 409 } } as never;
    }
    server = { ...server, tool_changes: [] };
    return { data: server } as never;
  });

  render(<McpServersPage />, { wrapper });
  const summary = await screen.findByText(/Ferramenta alterada/);
  await userEvent.click(summary);
  expect(await screen.findByText("Primeira alteração")).toBeVisible();
  const approve = await screen.findByRole("button", { name: "Aprovar novo contrato" });
  await userEvent.click(approve);

  const recheck = await screen.findByRole("button", { name: "Verificar novamente" });
  expect(approve).toBeDisabled();
  await userEvent.click(recheck);
  expect(await screen.findByText("Alteração mais recente")).toBeVisible();
  expect(screen.getByText(/Ferramenta alterada/)).toBe(summary);
  expect(await screen.findByRole("link", { name: "Agente fictício" })).toBeVisible();
  expect(approvals).toEqual([stale.revision]);

  await userEvent.click(screen.getByRole("button", { name: "Aprovar novo contrato" }));
  await waitFor(() => expect(approvals).toEqual([stale.revision, recent.revision]));
});

it("identifica campos adicionados, removidos e alterados no esquema MCP", () => {
  render(
    <McpContractDiff
      approved={{
        name: "consultar_status",
        description: "Descrição anterior",
        input_schema: {
          properties: {
            cadastro: {
              properties: {
                idioma: { type: "string" },
                limite: { type: "integer", default: 1 },
                id: { type: "string" },
              },
            },
          },
          required: ["cadastro"],
        },
      }}
      observed={{
        name: "consultar_status",
        description: "Descrição atual",
        input_schema: {
          required: ["cadastro"],
          properties: {
            cadastro: {
              properties: {
                id: { type: "string" },
                limite: { type: "string", default: "1" },
                formato: { type: "string" },
              },
            },
          },
        },
      }}
    />,
  );
  const region = within(screen.getByRole("region", { name: "Mudanças no contrato" }));
  const added = within(region.getByText(/properties › formato$/).closest("li")!);
  expect(added.getByText("Adicionado")).toBeVisible();
  expect(added.getByText("Depois")).toBeVisible();
  expect(added.queryByText("Antes")).not.toBeInTheDocument();
  const removed = within(region.getByText(/properties › idioma$/).closest("li")!);
  expect(removed.getByText("Removido")).toBeVisible();
  expect(removed.queryByText("Depois")).not.toBeInTheDocument();
  const changed = within(region.getByText(/properties › limite › type$/).closest("li")!);
  expect(changed.getByText("Alterado")).toBeVisible();
  expect(changed.getByText('"integer"')).toBeVisible();
  expect(changed.getByText('"string"')).toBeVisible();
  const changedDefault = within(screen.getByText(/limite › default$/).closest("li")!);
  expect(changedDefault.getByText("1", { exact: true })).toBeVisible();
  expect(changedDefault.getByText('"1"', { exact: true })).toBeVisible();
  expect(region.queryByText(/› id › type$/)).not.toBeInTheDocument();
  expect(region.queryByText(/› required$/)).not.toBeInTheDocument();
});

it("abre o histórico de aprovações e mostra autor, data e mudanças da revisão", async () => {
  const approvedAt = "2026-12-03T18:01:00Z";
  vi.mocked(client.GET).mockImplementation((async (path: string) => {
    if (path === "/api/v1/me") return { data: { role: "owner" } };
    if (path.endsWith("/tool-review-approvers")) return { data: [] };
    if (path.endsWith("/tool-review-history")) {
      return {
        data: {
          items: [
            {
              id: "r1",
              approved_at: approvedAt,
              approved_by: "u1",
              approver_email: "revisora@example.com",
              before: { name: "consultar_status", input_schema: { properties: { idioma: {} } } },
              after: { name: "consultar_status", input_schema: { properties: { formato: {} } } },
            },
          ],
          next_cursor: null,
        },
      };
    }
    return { data: [crm] };
  }) as never);

  render(<McpServersPage />, { wrapper });
  const history = await screen.findByText("Histórico de revisões aprovadas");
  expect(client.GET).not.toHaveBeenCalledWith(
    "/api/v1/mcp-servers/{server_id}/tool-review-history",
    expect.anything(),
  );
  await userEvent.click(history);
  expect(await screen.findByText(/revisora@example.com/)).toBeVisible();
  const entry = screen.getByText("consultar_status", { exact: true }).closest("details")!;
  expect(entry.querySelector("time")).toHaveAttribute("datetime", approvedAt);
  expect(screen.queryByRole("region", { name: "Mudanças no contrato" })).not.toBeInTheDocument();
  await userEvent.click(within(entry).getByText("consultar_status"));
  const comparison = within(await screen.findByRole("region", { name: "Mudanças no contrato" }));
  expect(comparison.getByText("Adicionado")).toBeVisible();
  expect(comparison.getByText("Removido")).toBeVisible();
});

it("mostra somente as revisões da conta aprovadora selecionada", async () => {
  const ana = { id: "u1", email: "ana@example.com" };
  const bruno = { id: "u2", email: "bruno@example.com" };
  const reviews = [ana, bruno].map(({ id, email }) => ({
    id,
    approved_at: "2026-12-03T18:01:00Z",
    approved_by: id,
    approver_email: email,
    before: { name: "consultar_status", input_schema: {} },
    after: { name: "consultar_status", input_schema: {} },
  }));
  vi.mocked(client.GET).mockImplementation((async (
    path: string,
    options?: { params: { query?: { approver?: string } } },
  ) => {
    if (path === "/api/v1/me") return { data: { role: "owner" } };
    if (path.endsWith("/tool-review-approvers")) return { data: [ana, bruno] };
    if (path.endsWith("/tool-review-history")) {
      const approver = options?.params.query?.approver;
      return {
        data: {
          items: approver ? reviews.filter((review) => review.approved_by === approver) : reviews,
          next_cursor: null,
        },
      };
    }
    return { data: [crm] };
  }) as never);

  render(<McpServersPage />, { wrapper });
  await userEvent.click(await screen.findByText("Histórico de revisões aprovadas"));
  const filter = await screen.findByRole("combobox", { name: "Aprovador" });
  expect(await screen.findByText(/ana@example.com ·/)).toBeVisible();
  expect(screen.getByText(/bruno@example.com ·/)).toBeVisible();

  await userEvent.selectOptions(filter, ana.id);
  expect(await screen.findByText(/ana@example.com ·/)).toBeVisible();
  expect(screen.queryByText(/bruno@example.com ·/)).not.toBeInTheDocument();
  await userEvent.selectOptions(filter, bruno.id);
  expect(await screen.findByText(/bruno@example.com ·/)).toBeVisible();
  expect(screen.queryByText(/ana@example.com ·/)).not.toBeInTheDocument();

  await userEvent.selectOptions(filter, "");
  expect(await screen.findByText(/ana@example.com ·/)).toBeVisible();
  expect(screen.getByText(/bruno@example.com ·/)).toBeVisible();
});

const changedCrm: McpServer = {
  ...crm,
  tool_changes: [
    {
      name: "buscar_cliente",
      approved: crm.tools![0]!,
      observed: { name: "buscar_cliente", description: "Outra", input_schema: {} },
      revision: "a".repeat(64),
    },
  ],
};

it("o primeiro teste conta as ferramentas encontradas, e não só as aprovadas", async () => {
  const neverTested: McpServer = { ...crm, tools: null, tools_discovered_at: null };
  const firstTest: McpServer = {
    ...crm,
    tools: [],
    tool_changes: crm.tools!.map((tool) => ({
      name: tool.name,
      approved: null,
      observed: tool,
      revision: "a".repeat(64),
    })),
  };
  vi.mocked(client.GET).mockImplementation((async (path: string) => {
    if (path === "/api/v1/me") return { data: { role: "owner", scopes: ["agent_os:admin"] } };
    if (path === "/api/v1/mcp-servers") return { data: [neverTested] };
    return { data: [] };
  }) as never);
  vi.mocked(client.POST).mockResolvedValue({ data: firstTest } as never);
  render(<McpServersPage />, { wrapper });
  await userEvent.click(await screen.findByRole("button", { name: "Testar conexão" }));
  expect(await screen.findByText(/2 ferramentas encontradas, 0 aprovadas/)).toBeInTheDocument();
});

it("mostra no cadastro e no agente a ferramenta bloqueada por contrato alterado", async () => {
  vi.mocked(client.GET).mockImplementation((async (path: string) => {
    if (path === "/api/v1/me") return { data: { role: "editor", scopes: ["mcp_servers:read"] } };
    if (path === "/api/v1/mcp-servers") return { data: [changedCrm] };
    return { data: [] };
  }) as never);
  const { unmount } = render(<McpServersPage />, { wrapper });
  expect(
    await screen.findByText("1 ferramenta mudou no servidor e está bloqueada até a revisão."),
  ).toBeInTheDocument();
  expect(screen.getByText("1 de 2")).toBeInTheDocument();
  unmount();

  render(
    <Harness
      onValue={vi.fn()}
      initial={[{ server_id: "s1", tools: ["buscar_cliente"], require_confirmation: [] }]}
    />,
    { wrapper },
  );
  expect(await screen.findAllByText(/Mudou no servidor: bloqueada/)).toHaveLength(1);
});

it("leitor vê os servidores sem os botões de cadastro nem de teste de conexão", async () => {
  vi.mocked(client.GET).mockImplementation((async (path: string) => {
    if (path === "/api/v1/me")
      return {
        data: { id: "v", email: "v@x.com", role: "viewer", scopes: ["mcp_servers:read"] },
      };
    if (path === "/api/v1/mcp-servers") return { data: [crm] };
    return { data: [] };
  }) as never);
  render(<McpServersPage />, { wrapper });
  expect(await screen.findByText("CRM")).toBeVisible();
  await waitFor(() => expect(screen.queryByRole("button", { name: "Editar" })).toBeNull());
  expect(screen.queryByRole("button", { name: "Excluir" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Testar conexão" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Novo servidor" })).toBeNull();
});
