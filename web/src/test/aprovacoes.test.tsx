import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import ApprovalsPage from "@/app/aprovacoes/page";
import client from "@/lib/api/client";

vi.mock("@/lib/api/client", () => ({
  default: { GET: vi.fn(), POST: vi.fn() },
}));

const execution = {
  tool_call_id: "c1",
  tool_name: "crm_cancelar_assinatura",
  tool_args: { cliente_id: "7" },
};
const origin = {
  id: "req-1",
  member_agent_id: "membro-1",
  member_agent_name: "Cancelamentos",
  member_run_id: "run-membro",
};
const teamItem = {
  run_id: "run-1",
  agent_id: "time-1",
  agent_name: "Atendimento",
  kind: "team",
  session_id: "s-1",
  user_id: "ana",
  requested_by: "ana@exemplo.com",
  created_at: "2026-12-22T12:00:00Z",
  tools: [
    { ...execution, member_name: "Cancelamentos", tool_execution: execution, requirement: origin },
  ],
  steps: [],
};

function renderPage(items: object[]) {
  vi.mocked(client.GET).mockResolvedValue({ data: items } as never);
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={queryClient}>
      <ApprovalsPage />
    </QueryClientProvider>,
  );
}

describe("aprovação de ferramenta", () => {
  const fetchMock = vi.fn();
  beforeEach(() => vi.stubGlobal("fetch", fetchMock));
  afterEach(() => {
    vi.unstubAllGlobals();
    fetchMock.mockReset();
  });

  it("diz qual membro pediu e manda a decisão do time em requirements", async () => {
    fetchMock.mockResolvedValue(new Response("{}"));
    renderPage([teamItem]);
    expect(await screen.findByText(/pedida pelo membro Cancelamentos/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Aprovar" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalled());

    const [url, options] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/api/teams/time-1/runs/run-1/continue");
    const form = options.body as FormData;
    expect(form.get("tools")).toBeNull();
    expect(JSON.parse(form.get("requirements") as string)).toEqual([
      { ...origin, confirmation: true, tool_execution: { ...execution, confirmed: true } },
    ]);
  });
});
