import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import WorkflowEditPage from "@/app/workflows/[id]/page";
import { AppShell } from "@/components/layout/app-shell";
import { NewAgentDialog } from "@/components/new-agent-dialog";
import { fetchWithSession } from "@/lib/session";

const CONFIG_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa";

vi.mock("next/navigation", () => ({
  useParams: () => ({ id: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa" }),
  usePathname: () => "/workflows/aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
  useRouter: () => ({ push: vi.fn(), refresh: vi.fn() }),
}));
// o client de verdade, com endereço absoluto: o Request do Node não aceita caminho relativo
vi.mock("@/lib/api/client", async () => {
  const { default: createClient } = await import("openapi-fetch");
  const { fetchWithSession: sessionFetch } = await import("@/lib/session");
  return { default: createClient({ baseUrl: "http://localhost/api", fetch: sessionFetch }) };
});

const ana = { id: "u1", email: "ana@exemplo.com", role: "owner", scopes: ["agent_os:admin"] };
const step = { type: "step", name: "triagem", agent_id: "a1", on_error: "stop", max_retries: 0 };
const config = {
  id: CONFIG_ID,
  name: "Triagem",
  description: "Encaminha pedidos",
  current_version: null,
  draft_version: null,
  payload: { schema_version: 2, metadata: {}, workflow: { steps: [step], history_runs: 0 } },
};

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });

describe("sessão vencida no meio do uso", () => {
  // quem a sessão do navegador representa; null = cookie vencido
  let session: typeof ana | null;
  let loginResult: { account: typeof ana; must_change_password?: boolean };
  let ssoEnabled: boolean;
  let saved: { name: string }[];

  beforeEach(() => {
    session = ana;
    loginResult = { account: ana };
    ssoEnabled = false;
    saved = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const isRequest = input instanceof Request;
        const path = new URL(isRequest ? input.url : String(input), "http://localhost").pathname;
        const method = isRequest ? input.method : (init?.method ?? "GET");
        if (path === "/api/auth/instance")
          return json({ app_name: "Painel", app_logo: null, brl_per_usd: null });
        if (path === "/api/health") return json({});
        if (path === "/api/auth/oidc")
          return json({ enabled: ssoEnabled, label: "Entra ID", password_login: true });
        if (path === "/api/auth/login") {
          session = loginResult.account;
          return json({ must_change_password: loginResult.must_change_password ?? false });
        }
        if (!session) return new Response("Sessão expirada", { status: 401 });
        if (path === "/api/api/v1/me") return json(session);
        if (path === `/api/api/v1/configs/${CONFIG_ID}`) return json(config);
        if (path === `/api/api/v1/configs/${CONFIG_ID}/draft` && method === "PUT") {
          saved.push(await (input as Request).json());
          return json({});
        }
        if (path === "/api/api/v1/configs") return json({ items: [], total: 0 });
        return json([]);
      }),
    );
  });
  afterEach(() => vi.unstubAllGlobals());

  function renderPanel(content: React.ReactNode) {
    render(
      <QueryClientProvider
        client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
      >
        <AppShell>{content}</AppShell>
      </QueryClientProvider>,
    );
  }

  /** Edita o nome, vence a sessão e tenta salvar; devolve o diálogo de login. */
  async function saveWithExpiredSession() {
    renderPanel(<WorkflowEditPage />);
    await userEvent.type(await screen.findByDisplayValue("Triagem"), " nova");
    await screen.findByTitle(/ana@exemplo.com/);
    session = null;
    await userEvent.click(screen.getByRole("button", { name: "Salvar rascunho" }));
    return screen.findByRole("dialog", { name: "Sua sessão terminou" });
  }

  async function login(dialog: HTMLElement) {
    await userEvent.type(within(dialog).getByLabelText("Senha"), "senha-de-teste");
    await userEvent.click(within(dialog).getByRole("button", { name: "Entrar" }));
  }

  it("pede o login por cima do editor e conclui o salvamento depois dele", async () => {
    const dialog = await saveWithExpiredSession();
    expect(screen.getByDisplayValue("Triagem nova")).toBeInTheDocument();
    expect(saved).toEqual([]);
    expect(within(dialog).getByLabelText("Email")).toHaveValue("ana@exemplo.com");

    await login(dialog);
    await waitFor(() => expect(saved).toHaveLength(1));
    expect(saved[0].name).toBe("Triagem nova");
    await waitFor(() => expect(screen.queryByText("Sua sessão terminou")).not.toBeInTheDocument());
  });

  it("não refaz a chamada pendente com a conta de outra pessoa", async () => {
    loginResult = { account: { ...ana, id: "u2", email: "bia@exemplo.com" } };
    const dialog = await saveWithExpiredSession();
    await login(dialog);
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("bia@exemplo.com");
    expect(saved).toEqual([]);

    loginResult = { account: ana };
    await login(dialog);
    await waitFor(() => expect(saved).toHaveLength(1));
  });

  it("senha provisória manda trocar em outra aba e continua depois da troca", async () => {
    loginResult = { account: { ...ana, scopes: [] }, must_change_password: true };
    const dialog = await saveWithExpiredSession();
    await login(dialog);
    const link = await within(dialog).findByRole("link", { name: /troque a senha/i });
    expect(link).toHaveAttribute("href", "/trocar-senha?obrigatoria=1");
    expect(link).toHaveAttribute("target", "_blank");
    window.dispatchEvent(new Event("focus"));
    expect(saved).toEqual([]);

    session = ana; // trocou a senha na outra aba
    window.dispatchEvent(new Event("focus"));
    await waitFor(() => expect(saved).toHaveLength(1));
  });

  it("chamada nova também espera enquanto a sessão é de outra conta", async () => {
    const bia = { ...ana, id: "u2", email: "bia@exemplo.com" };
    loginResult = { account: bia };
    const dialog = await saveWithExpiredSession();
    await login(dialog);
    await within(dialog).findByRole("alert");

    // uma consulta periódica da tela da Ana: com o cookie da Bia, traria os dados dela
    const accountsServed: (string | undefined)[] = [];
    const answered = fetchWithSession("/api/api/v1/me").then(async (response) => {
      accountsServed.push(((await response.json()) as typeof ana).email);
    });
    await act(() => new Promise((resolve) => setTimeout(resolve, 50)));
    expect(accountsServed).toEqual([]);

    loginResult = { account: ana };
    await login(dialog);
    await answered;
    expect(accountsServed).toEqual(["ana@exemplo.com"]);
  });

  it("outra conta com senha provisória ainda deixa a anterior entrar de novo", async () => {
    const bia = { ...ana, id: "u2", email: "bia@exemplo.com" };
    loginResult = { account: { ...bia, scopes: [] }, must_change_password: true };
    const dialog = await saveWithExpiredSession();
    await login(dialog);
    await within(dialog).findByRole("link", { name: /troque a senha/i });

    session = bia; // trocou a senha na outra aba
    window.dispatchEvent(new Event("focus"));
    expect(await within(dialog).findByText(/você entrou como bia@exemplo.com/i)).toBeVisible();
    loginResult = { account: ana };
    await login(dialog);
    await waitFor(() => expect(saved).toHaveLength(1));
  });

  it("o provedor abre em outra aba e a volta fecha o diálogo", async () => {
    ssoEnabled = true;
    const dialog = await saveWithExpiredSession();
    const link = await within(dialog).findByRole("link", { name: "Entrar com Entra ID" });
    expect(link).toHaveAttribute("target", "_blank");

    session = ana; // entrou pelo provedor na outra aba
    window.dispatchEvent(new Event("focus"));
    await waitFor(() => expect(saved).toHaveLength(1));
  });

  it("não fecha outro diálogo que estava com texto", async () => {
    renderPanel(<NewAgentDialog />);
    await screen.findByTitle(/ana@exemplo.com/);
    await userEvent.click(screen.getByRole("button", { name: "Novo agente" }));
    await userEvent.type(await screen.findByLabelText(/^Nome/), "Cobrança");
    session = null;
    void fetchWithSession("/api/api/v1/approvals");
    const dialog = await screen.findByRole("dialog", { name: "Sua sessão terminou" });
    // com o foco fora do login (a tela mal abriu), o Esc chegaria ao diálogo de baixo
    act(() => (document.activeElement as HTMLElement | null)?.blur());
    await userEvent.keyboard("{Escape}");
    await userEvent.click(document.querySelector("[data-session-backdrop]")!);
    expect(screen.getByLabelText(/^Nome/)).toHaveValue("Cobrança");
    await login(dialog);
    await waitFor(() => expect(screen.queryByText("Sua sessão terminou")).not.toBeInTheDocument());
    expect(screen.getByLabelText(/^Nome/)).toHaveValue("Cobrança");
  });

  it("sem diálogo na tela o 401 volta para quem chamou", async () => {
    session = null;
    expect((await fetchWithSession("/api/api/v1/approvals")).status).toBe(401);
  });

  it("interromper a chamada que espera o login não a deixa pendurada", async () => {
    renderPanel(null);
    session = null;
    const controller = new AbortController();
    const waiting = fetchWithSession("/api/agents/a1/runs", { signal: controller.signal });
    const outcome = expect(waiting).rejects.toThrow();
    await screen.findByRole("dialog", { name: "Sua sessão terminou" });
    controller.abort();
    await outcome;
  });
});
