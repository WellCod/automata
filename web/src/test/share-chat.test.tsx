import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { metadata } from "@/app/teste/[id]/page";
import { ShareChat } from "@/components/share-chat";

const LINK = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa";
const conversation = {
  title: "Assistente de atendimento",
  code: `share:${LINK}:bbbb`,
  expires_at: "2030-01-10T12:00:00Z",
  messages_left: 2,
  turns: [] as unknown[],
};
type Answer = { status: number; body?: unknown };
let answers: Record<string, Answer[]>;
const calls: { path: string; method: string; body: unknown }[] = [];

const refusal = (status: number, code: string, message: string): Answer => ({
  status,
  body: { detail: { code, message } },
});
const OPEN_AGAIN = refusal(401, "open_again", "Abra o link de novo.");

function show() {
  const queryClient = new QueryClient();
  return render(
    <QueryClientProvider client={queryClient}>
      <ShareChat linkId={LINK} />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  calls.length = 0;
  answers = {};
  window.location.hash = "#segredo-do-link";
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit) => {
      const path = url.replace(`/api/share/${LINK}/`, "");
      calls.push({
        path,
        method: init.method!,
        body: init.body ? JSON.parse(init.body as string) : undefined,
      });
      const { status, body } = answers[path].shift()!;
      return status === 204 ? new Response(null, { status }) : Response.json(body, { status });
    }),
  );
});
afterEach(() => {
  vi.unstubAllGlobals();
  window.location.hash = "";
});

describe("página do link de teste", () => {
  it("fica fora dos buscadores", () => {
    expect(metadata.robots).toEqual({ index: false, follow: false });
  });

  it("avisa, pede a senha, conversa e recebe o comentário", async () => {
    const user = userEvent.setup();
    answers = {
      conversation: [OPEN_AGAIN],
      open: [
        refusal(401, "password_required", "Este link pede uma senha."),
        refusal(401, "wrong_password", "Senha incorreta."),
        { status: 200, body: conversation },
      ],
      messages: [
        { status: 200, body: { run_id: "r1", status: "answered", text: "O prazo é de 30 dias." } },
      ],
      "messages/r1/feedback": [{ status: 204 }],
    };
    show();
    expect(screen.getByRole("complementary", { name: "Aviso de teste" })).toHaveTextContent(
      "serão lidos por quem enviou o link",
    );
    await user.click(await screen.findByRole("button", { name: "Começar a conversa" }));
    await user.type(await screen.findByLabelText("Senha do link"), "errada");
    await user.click(screen.getByRole("button", { name: "Começar a conversa" }));
    expect(await screen.findByText("Senha incorreta.")).toBeInTheDocument();
    await user.type(screen.getByLabelText("Senha do link"), "-certa");
    await user.click(screen.getByRole("button", { name: "Começar a conversa" }));

    expect(
      await screen.findByRole("heading", { name: "Assistente de atendimento" }),
    ).toBeInTheDocument();
    expect(screen.getByText(conversation.code)).toBeInTheDocument();
    await user.type(screen.getByLabelText("Mensagem"), "Qual o prazo?{Enter}");
    expect(await screen.findByText("O prazo é de 30 dias.")).toBeInTheDocument();
    expect(screen.getByText(/Resta 1 mensagem/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Resposta ruim" }));
    await user.selectOptions(screen.getByLabelText("O que faltou? (opcional)"), "incorrect");
    await user.type(screen.getByLabelText("Comentário (opcional)"), "São 15 dias");
    await user.click(screen.getByRole("button", { name: "Enviar comentário" }));
    expect(await screen.findByText("Comentário enviado")).toBeInTheDocument();

    expect(calls[1]).toEqual({
      path: "open",
      method: "POST",
      body: { secret: "segredo-do-link", password: null },
    });
    expect(calls.at(-1)).toEqual({
      path: "messages/r1/feedback",
      method: "PUT",
      body: { rating: "bad", reason: "incorrect", comment: "São 15 dias" },
    });
    // o segredo só viaja no corpo da abertura
    expect(calls.filter((made) => JSON.stringify(made).includes("segredo-do-link"))).toHaveLength(
      3,
    );
  });

  it("recarregada, mostra a conversa e para no limite", async () => {
    const turn = {
      run_id: "r1",
      status: "answered",
      text: "Oi!\n**Troca** aqui",
      message: "Olá",
      feedback: null,
    };
    answers = {
      conversation: [{ status: 200, body: { ...conversation, messages_left: 0, turns: [turn] } }],
    };
    show();
    expect((await screen.findByText("Troca")).tagName).toBe("STRONG");
    expect(screen.getByText(/O limite deste teste acabou/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Mensagem")).toBeNull();
    expect(screen.getByRole("button", { name: "Boa resposta" })).toBeInTheDocument();
  });

  it("link revogado no meio da conversa tira a conversa da tela", async () => {
    const unavailable = refusal(404, "unavailable", "Este link não está disponível.");
    const turn = { run_id: "r1", status: "answered", text: "Oi!", message: "Olá", feedback: null };
    answers = {
      conversation: [{ status: 200, body: { ...conversation, turns: [turn] } }, unavailable],
      messages: [unavailable],
    };
    show();
    await userEvent.type(await screen.findByLabelText("Mensagem"), "Oi{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent("Este link não está disponível.");
    await waitFor(() => expect(screen.queryByText("Oi!")).toBeNull());
    expect(screen.queryByLabelText("Mensagem")).toBeNull();
  });

  it("falha ao enviar mantém o texto para tentar de novo", async () => {
    answers = {
      conversation: [{ status: 200, body: conversation }],
      messages: [refusal(409, "busy", "Aguarde a resposta anterior.")],
    };
    show();
    await userEvent.type(await screen.findByLabelText("Mensagem"), "Oi{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent("Aguarde a resposta anterior.");
    expect(screen.getByLabelText("Mensagem")).toHaveValue("Oi");
  });

  it("endereço sem o segredo explica o que falta", async () => {
    window.location.hash = "";
    answers = { conversation: [OPEN_AGAIN] };
    show();
    expect(await screen.findByText(/Link incompleto/)).toBeInTheDocument();
    expect(calls).toHaveLength(1);
  });
});
