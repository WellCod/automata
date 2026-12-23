import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

const access = vi.hoisted(() => ({ canWrite: true }));
vi.mock("@/lib/api/users", () => ({ useCan: () => access.canWrite }));
vi.mock("@/lib/api/client", () => ({
  default: { GET: vi.fn(), POST: vi.fn(), DELETE: vi.fn() },
}));

import { ShareLinks } from "@/components/share-links";
import client from "@/lib/api/client";
import { auditLabel } from "@/lib/audit-labels";

const versions = [
  { id: "v2", version_number: 2, status: "draft" },
  { id: "v1", version_number: 1, status: "published" },
];
const link = {
  id: "l1",
  title: "Teste do cliente",
  version_id: "v2",
  version_number: 2,
  status: "active",
  has_password: true,
  max_messages: 50,
  messages_used: 3,
  max_cost_usd: 1,
  spent_usd: 0.02,
  visitors: 1,
  comments: 1,
  accepted_tools: [],
  created_at: "2026-12-01T10:00:00Z",
  expires_at: "2026-12-08T10:00:00Z",
  revoked_at: null,
};
const turn = {
  id: "t1",
  run_id: "r1",
  visitor: "share:l1:p1",
  status: "success",
  message: "Qual o prazo?",
  answer: "30 dias",
  feedback: { rating: "bad", reason: "incorrect", comment: "São 15" },
  can_become_case: true,
  created_at: "2026-12-01T11:00:00Z",
};
let preview: { writes: string[]; removed: string[]; problem: string | null };
let links: unknown[];

function show(onMakeCase = vi.fn()) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={queryClient}>
      <ShareLinks
        configId="c1"
        versions={versions}
        suggestedVersionId="v2"
        onMakeCase={onMakeCase}
      />
    </QueryClientProvider>,
  );
  return onMakeCase;
}

beforeEach(() => {
  vi.clearAllMocks();
  access.canWrite = true;
  links = [];
  preview = { writes: [], removed: [], problem: null };
  vi.mocked(client.GET).mockImplementation((async (path: string) => {
    if (path.endsWith("/preview")) return { data: preview };
    if (path.endsWith("/turns")) return { data: { turns: [turn], next_before: null } };
    return { data: links };
  }) as never);
});

describe("links de teste do recurso", () => {
  it("viewer não vê nem consulta", () => {
    access.canWrite = false;
    show();
    expect(screen.queryByText("Links de teste")).toBeNull();
    expect(client.GET).not.toHaveBeenCalled();
  });

  it("pede o aceite das ferramentas que alteram dados e mostra o endereço uma vez", async () => {
    const user = userEvent.setup();
    preview = { writes: ["crm_cancelar"], removed: ["crm_estornar"], problem: null };
    vi.mocked(client.POST).mockResolvedValue({
      data: { ...link, link: "/teste/l1#segredo" },
    } as never);
    show();
    await user.click(screen.getByRole("button", { name: "Criar link de teste" }));
    await user.type(screen.getByLabelText("Título da página"), "Teste do cliente");
    expect(await screen.findByText("crm_cancelar")).toBeInTheDocument();
    expect(screen.getByText(/ficam fora do link: crm_estornar/)).toBeInTheDocument();
    const submit = screen.getByRole("button", { name: "Criar link" });
    expect(submit).toBeDisabled();

    // o aceite vale só para a versão em que foi dado
    const accept = () => screen.findByRole("checkbox", { name: /Confirmo que quem tiver o link/ });
    await user.click(await accept());
    await user.selectOptions(screen.getByLabelText("Versão"), "v1");
    expect(await accept()).not.toBeChecked();
    await user.click(await accept());
    await user.click(submit);

    expect(await screen.findByLabelText("Endereço de Teste do cliente")).toHaveValue(
      `${window.location.origin}/teste/l1#segredo`,
    );
    expect(vi.mocked(client.POST).mock.calls[0][1]).toMatchObject({
      body: {
        version_id: "v1",
        title: "Teste do cliente",
        expires_in_days: 7,
        max_messages: 50,
        max_cost_usd: 1,
        password: null,
        accepted_tools: ["crm_cancelar"],
      },
    });
    await user.click(screen.getByRole("button", { name: "Fechar" }));
    expect(screen.queryByLabelText(/Endereço de/)).toBeNull();
  });

  it("versão que não pode ter link explica o motivo", async () => {
    preview = { writes: [], removed: [], problem: "Workflow com revisão humana não tem link" };
    show();
    await userEvent.click(screen.getByRole("button", { name: "Criar link de teste" }));
    await userEvent.type(screen.getByLabelText("Título da página"), "Teste");
    expect(await screen.findByRole("alert")).toHaveTextContent("revisão humana");
    expect(screen.getByRole("button", { name: "Criar link" })).toBeDisabled();
  });

  it("lê o comentário, leva ao caso de teste e revoga com confirmação", async () => {
    const user = userEvent.setup();
    links = [link];
    vi.mocked(client.DELETE).mockResolvedValue({} as never);
    const onMakeCase = show();
    await user.click(await screen.findByRole("button", { name: "Ver conversas" }));
    const messages = await screen.findByRole("list", { name: "Mensagens" });
    expect(messages).toHaveTextContent("resposta ruim · Informação errada · São 15");
    await user.click(within(messages).getByRole("button", { name: "Virar caso de teste" }));
    expect(onMakeCase).toHaveBeenCalledWith("r1");

    await user.click(screen.getByRole("button", { name: "Revogar" }));
    expect(client.DELETE).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Revogar link" }));
    await waitFor(() => expect(client.DELETE).toHaveBeenCalledOnce());
  });

  it("a trilha tem nome para as ações", () => {
    const root = "/api/v1/configs/{config_id}/share-links";
    expect(auditLabel(`POST ${root}`)).toBe("Criou link de teste");
    expect(auditLabel(`DELETE ${root}/{link_id}`)).toBe("Revogou link de teste");
    expect(auditLabel(`GET ${root}/{link_id}/turns`)).toBe("Viu as conversas de um link de teste");
  });
});
