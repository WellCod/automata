import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import ConversationsPage from "@/app/conversas/page";
import OperationsPage from "@/app/operacao/page";
import TeamsPage from "@/app/times/page";
import WorkflowsPage from "@/app/workflows/page";
import { type DataSubjectRequest, RequestsTable } from "@/components/data-subjects-panel";
import { RunsPanel } from "@/components/runs-panel";
import { TeamMembersPicker } from "@/components/team-members-picker";

vi.mock("@/lib/api/client", () => ({ default: { GET: vi.fn(), POST: vi.fn() } }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));

import client from "@/lib/api/client";

function wrap(ui: React.ReactNode) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={queryClient}>{ui}</QueryClientProvider>);
}

const many = <T,>(count: number, build: (index: number) => T) =>
  Array.from({ length: count }, (_, index) => build(index));

type ConfigsQuery = {
  params?: { query?: { page?: number; page_size?: number; archived?: boolean } };
};

beforeEach(() => vi.resetAllMocks());

describe("listas com mais itens que uma página da API", () => {
  beforeEach(() => {
    const configs = many(130, (index) => ({
      id: `c${index}`,
      name: `Item ${index}`,
      description: "",
      current_version: null,
      draft_version: null,
    }));
    vi.mocked(client.GET).mockImplementation((async (path: string, options?: ConfigsQuery) => {
      if (path !== "/api/v1/configs") return { data: [] };
      const { page = 1, page_size = 20, archived } = options?.params?.query ?? {};
      if (archived) return { data: { items: [], total: 0 } };
      const start = (page - 1) * page_size;
      return { data: { items: configs.slice(start, start + page_size), total: configs.length } };
    }) as never);
  });

  it.each([
    ["times", <TeamsPage key="t" />],
    ["workflows", <WorkflowsPage key="w" />],
    ["membros do time", <TeamMembersPicker key="m" value={[]} onChange={() => {}} />],
  ])("%s mostra todos", async (_name, page) => {
    wrap(page);
    expect(await screen.findByText("Item 0")).toBeInTheDocument();
    expect(screen.getByText("Item 129")).toBeInTheDocument();
  });
});

describe("listas que a API corta", () => {
  it("a fila de conversas pede o máximo e avisa quando ele é atingido", async () => {
    vi.mocked(client.GET).mockResolvedValue({
      data: many(200, (index) => ({
        id: `v${index}`,
        user_id: `cliente-${index}`,
        channel_name: "Loja",
        last_message: "oi",
        last_message_at: "2026-11-13T12:00:00Z",
      })),
    } as never);
    wrap(<ConversationsPage />);
    expect(await screen.findByText(/200 que esperam há mais tempo/)).toBeInTheDocument();
    expect(client.GET).toHaveBeenCalledWith("/api/v1/conversations", {
      params: { query: { status: "human", limit: 200 } },
    });
  });

  it("pedidos do titular avisam a partir de 100", () => {
    const requests = many(100, (index) => ({
      id: `p${index}`,
      kind: "export",
      status: "done",
      counts: {},
      subject_hash: "abcdefabcdef",
      subjects: [{ subject: null, subject_hash: "abcdefabcdef", status: "done" }],
      created_at: "2026-11-13T12:00:00Z",
    })) as unknown as DataSubjectRequest[];
    const { rerender } = render(<RequestsTable requests={requests.slice(0, 99)} />);
    expect(screen.queryByText(/100 pedidos mais recentes/)).not.toBeInTheDocument();
    rerender(<RequestsTable requests={requests} />);
    expect(screen.getByText(/100 pedidos mais recentes/)).toBeInTheDocument();
  });

  it("a caixa de entrada avisa que mostra só as 12 últimas falhas", async () => {
    vi.mocked(client.GET).mockImplementation((async (path: string) => ({
      response: { status: 200 },
      data: path.endsWith("failed-runs")
        ? many(12, (index) => ({
            id: `r${index}`,
            config_id: "c1",
            kind: "agent",
            name: "Cobrança",
            created_at: "2026-11-13T12:00:00Z",
          }))
        : [],
    })) as never);
    wrap(<OperationsPage />);
    expect(await screen.findByText(/12 falhas mais recentes/)).toBeInTheDocument();
  });
});

it.each([
  [1, "1 execução · atualiza a cada 5s"],
  [5, "5 execuções · atualiza a cada 5s"],
])("contagem de %i execuções", async (total, text) => {
  vi.mocked(client.GET).mockResolvedValue({
    data: {
      items: [{ id: "r1", status: "success", created_at: "2026-11-13T12:00:00Z" }],
      total,
    },
  } as never);
  wrap(<RunsPanel agentId="a1" />);
  expect(await screen.findByText(text)).toBeInTheDocument();
});
