import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import {
  DEFAULT_GUARDRAILS,
  type Guardrails,
  GuardrailsEditor,
  withDefaults,
} from "@/components/guardrails-editor";
// import no topo: carregar a página (com o Recharts) dentro do teste estourava os 5 s com a máquina cheia
import AnalyticsPage from "@/app/analytics/page";
import { RunsPanel } from "@/components/runs-panel";
import { TestPanel } from "@/components/test-panel";

vi.mock("@/lib/api/client", () => ({
  default: { GET: vi.fn() },
}));

import client from "@/lib/api/client";

function Harness({ onValue }: { onValue: (v: Guardrails) => void }) {
  const [value, setValue] = useState<Guardrails>(DEFAULT_GUARDRAILS);
  return (
    <GuardrailsEditor
      value={value}
      onChange={(v) => {
        setValue(v);
        onValue(v);
      }}
    />
  );
}

describe("GuardrailsEditor", () => {
  it("mostra as proteções obrigatórias quando há recursos externos", () => {
    render(<GuardrailsEditor value={DEFAULT_GUARDRAILS} onChange={() => {}} externalResources />);
    expect(screen.getByText(/Com bases ou servidores MCP vinculados/)).toBeVisible();
    const injection = screen.getByRole("checkbox", { name: /Bloquear tentativa de injeção/ });
    const screening = screen.getByRole("checkbox", { name: /Examinar o que as tools devolvem/ });
    expect(injection).toBeChecked();
    expect(injection).toBeDisabled();
    expect(screening).toBeChecked();
    expect(screening).toBeDisabled();
  });

  it("começa desligado e liga dados pessoais em modo bloquear só com CPF", async () => {
    const onValue = vi.fn();
    render(<Harness onValue={onValue} />);
    expect(screen.queryByRole("group", { name: "Tipos de dado na entrada" })).toBeNull();

    await userEvent.selectOptions(screen.getByLabelText("Dados pessoais na mensagem"), "block");
    const tipos = screen.getByRole("group", { name: "Tipos de dado na entrada" });
    for (const nome of ["CNPJ", "Cartão", "E-mail", "Telefone"]) {
      await userEvent.click(screen.getAllByRole("checkbox", { name: nome })[0]);
    }
    expect(tipos).toBeInTheDocument();
    expect(onValue).toHaveBeenLastCalledWith(
      expect.objectContaining({ pii: { mode: "block", types: ["cpf"], custom: [] } }),
    );
  });

  it("escolhe o que fazer quando a moderação não responde", async () => {
    const onValue = vi.fn();
    render(<Harness onValue={onValue} />);
    expect(screen.queryByLabelText(/Se a moderação falhar/)).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("checkbox", { name: /Moderação da OpenAI/ }));
    await userEvent.selectOptions(screen.getByLabelText(/Se a moderação falhar/), "block");
    expect(onValue).toHaveBeenLastCalledWith(
      expect.objectContaining({ moderation: true, moderation_on_failure: "block" }),
    );
  });

  it("termos por linha, limite vazio vira sem limite e aviso da saída em stream", async () => {
    const onValue = vi.fn();
    render(<Harness onValue={onValue} />);
    const topicos = screen.getByLabelText("Tópicos proibidos");
    fireEvent.blur(topicos, { target: { value: "política\n\n  futebol  \n" } });
    expect(onValue).toHaveBeenLastCalledWith(
      expect.objectContaining({ blocked_topics: ["política", "futebol"] }),
    );

    const max = screen.getByLabelText("Tamanho máximo da mensagem (caracteres)");
    fireEvent.change(max, { target: { value: "2000" } });
    expect(onValue).toHaveBeenLastCalledWith(expect.objectContaining({ max_input_chars: 2000 }));
    fireEvent.change(max, { target: { value: "" } });
    expect(onValue).toHaveBeenLastCalledWith(expect.objectContaining({ max_input_chars: null }));

    // desde o #403 o stream só publica o conteúdo final, depois do guardrail de saída
    expect(screen.getByText(/A resposta só sai depois desta checagem/)).toBeInTheDocument();
  });

  it("completa payload antigo sem seções", () => {
    const g = withDefaults({ prompt_injection: true } as Partial<Guardrails>);
    expect(g.pii?.mode).toBe("off");
    expect(g.output?.pii).toBe(false);
    expect(g.prompt_injection).toBe(true);
  });
});

function sse(eventType: string, data: object): string {
  return `event: ${eventType}\ndata: ${JSON.stringify(data)}\n\n`;
}

describe("TestPanel com guardrail", () => {
  it("mostra a mensagem de bloqueio como resposta, com o motivo, sem erro", async () => {
    const encoder = new TextEncoder();
    const body = new ReadableStream({
      start(c) {
        c.enqueue(encoder.encode(sse("RunStarted", { session_id: "s1", run_id: "r1" })));
        c.enqueue(
          encoder.encode(
            sse("RunError", {
              content: "Não posso ajudar com isso.",
              error_type: "input_check_error",
              error_id: "pii_detected",
              additional_data: { rule: "pii_detected", types: ["cpf"] },
            }),
          ),
        );
        c.close();
      },
    });
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, body } as unknown as Response));
    render(<TestPanel agentId="a1" defaultOpen />);
    await userEvent.type(screen.getByPlaceholderText(/Digite uma mensagem/i), "meu cpf");
    await userEvent.click(screen.getByRole("button", { name: /enviar/i }));

    await waitFor(() => expect(screen.getByText("Não posso ajudar com isso.")).toBeInTheDocument());
    expect(screen.getByRole("status")).toHaveTextContent(
      "bloqueado pelo guardrail · Dados pessoais",
    );
    expect(screen.queryByText("Erro ao executar agente.")).toBeNull();
  });
});

describe("RunsPanel", () => {
  it("mostra run bloqueado com o motivo", async () => {
    vi.mocked(client.GET).mockResolvedValue({
      data: {
        items: [
          {
            id: "1",
            agent_config_id: "a1",
            user_id: "ana",
            run_id: null,
            status: "blocked",
            duration_ms: 3,
            error: "Não posso ajudar com isso.",
            blocked_by: "prompt_injection",
            created_at: "2026-10-16T12:00:00Z",
          },
        ],
        total: 1,
        page: 1,
        page_size: 50,
      },
      error: undefined,
    } as never);
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <RunsPanel agentId="a1" />
      </QueryClientProvider>,
    );
    expect(await screen.findByText("Bloqueado")).toBeInTheDocument();
    expect(screen.getByText("Injeção de prompt")).toBeInTheDocument();
  });
});

describe("bloqueios no analytics", () => {
  it("resume os motivos mais comuns", async () => {
    const { blockedHint } = await import("@/lib/guardrail-labels");
    expect(blockedHint({ off_topic: 1, pii_detected: 5, prompt_injection: 2 })).toBe(
      "Dados pessoais 5 · Injeção de prompt 2",
    );
    expect(blockedHint({})).toBe("mensagens barradas por guardrail");
  });

  it("mostra o card de bloqueios separado das falhas", async () => {
    vi.mocked(client.GET).mockImplementation(async (path: string) => {
      if (path.includes("by-agent")) {
        return {
          data: [
            {
              agent_config_id: "a1",
              agent_name: "RH",
              total_runs: 10,
              error_rate: 0,
              blocked_runs: 3,
              total_tokens: 100,
              total_cost: 0.01,
            },
          ],
          error: undefined,
        } as never;
      }
      if (path.includes("timeseries") || path.endsWith("/costs"))
        return { data: [], error: undefined } as never;
      return {
        data: {
          total_runs: 10,
          error_rate: 0,
          blocked_runs: 3,
          blocked_by: { pii_detected: 3 },
          p50_ms: 800,
          p95_ms: 2000,
          total_tokens: 100,
          total_cost: 0.01,
          period_days: 30,
        },
        error: undefined,
      } as never;
    });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <AnalyticsPage />
      </QueryClientProvider>,
    );
    expect(await screen.findByText("Bloqueios", { selector: "dt" })).toBeInTheDocument();
    expect(screen.getByText("Dados pessoais 3")).toBeInTheDocument();
    expect(await screen.findByRole("columnheader", { name: "Bloqueios" })).toBeInTheDocument();
  });
});
