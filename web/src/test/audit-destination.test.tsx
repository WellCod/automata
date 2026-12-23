import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AuditDestination } from "@/components/audit-destination";
import { auditLabel } from "@/lib/audit-labels";

vi.mock("@/lib/api/client", () => ({
  default: { GET: vi.fn(), PUT: vi.fn(), PATCH: vi.fn(), POST: vi.fn(), DELETE: vi.fn() },
}));

import client from "@/lib/api/client";

const PATH = "/api/v1/audit/destination";

function wrapper({ children }: { children: React.ReactNode }) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>;
}

const destination = {
  host: "siem.exemplo.com",
  enabled: true,
  start: "now",
  start_from: "2026-12-20T12:00:00Z",
  last_sent_at: "2026-12-22T12:00:00Z",
  last_sent_seq: 40,
  pending_events: 1200,
  oldest_pending_at: "2026-12-22T12:05:00Z",
  failures: 2,
  last_error: "HTTP 503",
  last_error_at: "2026-12-22T12:06:00Z",
  next_attempt_at: "2026-12-22T12:08:00Z",
  lost_events: 0,
  lost_at: null,
};

function mockDestination(data: unknown) {
  vi.mocked(client.GET).mockResolvedValue({ data } as never);
}

beforeEach(() => vi.clearAllMocks());

describe("envio contínuo da trilha", () => {
  it("exige escolher o começo e mostra o segredo uma vez", async () => {
    mockDestination(null);
    vi.mocked(client.PUT).mockResolvedValue({
      data: { ...destination, secret: "segredo-novo" },
    } as never);
    const user = userEvent.setup();
    render(<AuditDestination />, { wrapper });
    await user.type(await screen.findByLabelText("URL do destino"), "https://siem.exemplo.com/a");
    const submit = screen.getByRole("button", { name: "Ligar envio" });
    // nenhuma das duas vem marcada: a escolha é de quem liga
    expect(submit).toBeDisabled();
    await user.click(screen.getByRole("radio", { name: /Desde o início/ }));
    await user.click(submit);
    expect(client.PUT).toHaveBeenCalledWith(PATH, {
      body: { url: "https://siem.exemplo.com/a", start: "beginning" },
    });
    const dialog = await screen.findByRole("alertdialog", { name: "Segredo do destino" });
    expect(dialog).toHaveTextContent("segredo-novo");
    await user.click(within(dialog).getByRole("button", { name: "Já guardei" }));
    expect(screen.queryByText("segredo-novo")).not.toBeInTheDocument();
  });

  it("mostra atraso e última falha, pausa e testa", async () => {
    mockDestination(destination);
    vi.mocked(client.PATCH).mockResolvedValue({ data: destination } as never);
    vi.mocked(client.POST).mockResolvedValue({
      data: { status: "HTTP 401", delivered: false },
    } as never);
    const user = userEvent.setup();
    render(<AuditDestination />, { wrapper });
    expect(await screen.findByText(/1\.200 eventos, o mais antigo de/)).toBeInTheDocument();
    expect(screen.getByText(/A última tentativa falhou: HTTP 503/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Pausar" }));
    expect(client.PATCH).toHaveBeenCalledWith(PATH, { body: { enabled: false } });
    await user.click(screen.getByRole("button", { name: "Enviar teste" }));
    expect(await screen.findByText("Teste: HTTP 401")).toBeInTheDocument();
    expect(client.POST).toHaveBeenCalledWith(`${PATH}/test`);
  });

  it("trocar a URL continua de onde parou, e remover pede confirmação", async () => {
    mockDestination(destination);
    vi.mocked(client.PUT).mockResolvedValue({ data: { ...destination, secret: "s" } } as never);
    vi.mocked(client.DELETE).mockResolvedValue({} as never);
    const user = userEvent.setup();
    render(<AuditDestination />, { wrapper });
    await user.type(await screen.findByLabelText("Trocar a URL"), "https://novo.exemplo.com/a");
    expect(screen.queryByRole("radio")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Trocar URL" }));
    expect(client.PUT).toHaveBeenCalledWith(PATH, {
      body: { url: "https://novo.exemplo.com/a", start: null },
    });
    await user.click(screen.getByRole("button", { name: "Remover destino" }));
    expect(client.DELETE).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Confirmar remoção" }));
    await waitFor(() => expect(client.DELETE).toHaveBeenCalledWith(PATH));
  });

  it("avisa do que a retenção apagou sem envio", async () => {
    mockDestination({ ...destination, enabled: false, lost_events: 3, last_error: null });
    render(<AuditDestination />, { wrapper });
    expect(await screen.findByText(/sem o destino receber: 3/)).toBeInTheDocument();
    expect(screen.getByText(/A retenção espera por eles até 30 dias/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Retomar" })).toBeInTheDocument();
  });
});

it("trilha nomeia as ações do destino", () => {
  expect(auditLabel(`PUT ${PATH}`)).toBe("Mudou destino da trilha");
  expect(auditLabel(`PATCH ${PATH}`)).toBe("Pausou ou retomou o envio da trilha");
  expect(auditLabel(`POST ${PATH}/test`)).toBe("Testou destino da trilha");
  expect(auditLabel(`DELETE ${PATH}`)).toBe("Removeu destino da trilha");
});
