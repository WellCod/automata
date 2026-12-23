import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import InvitePage from "@/app/convite/page";
import MySessionsPage from "@/app/minhas-sessoes/page";
import UsersPage from "@/app/usuarios/page";
import { auditLabel } from "@/lib/audit-labels";

const router = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => router }));
vi.mock("@/lib/api/client", () => ({
  default: { GET: vi.fn(), POST: vi.fn(), PATCH: vi.fn(), DELETE: vi.fn() },
}));

import client from "@/lib/api/client";

const session = (over: Record<string, unknown>) => ({
  id: "s1",
  started_at: "2026-12-22T12:00:00Z",
  last_used_at: "2026-12-22T13:00:00Z",
  browser: "Chrome no Windows",
  ip: "203.0.113.0/24",
  current: false,
  ...over,
});
const invite = (over: Record<string, unknown> = {}) => ({
  id: "i1",
  email: "nova@exemplo.com",
  role: "editor",
  created_at: "2026-12-22T12:00:00Z",
  expires_at: "2099-12-25T12:00:00Z",
  expired: false,
  ...over,
});
const ok = (data: unknown) => ({ data, error: undefined, response: { ok: true, status: 200 } });

function mockGet(routes: Record<string, unknown>) {
  vi.mocked(client.GET).mockImplementation(async (path: string) => ok(routes[path] ?? []) as never);
}

const me = { id: "u1", email: "dono@exemplo.com", role: "owner", scopes: ["agent_os:admin"] };
const user = (over: Record<string, unknown>) => ({
  id: "u2",
  email: "ana@exemplo.com",
  role: "editor",
  is_active: true,
  created_at: "2026-12-01T12:00:00Z",
  last_login_at: null,
  sso: false,
  ...over,
});

function show(page: React.ReactNode) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={queryClient}>{page}</QueryClientProvider>);
}

beforeEach(() => {
  vi.clearAllMocks();
  window.location.hash = "";
});

describe("Minhas sessões", () => {
  it("marca a atual e encerra as outras", async () => {
    mockGet({
      "/api/v1/me/sessions": [session({ current: true }), session({ id: "s2", browser: null })],
    });
    vi.mocked(client.DELETE).mockResolvedValue(ok({ ended: 1 }) as never);
    show(<MySessionsPage />);

    const [current, other] = await screen.findAllByRole("listitem");
    expect(within(current).getByText("Esta sessão")).toBeInTheDocument();
    expect(within(current).queryByRole("button")).toBeNull();
    expect(within(other).getByText("Navegador desconhecido")).toBeInTheDocument();
    await userEvent.click(within(other).getByRole("button", { name: /encerrar/i }));
    expect(client.DELETE).toHaveBeenCalledWith("/api/v1/me/sessions/{session_id}", {
      params: { path: { session_id: "s2" } },
    });
    await userEvent.click(screen.getByRole("button", { name: "Encerrar todas as outras" }));
    expect(client.DELETE).toHaveBeenLastCalledWith("/api/v1/me/sessions");
  });

  it("sem outra sessão não oferece encerrar", async () => {
    mockGet({ "/api/v1/me/sessions": [session({ current: true })] });
    show(<MySessionsPage />);
    await screen.findByText("Esta sessão");
    expect(screen.queryByRole("button", { name: "Encerrar todas as outras" })).toBeNull();
  });
});

describe("Usuários", () => {
  it("owner vê e encerra as sessões de uma conta", async () => {
    mockGet({
      "/api/v1/me": me,
      "/api/v1/users": [user({})],
      "/api/v1/users/{user_id}/sessions": [session({})],
    });
    vi.mocked(client.DELETE).mockResolvedValue(ok({ ended: 1 }) as never);
    show(<UsersPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Sessões" }));
    await screen.findByText("Chrome no Windows");
    await userEvent.click(screen.getByRole("button", { name: "Encerrar todas" }));
    expect(client.DELETE).toHaveBeenCalledWith("/api/v1/users/{user_id}/sessions", {
      params: { path: { user_id: "u2" } },
    });
  });

  it("convite sem SMTP mostra o link uma vez, com o endereço do painel", async () => {
    mockGet({ "/api/v1/me": me, "/api/v1/users": [], "/api/v1/users/invites": [] });
    vi.mocked(client.POST).mockResolvedValue(
      ok({ ...invite(), email_sent: false, link: "/convite#token=segredo" }) as never,
    );
    show(<UsersPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Convidar" }));
    const form = screen.getByRole("form", { name: "Convidar usuário" });
    await userEvent.type(within(form).getByLabelText("E-mail"), "nova@exemplo.com");
    await userEvent.selectOptions(within(form).getByLabelText("Papel"), "viewer");
    await userEvent.click(within(form).getByRole("button", { name: "Criar convite" }));

    expect(client.POST).toHaveBeenCalledWith("/api/v1/users/invites", {
      body: { email: "nova@exemplo.com", role: "viewer" },
    });
    const link = await screen.findByLabelText<HTMLInputElement>("Link do convite");
    expect(link.value).toBe(`${window.location.origin}/convite#token=segredo`);
  });

  it("convite enviado por e-mail não mostra link", async () => {
    mockGet({ "/api/v1/me": me, "/api/v1/users": [], "/api/v1/users/invites": [invite()] });
    vi.mocked(client.POST).mockResolvedValue(
      ok({ ...invite(), email_sent: true, link: null }) as never,
    );
    show(<UsersPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Reenviar" }));
    expect(client.POST).toHaveBeenCalledWith("/api/v1/users/invites/{invite_id}/resend", {
      params: { path: { invite_id: "i1" } },
    });
    await waitFor(() => expect(client.GET).toHaveBeenCalledWith("/api/v1/users/invites"));
    expect(screen.queryByLabelText("Link do convite")).toBeNull();
  });

  it("lista o vencido e cancela", async () => {
    mockGet({
      "/api/v1/me": me,
      "/api/v1/users": [],
      "/api/v1/users/invites": [invite({ expired: true })],
    });
    vi.mocked(client.DELETE).mockResolvedValue(ok(undefined) as never);
    show(<UsersPage />);
    expect(await screen.findByText("Vencido")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Cancelar convite" }));
    expect(client.DELETE).toHaveBeenCalledWith("/api/v1/users/invites/{invite_id}", {
      params: { path: { invite_id: "i1" } },
    });
  });
});

describe("página do convite", () => {
  it("manda o segredo do fragmento no corpo e some com ele da URL", async () => {
    window.location.hash = "#token=segredo-do-link";
    const typedByPerson = "MinhaSenha98765";
    const fetchMock = vi.fn().mockResolvedValue(new Response("{}", { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    show(<InvitePage />);
    await userEvent.type(await screen.findByLabelText("Nova senha"), typedByPerson);
    await userEvent.type(screen.getByLabelText("Repita a nova senha"), typedByPerson);
    await userEvent.click(screen.getByRole("button", { name: "Criar conta" }));
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/auth/invite");
    expect(JSON.parse(init.body)).toEqual({
      token: "segredo-do-link",
      new_password: typedByPerson,
    });
    // replace: a página com o segredo não fica no histórico
    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/"));
    vi.unstubAllGlobals();
  });

  it("link sem segredo explica o que fazer", async () => {
    show(<InvitePage />);
    expect(await screen.findByText(/link incompleto/i)).toBeInTheDocument();
    expect(screen.queryByLabelText("Nova senha")).toBeNull();
  });
});

it("trilha mostra convite e sessões em português", () => {
  expect(auditLabel("POST /api/v1/users/invites")).toBe("Convidou usuário");
  expect(auditLabel("POST /api/v1/auth/invite/accept")).toBe("Aceitou convite");
  expect(auditLabel("DELETE /api/v1/users/{user_id}/sessions/{session_id}")).toBe(
    "Encerrou sessão de usuário",
  );
  expect(auditLabel("DELETE /api/v1/me/sessions")).toBe("Encerrou a própria sessão");
});
