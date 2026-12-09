import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import AgentsPage from "@/app/page";

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));
vi.mock("@/lib/api/client", () => ({
  default: { GET: vi.fn(), POST: vi.fn() },
}));

import client from "@/lib/api/client";

function makeQueryClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false } } });
}

function wrapper({ children }: { children: React.ReactNode }) {
  return <QueryClientProvider client={makeQueryClient()}>{children}</QueryClientProvider>;
}

const emptyPage = { items: [], total: 0, page: 1, page_size: 20 };

const mockPage = {
  items: [
    {
      id: "11111111-1111-1111-1111-111111111111",
      name: "Agente Alpha",
      description: "Desc do agente",
      created_at: "2025-01-01T00:00:00Z",
      updated_at: "2025-06-01T00:00:00Z",
      current_version: {
        id: "22222222-2222-2222-2222-222222222222",
        version_number: 3,
        label: null,
        status: "published" as const,
        author: "dev",
        created_at: "2025-06-01T00:00:00Z",
      },
      draft_version: null,
    },
    {
      id: "33333333-3333-3333-3333-333333333333",
      name: "Agente Beta",
      description: null,
      created_at: "2025-02-01T00:00:00Z",
      updated_at: "2025-07-01T00:00:00Z",
      current_version: null,
      draft_version: {
        id: "44444444-4444-4444-4444-444444444444",
        version_number: 1,
        label: null,
        status: "draft" as const,
        author: "dev",
        created_at: "2025-07-01T00:00:00Z",
      },
    },
  ],
  total: 2,
  page: 1,
  page_size: 20,
};

describe("AgentsPage", () => {
  beforeEach(() => {
    vi.mocked(client.GET).mockImplementation(async (path) => {
      if (path === "/api/v1/models/capabilities") {
        return {
          data: { "gpt-4o": { extended_thinking: false, structured_output: true, vision: true } },
        } as never;
      }
      if (path === "/api/v1/models/availability") {
        return { data: { "gpt-4o": true } } as never;
      }
      return { data: emptyPage, error: undefined } as never;
    });
  });

  it("exibe estado de carregamento", () => {
    render(<AgentsPage />, { wrapper });
    expect(screen.getByText("Carregando…")).toBeInTheDocument();
  });

  it("cria com modelo e instruções e segue para o editor de configuração", async () => {
    vi.mocked(client.POST).mockClear();
    vi.mocked(client.POST).mockResolvedValue({ data: { id: "novo" } } as never);
    const user = userEvent.setup();
    render(<AgentsPage />, { wrapper });
    await user.click(screen.getByRole("button", { name: "Novo agente" }));
    const dialog = within(screen.getByRole("dialog", { name: "Novo agente" }));
    await user.type(dialog.getByLabelText("Nome do agente"), "Atendimento");
    await user.type(dialog.getByLabelText(/Descrição/), "Acompanha entregas");
    const submit = dialog.getByRole("button", { name: "Salvar rascunho" });
    expect(submit).toBeDisabled();
    const preview = dialog.getByText("Prévia do prompt");
    expect(preview.closest("details")).not.toHaveAttribute("open");
    await user.click(preview);
    expect(dialog.getByText("Preencha a persona ou o objetivo para ver a prévia.")).toBeVisible();
    await dialog.findByRole("option", { name: "gpt-4o" });
    await user.selectOptions(dialog.getByRole("combobox", { name: "Modelo" }), "gpt-4o");
    await user.type(dialog.getByLabelText(/Persona/), "Atendente da loja");
    expect(dialog.getByText("Atendente da loja", { selector: "pre" })).toBeVisible();
    await user.type(dialog.getByLabelText(/Objetivo/), "Informe o prazo");
    expect(
      dialog.getByText(/Atendente da loja\s+Informe o prazo/, { selector: "pre" }),
    ).toBeVisible();
    expect(client.POST).not.toHaveBeenCalled();
    await user.click(submit);
    await waitFor(() => expect(push).toHaveBeenCalledWith("/agents/novo"));
    expect(client.POST).toHaveBeenCalledWith("/api/v1/configs", {
      body: {
        name: "Atendimento",
        description: "Acompanha entregas",
        kind: "agent",
        initial_draft: {
          model_id: "gpt-4o",
          persona: "Atendente da loja",
          objective: "Informe o prazo",
        },
      },
    });
  });

  it("mantém o nome e a descrição para tentar criar novamente após erro", async () => {
    vi.mocked(client.POST)
      .mockResolvedValueOnce({ error: { detail: "Serviço temporariamente indisponível" } } as never)
      .mockResolvedValueOnce({ data: { id: "apos-erro" } } as never);
    const user = userEvent.setup();
    render(<AgentsPage />, { wrapper });
    await user.click(screen.getByRole("button", { name: "Novo agente" }));
    const dialog = within(screen.getByRole("dialog", { name: "Novo agente" }));
    const name = dialog.getByLabelText("Nome do agente");
    const description = dialog.getByLabelText(/Descrição/);
    const model = dialog.getByRole("combobox", { name: "Modelo" });
    const persona = dialog.getByLabelText(/Persona/);
    const submit = dialog.getByRole("button", { name: "Salvar rascunho" });
    await user.type(name, "Atendimento");
    await user.type(description, "Resolve dúvidas");
    await dialog.findByRole("option", { name: "gpt-4o" });
    await user.selectOptions(model, "gpt-4o");
    await user.type(persona, "Atendente da loja");
    await user.click(submit);
    expect(await dialog.findByRole("alert")).toHaveTextContent(
      "Serviço temporariamente indisponível",
    );
    expect(name).toHaveValue("Atendimento");
    expect(description).toHaveValue("Resolve dúvidas");
    expect(model).toHaveValue("gpt-4o");
    expect(persona).toHaveValue("Atendente da loja");
    await user.click(submit);
    await waitFor(() => expect(push).toHaveBeenCalledWith("/agents/apos-erro"));
  });

  it("renderiza lista de agentes", async () => {
    vi.mocked(client.GET).mockResolvedValue({ data: mockPage, error: undefined } as never);
    render(<AgentsPage />, { wrapper });

    const list = await screen.findByRole("table", { name: "Lista de agentes" });
    expect(within(list).getByRole("link", { name: "Abrir Agente Alpha" })).toHaveAttribute(
      "href",
      "/agents/11111111-1111-1111-1111-111111111111",
    );
    expect(within(list).getByRole("link", { name: "Abrir Agente Beta" })).toBeInTheDocument();
  });

  it("exibe badge da versão publicada", async () => {
    vi.mocked(client.GET).mockResolvedValue({ data: mockPage, error: undefined } as never);
    render(<AgentsPage />, { wrapper });

    await waitFor(() => {
      expect(screen.getByText(/v3/)).toBeInTheDocument();
    });
  });

  it("exibe badge de rascunho", async () => {
    vi.mocked(client.GET).mockResolvedValue({ data: mockPage, error: undefined } as never);
    render(<AgentsPage />, { wrapper });

    await waitFor(() => {
      expect(screen.getByText(/rascunho/i)).toBeInTheDocument();
    });
  });

  it("instância vazia mostra os passos e cria a partir de exemplo (UX-02)", async () => {
    vi.mocked(client.GET).mockImplementation((async (path: string) =>
      path === "/api/v1/templates"
        ? {
            data: [
              {
                key: "atendimento-ao-cliente",
                name: "Atendimento ao Cliente",
                description: "Resolução de dúvidas",
                model_id: "claude-haiku-4-5",
              },
            ],
          }
        : { data: { items: [], total: 0, page: 1, page_size: 12 } }) as never);
    vi.mocked(client.POST).mockResolvedValue({ data: { id: "novo" } } as never);
    render(<AgentsPage />, { wrapper });

    expect(await screen.findByText("Seu primeiro agente")).toBeInTheDocument();
    await userEvent.click(
      await screen.findByRole("button", { name: "Criar a partir de Atendimento ao Cliente" }),
    );
    await waitFor(() =>
      expect(client.POST).toHaveBeenCalledWith("/api/v1/templates/{key}", {
        params: { path: { key: "atendimento-ao-cliente" } },
      }),
    );
  });

  it("viewer não vê o botão de criar agente (UX-06)", async () => {
    vi.mocked(client.GET).mockImplementation((async (path: string) =>
      path === "/api/v1/me"
        ? { data: { id: "v", email: "v@x.com", role: "viewer", scopes: ["configs:read"] } }
        : { data: mockPage }) as never);
    render(<AgentsPage />, { wrapper });

    await waitFor(() => expect(screen.getByText(/rascunho/i)).toBeInTheDocument());
    await waitFor(() =>
      expect(screen.queryByRole("button", { name: /novo agente/i })).not.toBeInTheDocument(),
    );
    expect(screen.queryByRole("link", { name: /testar agente/i })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Abrir Agente Alpha" })).toBeInTheDocument();
  });

  it("exibe mensagem de erro quando a API falha", async () => {
    vi.mocked(client.GET).mockResolvedValue({
      data: undefined,
      error: { detail: "erro" },
    } as never);
    render(<AgentsPage />, { wrapper });

    await waitFor(() => {
      expect(screen.getByText("Erro ao carregar agentes.")).toBeInTheDocument();
    });
  });
});
