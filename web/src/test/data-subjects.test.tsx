import { createHash } from "node:crypto";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { DataSubjectsPanel, RequestsTable } from "@/components/data-subjects-panel";
import {
  customPatternProblems,
  DEFAULT_GUARDRAILS,
  type Guardrails,
  GuardrailsEditor,
} from "@/components/guardrails-editor";

vi.mock("@/lib/api/client", () => ({
  default: { GET: vi.fn(), POST: vi.fn() },
}));

import client from "@/lib/api/client";

const ANA = "ana@cliente.com";

function subjectOf(letter: string, extra: object = {}) {
  return {
    subject: null as string | null,
    subject_hash: letter.repeat(64),
    pseudonym: `apagado:${letter.repeat(16)}`,
    status: "done",
    counts: null,
    error: null,
    finished_at: null,
    ...extra,
  };
}

const exportDone = {
  id: "11111111-1111-1111-1111-111111111111",
  kind: "export",
  subject: ANA,
  subject_hash: "a".repeat(64),
  status: "done",
  requested_by: "owner@automata.dev",
  source: "panel",
  counts: { sessions: 1, memories: 2 },
  error: null,
  expires_at: "2026-11-11T12:00:00Z",
  created_at: "2026-11-04T12:00:00Z",
  finished_at: "2026-11-04T12:00:01Z",
  subjects: [subjectOf("a", { subject: ANA })],
  retry_of_id: null,
  retried_by_id: null,
  can_retry: false,
  receipt_sha256: null as string | null,
};
const eraseDone = {
  ...exportDone,
  id: "22222222-2222-2222-2222-222222222222",
  kind: "erase",
  subject: null,
  subject_hash: "b".repeat(64),
  subjects: [subjectOf("b")],
  expires_at: null,
};

function wrapper({ children }: { children: React.ReactNode }) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={qc}>{children}</QueryClientProvider>;
}

/** Lista de pedidos vazia, consulta com `subjects` e pedido aceito. */
function mockInventory(
  subjects: { user_id: string; counts: Record<string, number>; total: number }[],
) {
  const total = subjects.reduce((sum, subject) => sum + subject.total, 0);
  vi.mocked(client.GET).mockResolvedValue({ data: [], error: undefined } as never);
  vi.mocked(client.POST).mockImplementation((async (path: string) =>
    path === "/api/v1/data-subjects/inventory"
      ? { data: { subjects, counts: {}, total }, error: undefined }
      : { data: eraseDone, error: undefined }) as never);
}

beforeEach(() => {
  vi.clearAllMocks();
});

describe("titulares", () => {
  it("consulta, mostra as contagens e só apaga com o id digitado", async () => {
    mockInventory([{ user_id: ANA, counts: { sessions: 2, memories: 1, traces: 0 }, total: 3 }]);
    const user = userEvent.setup();
    render(<DataSubjectsPanel />, { wrapper });

    await user.type(screen.getByLabelText("Id do titular"), ANA);
    await user.click(screen.getByRole("button", { name: "Consultar" }));
    expect(await screen.findByText("Conversas")).toBeInTheDocument();
    expect(screen.getByText("Memórias")).toBeInTheDocument();
    expect(screen.queryByText("Traces")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Apagar os dados" }));
    const apagar = screen.getByRole("button", { name: "Apagar definitivamente" });
    expect(apagar).toBeDisabled();
    const confirm = screen.getByLabelText(`Digite ${ANA} para confirmar`);
    await user.type(confirm, "ana");
    expect(apagar).toBeDisabled();
    await user.clear(confirm);
    await user.type(confirm, ANA);
    await user.click(apagar);
    await waitFor(() =>
      expect(client.POST).toHaveBeenCalledWith("/api/v1/data-subject-requests", {
        body: { kind: "erase", user_ids: [ANA], confirm: [ANA] },
      }),
    );
  });

  it("titular sem nada guardado não mostra as ações", async () => {
    mockInventory([{ user_id: "x", counts: { sessions: 0 }, total: 0 }]);
    const user = userEvent.setup();
    render(<DataSubjectsPanel />, { wrapper });
    await user.type(screen.getByLabelText("Id do titular"), "x");
    await user.click(screen.getByRole("button", { name: "Consultar" }));
    expect(await screen.findByText("Nada guardado para x.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Exportar os dados" })).not.toBeInTheDocument();
  });

  it("pedidos: download só na exportação pronta e exclusão só com o hash", () => {
    render(<RequestsTable requests={[exportDone, eraseDone] as never} />);
    const [, exportRow, eraseRow] = screen.getAllByRole("row");
    const link = within(exportRow!).getByRole("link", { name: "Baixar" });
    expect(link).toHaveAttribute(
      "href",
      `/api/api/v1/data-subject-requests/${exportDone.id}/download`,
    );
    expect(within(exportRow!).getByText(/3 linhas/)).toBeInTheDocument();
    expect(within(eraseRow!).getByText(`hash ${"b".repeat(12)}`)).toBeInTheDocument();
    expect(within(eraseRow!).queryByRole("link", { name: "Baixar" })).not.toBeInTheDocument();
    expect(within(eraseRow!).getByRole("link", { name: "Baixar comprovante" })).toHaveAttribute(
      "href",
      `/api/api/v1/data-subject-requests/${eraseDone.id}/receipt`,
    );
  });

  it("junta vários ids num pedido e só apaga com todos repetidos", async () => {
    const phone = "whatsapp:5511999990000";
    mockInventory([
      { user_id: ANA, counts: { sessions: 2 }, total: 2 },
      { user_id: phone, counts: { sessions: 0 }, total: 0 },
    ]);
    const user = userEvent.setup();
    render(<DataSubjectsPanel />, { wrapper });
    await user.type(screen.getByLabelText("Id do titular"), ANA);
    await user.click(screen.getByRole("button", { name: "Adicionar outro id" }));
    await user.type(screen.getByLabelText("Outro id da mesma pessoa (2)"), phone);
    await user.click(screen.getByRole("button", { name: "Consultar" }));
    // o id sem dado aparece: pode ter sido digitado errado
    expect(await screen.findByText(`Nada guardado para ${phone}.`)).toBeInTheDocument();
    expect(client.POST).toHaveBeenCalledWith("/api/v1/data-subjects/inventory", {
      body: { user_ids: [ANA, phone] },
    });

    await user.click(screen.getByRole("button", { name: "Apagar os dados" }));
    const erase = screen.getByRole("button", { name: "Apagar definitivamente" });
    const confirm = screen.getByLabelText("Digite os 2 ids, um por linha, para confirmar");
    await user.type(confirm, ANA);
    expect(erase).toBeDisabled();
    await user.type(confirm, `{enter}${phone}`);
    await user.click(erase);
    await waitFor(() =>
      expect(client.POST).toHaveBeenCalledWith("/api/v1/data-subject-requests", {
        body: { kind: "erase", user_ids: [ANA, phone], confirm: [ANA, phone] },
      }),
    );
  });

  it("mostra o id inválido que a API aponta", async () => {
    const detail = "Id inválido: id 1 ('whatsapp:x') use só dígitos";
    vi.mocked(client.GET).mockResolvedValue({ data: [], error: undefined } as never);
    vi.mocked(client.POST).mockResolvedValue({ data: undefined, error: { detail } } as never);
    const user = userEvent.setup();
    render(<DataSubjectsPanel />, { wrapper });
    await user.type(screen.getByLabelText("Id do titular"), "whatsapp:x");
    await user.click(screen.getByRole("button", { name: "Consultar" }));
    expect(await screen.findByText(detail)).toBeInTheDocument();
  });

  it("falha parcial aparece por id e refaz num clique", async () => {
    const failed = {
      ...eraseDone,
      status: "failed",
      error: "1 de 2 ids não foram apagados.",
      can_retry: true,
      subjects: [subjectOf("b"), subjectOf("c", { status: "failed" })],
    };
    const retry = vi.fn().mockResolvedValue(undefined);
    const user = userEvent.setup();
    render(<RequestsTable requests={[failed]} retry={retry} />, { wrapper });
    expect(screen.getByText("· pronto")).toBeInTheDocument();
    expect(screen.getByText("· falhou")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Baixar comprovante" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Refazer" }));
    await waitFor(() => expect(retry).toHaveBeenCalledWith(failed.id, []));
  });

  it("só pede o id ao refazer quando a instância não o tem mais", async () => {
    const expired = { ...exportDone, status: "expired", can_retry: true };
    vi.mocked(client.GET).mockResolvedValue({ data: [expired], error: undefined } as never);
    vi.mocked(client.POST)
      .mockResolvedValueOnce({
        data: undefined,
        error: { detail: "Informe o id para refazer" },
        response: { status: 422 },
      } as never)
      .mockResolvedValueOnce({ data: exportDone, error: undefined } as never);
    const user = userEvent.setup();
    render(<DataSubjectsPanel />, { wrapper });
    await user.click(await screen.findByRole("button", { name: "Refazer" }));
    expect(await screen.findByText("Informe o id para refazer")).toBeInTheDocument();
    await user.type(screen.getByLabelText("Id do titular, um por linha"), ANA);
    await user.click(screen.getByRole("button", { name: "Refazer" }));
    await waitFor(() =>
      expect(client.POST).toHaveBeenLastCalledWith(
        "/api/v1/data-subject-requests/{request_id}/retry",
        { params: { path: { request_id: expired.id } }, body: { user_ids: [ANA] } },
      ),
    );
  });

  it("confere o comprovante recebido com o hash do pedido", async () => {
    // sha256 de "comprovante"
    const digest = createHash("sha256").update("comprovante").digest("hex");
    render(<RequestsTable requests={[{ ...eraseDone, receipt_sha256: digest }]} />, { wrapper });
    const user = userEvent.setup();
    await user.click(screen.getByText("Conferir arquivo"));
    const input = screen.getByLabelText("Escolha o comprovante recebido");
    await user.upload(input, new File(["comprovante"], "a.html", { type: "text/html" }));
    expect(await screen.findByText(/igual ao comprovante emitido/)).toBeInTheDocument();
    await user.upload(input, new File(["alterado"], "b.html", { type: "text/html" }));
    expect(await screen.findByText(/diferente do comprovante/)).toBeInTheDocument();
  });
});

describe("padrões próprios na máscara", () => {
  it("adiciona padrão e manda no payload", async () => {
    let last: Guardrails = DEFAULT_GUARDRAILS;
    function Harness() {
      const [value, setValue] = useState<Guardrails>(DEFAULT_GUARDRAILS);
      return (
        <GuardrailsEditor
          value={value}
          onChange={(v) => {
            last = v;
            setValue(v);
          }}
        />
      );
    }
    const user = userEvent.setup();
    render(<Harness />, { wrapper });
    await user.click(screen.getByRole("button", { name: "Adicionar padrão" }));
    const group = screen.getByRole("group", { name: "Padrão 1" });
    await user.type(within(group).getByLabelText("Rótulo"), "matrícula");
    await user.type(within(group).getByLabelText("Prefixo"), "MAT");
    expect(last.pii?.custom).toEqual([
      { label: "matrícula", prefix: "MAT", min_digits: 6, max_digits: 10 },
    ]);
    await user.click(within(group).getByRole("button", { name: "Remover o padrão 1" }));
    expect(last.pii?.custom).toEqual([]);
  });

  it("aponta os mesmos problemas que a API recusa", () => {
    expect(
      customPatternProblems([{ label: "matrícula", prefix: "MAT", min_digits: 6, max_digits: 8 }]),
    ).toEqual([]);
    const problems = customPatternProblems([
      { label: "", prefix: "MAT(", min_digits: 9, max_digits: 8 },
      { label: "a", prefix: "", min_digits: 3, max_digits: 8 },
      { label: "A", prefix: "", min_digits: 6, max_digits: 8 },
    ]);
    expect(problems).toEqual([
      "Padrão 1: o rótulo precisa de 1 a 30 letras, dígitos ou espaços.",
      "Padrão 1: o prefixo aceita até 10 letras, dígitos ou hífen.",
      "Padrão 1: o mínimo de dígitos passa do máximo.",
      "Padrão 2: os dígitos vão de 4 a 20.",
      "Padrão 3: rótulo repetido.",
    ]);
  });
});
