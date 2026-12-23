import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import ChannelsPage from "@/app/canais/page";
import ConversationsPage from "@/app/conversas/page";
import { personLabel } from "@/lib/api/channels";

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
  free_text_allowed: true,
  window_closes_at: null,
  templates_available: false,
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

describe("Conversa fora da janela de 24 horas", () => {
  const template = {
    name: "retomada",
    language: "pt_BR",
    category: "UTILITY",
    header: "Pedido {{1}}",
    body: "Oi, {{1}}.",
    footer: null,
    buttons: [],
    variables: [
      { key: "header:1", part: "header", name: "1", example: "42" },
      { key: "body:1", part: "body", name: "1", example: "Ana" },
    ],
    unsupported: null,
  };
  const closed = {
    ...detail,
    free_text_allowed: false,
    templates_available: true,
    messages: [
      { ...detail.messages[0], text: "Quando chega?", from_audio: true, template: null },
      { ...detail.messages[1], status: "sent", error: null, template: "boas_vindas" },
    ],
  };

  async function open(conversation: object, templates: object[] = [template]) {
    vi.mocked(client.GET).mockImplementation((async (path: string) => {
      if (path === "/api/v1/conversations") return { data: [summary] };
      if (path.endsWith("/templates")) return { data: { templates, truncated: false } };
      return { data: conversation };
    }) as never);
    wrap(<ConversationsPage />);
    await userEvent.click(await screen.findByRole("button", { name: /whatsapp:5511999990000/ }));
  }

  const sentBodies = () =>
    (
      vi.mocked(client.POST).mock.calls as unknown as [string, { body: { request_id: string } }][]
    ).map(([, options]) => options.body);

  it("troca a caixa de texto pelo modelo, com prévia, e marca áudio e modelo", async () => {
    vi.mocked(client.POST).mockResolvedValue({ data: closed } as never);
    await open(closed, [
      template,
      { ...template, name: "com_foto", unsupported: "cabeçalho com mídia" },
    ]);
    const picker = await screen.findByLabelText("Modelo de mensagem");
    expect(screen.queryByLabelText("Responder pelo canal")).not.toBeInTheDocument();
    expect(screen.getByText(/Áudio transcrito/)).toBeInTheDocument();
    expect(screen.getByText(/Modelo boas_vindas/)).toBeInTheDocument();
    expect(screen.getByRole("option", { name: /com_foto.*não suportado/ })).toBeDisabled();

    await userEvent.selectOptions(picker, "pt_BR/retomada");
    expect(screen.getByRole("button", { name: "Enviar modelo" })).toBeDisabled();
    await userEvent.type(screen.getByLabelText(/Título: variável 1/), "42");
    await userEvent.type(screen.getByLabelText(/Texto: variável 1/), "Ana");
    expect(screen.getByRole("group", { name: "Prévia" })).toHaveTextContent("Pedido 42Oi, Ana.");
    await userEvent.click(screen.getByRole("button", { name: "Enviar modelo" }));
    await waitFor(() =>
      expect(client.POST).toHaveBeenCalledWith("/api/v1/conversations/{conversation_id}/template", {
        params: { path: { conversation_id: CONV } },
        body: {
          request_id: expect.any(String),
          name: "retomada",
          language: "pt_BR",
          values: { "header:1": "42", "body:1": "Ana" },
        },
      }),
    );
  });

  it("tentar de novo usa o mesmo pedido e mudar o texto cria outro", async () => {
    vi.mocked(client.POST).mockResolvedValue({ error: { detail: "sem resposta" } } as never);
    await open(closed, [{ ...template, header: null, variables: [template.variables[1]] }]);
    await userEvent.selectOptions(
      await screen.findByLabelText("Modelo de mensagem"),
      "pt_BR/retomada",
    );
    const field = screen.getByLabelText(/Texto: variável 1/);
    await userEvent.type(field, "Ana");
    const button = () => screen.getByRole("button", { name: "Enviar modelo" });
    await userEvent.click(button());
    await waitFor(() => expect(button()).toBeEnabled());
    await userEvent.click(button());
    await waitFor(() => expect(button()).toBeEnabled());
    await userEvent.type(field, " Maria");
    await userEvent.click(button());
    await waitFor(() => expect(client.POST).toHaveBeenCalledTimes(3));
    const [first, second, third] = sentBodies().map((body) => body.request_id);
    expect(second).toBe(first);
    expect(third).not.toBe(first);
  });

  it("sem o ID da conta diz onde preencher", async () => {
    await open({ ...closed, templates_available: false });
    expect(await screen.findByText(/O owner preenche em Canais/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Modelo de mensagem")).not.toBeInTheDocument();
  });
});

describe("Áudio e modelos no canal", () => {
  const channel = {
    id: "ch",
    kind: "whatsapp",
    name: "Atendimento",
    enabled: true,
    config_id: "a1",
    config_name: "Atendimento",
    handoff_enabled: true,
    handoff_keywords: [],
    handoff_message: "Um momento.",
    welcome_message: "Sou um robô.",
    exit_keywords: ["sair"],
    person_monthly_usd: null,
    transcription_model: null,
    business_account_id: null,
    webhook_path: "/hooks/channels/ch",
  };

  async function edit(models: object[], saved: object = channel) {
    vi.mocked(client.GET).mockImplementation((async (path: string) => {
      if (path === "/api/v1/channels") return { data: [saved] };
      if (path === "/api/v1/channels/transcription-models") return { data: models };
      return { data: { items: [{ id: "a1", name: "Atendimento", kind: "agent" }] } };
    }) as never);
    vi.mocked(client.PUT).mockResolvedValue({ data: saved } as never);
    wrap(<ChannelsPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Editar" }));
    return screen.findByLabelText(/Transcrição de áudio/);
  }

  it("sem a chave da OpenAI só dá para deixar desligada", async () => {
    const select = await edit([]);
    expect(select).toHaveValue("");
    expect(select.querySelectorAll("option")).toHaveLength(1);
    expect(screen.getByText(/Precisa da OPENAI_API_KEY/)).toBeInTheDocument();
  });

  it("liga a transcrição, avisa do aviso vazio e salva o ID da conta", async () => {
    const select = await edit([{ id: "gpt-transcribe", usd_per_minute: 0.0045 }]);
    await screen.findByRole("option", { name: /gpt-transcribe · US\$ 0,0045 por minuto/ });
    await userEvent.selectOptions(select, "gpt-transcribe");
    expect(screen.queryByText(/ninguém é avisado/)).not.toBeInTheDocument();
    await userEvent.clear(screen.getByLabelText(/Mensagem de primeiro contato/));
    expect(screen.getByText(/ninguém é avisado/)).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText(/ID da conta do WhatsApp Business/), "102290129");
    // a lista falsa repete o config em cada tipo
    await screen.findAllByRole("option", { name: /^Atendimento/ });
    await userEvent.click(screen.getByRole("button", { name: "Salvar canal" }));
    await waitFor(() =>
      expect(client.PUT).toHaveBeenCalledWith("/api/v1/channels/{channel_id}", {
        params: { path: { channel_id: "ch" } },
        body: expect.objectContaining({
          transcription_model: "gpt-transcribe",
          business_account_id: "102290129",
        }),
      }),
    );
  });
});

describe("Canais", () => {
  it("cria um canal do Slack com os campos da credencial do Slack", async () => {
    vi.mocked(client.GET).mockImplementation((async (
      path: string,
      opts: { params?: { query?: { kind?: string } } },
    ) =>
      path.startsWith("/api/v1/channels")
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

  it("cria o chat do site sem credencial e com os limites", async () => {
    vi.mocked(client.GET).mockImplementation((async (path: string) =>
      path.startsWith("/api/v1/channels")
        ? { data: [] }
        : { data: { items: [{ id: "a1", name: "Atendimento", kind: "agent" }] } }) as never);
    vi.mocked(client.POST).mockResolvedValue({ data: {} } as never);
    wrap(<ChannelsPage />);

    await userEvent.click(await screen.findByRole("button", { name: "Novo canal" }));
    await userEvent.selectOptions(screen.getByLabelText("Tipo"), "web");
    await userEvent.type(screen.getByLabelText("Nome"), "Site");
    await screen.findAllByRole("option", { name: /^Atendimento/ });
    await userEvent.selectOptions(screen.getByLabelText("Quem responde"), "a1");
    await userEvent.type(screen.getByLabelText(/Endereços do site/), "https://www.exemplo.com");
    await userEvent.type(screen.getByLabelText(/Teto do canal no mês/), "20");
    await userEvent.click(screen.getByRole("button", { name: "Salvar canal" }));
    await waitFor(() =>
      expect(client.POST).toHaveBeenCalledWith("/api/v1/channels", {
        body: expect.objectContaining({
          kind: "web",
          web_settings: expect.objectContaining({
            origins: ["https://www.exemplo.com"],
            monthly_usd: 20,
            daily_messages_per_visitor: 50,
          }),
        }),
      }),
    );
  });
});

describe("Conversa do chat do site", () => {
  it("avisa quando o visitante não tem mais como ver a resposta", async () => {
    const closed = { ...detail, channel_kind: "web", visitor_reachable: false };
    vi.mocked(client.GET).mockImplementation((async (path: string) =>
      path === "/api/v1/conversations" ? { data: [summary] } : { data: closed }) as never);
    wrap(<ConversationsPage />);
    await userEvent.click(await screen.findByRole("button", { name: /whatsapp:5511999990000/ }));
    expect(await screen.findByText(/sessão do visitante no site terminou/)).toBeInTheDocument();
  });
});

describe("personLabel", () => {
  it("encurta o visitante do site e mostra o id que o site informou", () => {
    expect(personLabel("web:aaaa:v:4ec45722-a010-405a-8d0c-8ac65963c04d")).toBe(
      "Visitante 4ec45722",
    );
    expect(personLabel("web:aaaa:u:cliente:42")).toBe("cliente:42");
    expect(personLabel("whatsapp:5511999990000")).toBe("whatsapp:5511999990000");
  });
});
