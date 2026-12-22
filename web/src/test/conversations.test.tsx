import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import ChannelsPage from "@/app/canais/page";
import ConversationsPage from "@/app/conversas/page";

vi.mock("@/lib/api/client", () => ({
  default: { GET: vi.fn(), POST: vi.fn(), PUT: vi.fn(), DELETE: vi.fn() },
}));
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn(), warning: vi.fn() } }));

import client from "@/lib/api/client";

const CONV = "cccccccc-cccc-cccc-cccc-cccccccccccc";

function wrap(ui: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

const summary = {
  id: CONV,
  channel_id: "ch",
  channel_name: "Atendimento",
  channel_kind: "whatsapp",
  user_id: "whatsapp:5511999990000",
  status: "human",
  assigned_to: null,
  assigned_label: null,
  handoff_reason: "pedido do cliente",
  last_message: "Quero falar com um atendente",
  last_message_at: "2026-11-13T12:00:00Z",
};

const detail = {
  ...summary,
  messages: [
    {
      id: "m1",
      direction: "in",
      author: "customer",
      author_label: null,
      text: "Quero falar com um atendente",
      status: "received",
      error: null,
      created_at: "2026-11-13T12:00:00Z",
    },
    {
      id: "m2",
      direction: "out",
      author: "attendant:u1",
      author_label: "ana@exemplo.com",
      text: "Oi, sou a Ana",
      status: "failed",
      error: "WhatsApp recusou (400): janela de 24 horas",
      created_at: "2026-11-13T12:01:00Z",
    },
  ],
};

beforeEach(() => {
  vi.resetAllMocks();
});

describe("Conversas", () => {
  it("abre a conversa da fila, mostra a falha de envio e responde pelo canal", async () => {
    vi.mocked(client.GET).mockImplementation((async (path: string) =>
      path === "/api/v1/conversations" ? { data: [summary] } : { data: detail }) as never);
    vi.mocked(client.POST).mockResolvedValue({ data: detail } as never);
    wrap(<ConversationsPage />);

    await userEvent.click(await screen.findByRole("button", { name: /whatsapp:5511999990000/ }));
    expect(await screen.findByText("Motivo da passagem: pedido do cliente")).toBeInTheDocument();
    expect(screen.getByText(/ana@exemplo.com/)).toBeInTheDocument();
    expect(screen.getByText(/Não enviada: WhatsApp recusou/)).toBeInTheDocument();

    await userEvent.type(screen.getByLabelText("Responder pelo canal"), "Pode me passar o pedido?");
    await userEvent.click(screen.getByRole("button", { name: "Enviar" }));
    await waitFor(() =>
      expect(client.POST).toHaveBeenCalledWith("/api/v1/conversations/{conversation_id}/reply", {
        params: { path: { conversation_id: CONV } },
        body: { text: "Pode me passar o pedido?" },
      }),
    );
  });

  it("com outra pessoa atendendo, oferece assumir em vez de responder", async () => {
    const withAna = { ...detail, assigned_to: "u1", assigned_label: "ana@exemplo.com" };
    vi.mocked(client.GET).mockImplementation((async (path: string) => {
      if (path === "/api/v1/me") return { data: { id: "u2", role: "editor" } };
      return path === "/api/v1/conversations" ? { data: [summary] } : { data: withAna };
    }) as never);
    vi.mocked(client.POST).mockResolvedValue({ data: withAna } as never);
    wrap(<ConversationsPage />);

    await userEvent.click(await screen.findByRole("button", { name: /whatsapp:5511999990000/ }));
    expect(await screen.findByText(/ana@exemplo.com está atendendo/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Responder pelo canal")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Assumir no lugar" }));
    await waitFor(() =>
      expect(client.POST).toHaveBeenCalledWith("/api/v1/conversations/{conversation_id}/take", {
        params: { path: { conversation_id: CONV } },
      }),
    );
  });

  describe("com duas conversas na fila", () => {
    const OTHER = "dddddddd-dddd-dddd-dddd-dddddddddddd";
    const other = { ...detail, id: OTHER, user_id: "whatsapp:5511888880000", messages: [] };
    const openFirst = () =>
      userEvent.click(screen.getByRole("button", { name: /whatsapp:5511999990000/ }));
    const openOther = () =>
      userEvent.click(screen.getByRole("button", { name: /whatsapp:5511888880000/ }));
    const replyBox = () => screen.findByLabelText("Responder pelo canal");

    // as duas ficam no cache: a troca seguinte não passa por "Carregando"
    async function openBoth() {
      vi.mocked(client.GET).mockImplementation((async (
        path: string,
        opts?: { params?: { path?: { conversation_id?: string } } },
      ) => {
        if (path === "/api/v1/conversations") return { data: [summary, other] };
        return { data: opts?.params?.path?.conversation_id === OTHER ? other : detail };
      }) as never);
      wrap(<ConversationsPage />);
      await screen.findByRole("button", { name: /whatsapp:5511888880000/ });
      await openOther();
      await replyBox();
      await openFirst();
      await screen.findByText("Oi, sou a Ana");
    }

    it("o rascunho fica com a conversa em que foi escrito", async () => {
      vi.mocked(client.POST).mockResolvedValue({ data: other } as never);
      await openBoth();
      await userEvent.type(await replyBox(), "Seu pedido é o 42");

      await openOther();
      expect(await replyBox()).toHaveValue("");
      await userEvent.type(await replyBox(), "Bom dia");
      await userEvent.click(screen.getByRole("button", { name: "Enviar" }));
      await waitFor(() =>
        expect(client.POST).toHaveBeenCalledWith("/api/v1/conversations/{conversation_id}/reply", {
          params: { path: { conversation_id: OTHER } },
          body: { text: "Bom dia" },
        }),
      );
      await waitFor(async () => expect(await replyBox()).toHaveValue(""));

      await openFirst();
      expect(await replyBox()).toHaveValue("Seu pedido é o 42");
    });

    it("envio que termina depois da troca limpa só a conversa enviada", async () => {
      let finishReply: (value: unknown) => void = () => {};
      vi.mocked(client.POST).mockReturnValue(
        new Promise((resolve) => {
          finishReply = resolve;
        }) as never,
      );
      await openBoth();
      await userEvent.type(await replyBox(), "Resposta em envio");
      await userEvent.click(screen.getByRole("button", { name: "Enviar" }));

      await openOther();
      await userEvent.type(await replyBox(), "Outro rascunho");
      // voltar antes do fim não pode oferecer o mesmo envio de novo
      await openFirst();
      expect(screen.getByRole("button", { name: "Enviando…" })).toBeDisabled();
      await openOther();

      await act(async () => finishReply({ data: detail }));
      expect(await replyBox()).toHaveValue("Outro rascunho");
      await openFirst();
      expect(await replyBox()).toHaveValue("");
    });
  });
});

describe("Canais", () => {
  it("cria um canal do Slack com os campos da credencial do Slack", async () => {
    vi.mocked(client.GET).mockImplementation((async (
      path: string,
      opts: { params?: { query?: { kind?: string } } },
    ) =>
      path === "/api/v1/channels"
        ? { data: [] }
        : {
            data: {
              items:
                opts?.params?.query?.kind === "agent"
                  ? [{ id: "a1", name: "Atendimento", kind: "agent" }]
                  : [],
            },
          }) as never);
    vi.mocked(client.POST).mockResolvedValue({ data: {} } as never);
    wrap(<ChannelsPage />);

    await userEvent.click(await screen.findByRole("button", { name: "Novo canal" }));
    await userEvent.selectOptions(screen.getByLabelText("Tipo"), "slack");
    expect(screen.queryByLabelText("ID do número")).not.toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Nome"), "Slack interno");
    await userEvent.selectOptions(await screen.findByLabelText("Quem responde"), "a1");
    await userEvent.type(screen.getByLabelText("Bot token (xoxb-…)"), "xoxb-1");
    await userEvent.type(screen.getByLabelText("Signing secret"), "s3");
    await userEvent.click(screen.getByRole("button", { name: "Salvar canal" }));
    await waitFor(() =>
      expect(client.POST).toHaveBeenCalledWith("/api/v1/channels", {
        body: expect.objectContaining({
          kind: "slack",
          name: "Slack interno",
          config_id: "a1",
          credentials: { bot_token: "xoxb-1", signing_secret: "s3" },
          // aviso ao titular e saída já vêm preenchidos (ADR-0045)
          welcome_message: expect.stringContaining("assistente automático"),
          exit_keywords: ["sair", "apagar meus dados"],
        }),
      }),
    );
  });
});
