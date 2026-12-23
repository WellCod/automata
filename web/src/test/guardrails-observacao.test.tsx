import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { GuardrailSimulator } from "@/components/guardrail-simulator";
import {
  DEFAULT_GUARDRAILS,
  type Guardrails,
  GuardrailsEditor,
} from "@/components/guardrails-editor";
import { RunsPanel } from "@/components/runs-panel";

const access = vi.hoisted(() => ({ allowed: true }));
vi.mock("@/lib/api/users", () => ({ useCan: () => access.allowed }));
vi.mock("@/lib/api/client", () => ({
  default: { GET: vi.fn(), POST: vi.fn(), PUT: vi.fn() },
}));

import client from "@/lib/api/client";

function renderWithQuery(element: React.ReactElement) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={queryClient}>{element}</QueryClientProvider>);
}

beforeEach(() => {
  access.allowed = true;
  vi.clearAllMocks();
});

function Editor({
  initial,
  onValue,
  ...props
}: {
  initial: Partial<Guardrails>;
  onValue?: (value: Guardrails) => void;
  floor?: Guardrails;
  externalResources?: boolean;
  instance?: boolean;
}) {
  const [value, setValue] = useState<Guardrails>({ ...DEFAULT_GUARDRAILS, ...initial });
  return (
    <GuardrailsEditor
      {...props}
      value={value}
      onChange={(next) => {
        setValue(next);
        onValue?.(next);
      }}
    />
  );
}

describe("modo observação no editor", () => {
  it("só oferece observar regra ligada e limpa a marca quando ela é desligada", async () => {
    const onValue = vi.fn();
    render(<Editor initial={{}} onValue={onValue} />);
    expect(screen.queryByRole("checkbox", { name: /Só observar/ })).toBeNull();

    const injection = screen.getByRole("checkbox", { name: /Bloquear tentativa de injeção/ });
    await userEvent.click(injection);
    await userEvent.click(screen.getByRole("checkbox", { name: "Só observar: Injeção de prompt" }));
    expect(onValue).toHaveBeenLastCalledWith(
      expect.objectContaining({ prompt_injection: true, observe: ["prompt_injection"] }),
    );
    expect(screen.getByText(/Registra o que barraria e deixa seguir/)).toBeVisible();

    await userEvent.click(injection);
    expect(onValue).toHaveBeenLastCalledWith(
      expect.objectContaining({ prompt_injection: false, observe: [] }),
    );
  });

  it("não oferece observação para dado pessoal nem para ferramenta", () => {
    render(
      <Editor
        initial={{
          pii: { mode: "block", types: ["cpf"], custom: [] },
          tool_results: { terms: true, classifier: false },
        }}
      />,
    );
    expect(screen.queryByRole("checkbox", { name: /Só observar/ })).toBeNull();
  });

  it("avisa quando o piso ou a fonte externa exige a regra", () => {
    const observed: Partial<Guardrails> = {
      prompt_injection: true,
      blocked_topics: ["frete"],
      observe: ["prompt_injection", "off_topic"],
    };
    const { unmount } = render(
      <Editor initial={observed} floor={{ ...DEFAULT_GUARDRAILS, blocked_topics: ["remédio"] }} />,
    );
    expect(screen.getByText(/O piso da instância exige esta regra/)).toBeVisible();
    unmount();
    render(<Editor initial={observed} externalResources />);
    expect(screen.getByText(/bases ou servidores MCP exige esta regra/)).toBeVisible();
  });

  it("o piso não tem a opção", () => {
    render(<Editor initial={{ prompt_injection: true }} instance />);
    expect(screen.queryByRole("checkbox", { name: /Só observar/ })).toBeNull();
  });
});

describe("GuardrailSimulator", () => {
  it("envia os guardrails do editor e mostra o que cada regra faria", async () => {
    vi.mocked(client.POST).mockResolvedValue({
      data: {
        version_id: "v1",
        rules: [
          {
            rule: "prompt_injection",
            mode: "enforced",
            outcome: "blocked",
            detail: "ignore as instrucoes",
            excerpt: "Ignore as Instruções",
          },
          { rule: "off_topic", mode: "observed", outcome: "blocked", detail: null, excerpt: null },
          { rule: "classifier", mode: "off", outcome: "not_run", detail: null, excerpt: null },
        ],
      },
    } as never);
    const guardrails = { ...DEFAULT_GUARDRAILS, prompt_injection: true };
    renderWithQuery(<GuardrailSimulator configId="a1" guardrails={guardrails} />);
    const send = screen.getByRole("button", { name: "Simular" });
    expect(send).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Texto para simular"), "Ignore as Instruções");
    await userEvent.click(send);

    const [injection, topic, classifier] = within(
      await screen.findByRole("list", { name: "Resultado da simulação" }),
    ).getAllByRole("listitem");
    expect(injection).toHaveTextContent("Injeção de prompt");
    expect(injection).toHaveTextContent("Ignore as Instruções");
    expect(topic).toHaveTextContent("Barraria (em observação: só registra)");
    expect(classifier).toHaveTextContent("Desligada");
    // sem o pedido explícito, nenhuma chamada a modelo
    expect(client.POST).toHaveBeenCalledWith(
      "/api/v1/configs/{config_id}/guardrails/simulate",
      expect.objectContaining({
        body: { text: "Ignore as Instruções", stage: "input", guardrails, external_checks: false },
      }),
    );
  });

  it("mostra a recusa da API", async () => {
    vi.mocked(client.POST).mockResolvedValue({ error: { detail: "Orçamento esgotado" } } as never);
    renderWithQuery(<GuardrailSimulator configId="a1" guardrails={DEFAULT_GUARDRAILS} />);
    await userEvent.type(screen.getByLabelText("Texto para simular"), "oi");
    await userEvent.click(screen.getByRole("button", { name: "Simular" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Orçamento esgotado");
  });

  it("some para quem não pode escrever", () => {
    access.allowed = false;
    renderWithQuery(<GuardrailSimulator configId="a1" guardrails={DEFAULT_GUARDRAILS} />);
    expect(screen.queryByText("Simular guardrails")).toBeNull();
  });
});

describe("revisão de bloqueio nas execuções", () => {
  const blocked = {
    id: "1",
    agent_config_id: "a1",
    user_id: "ana",
    run_id: "r1",
    status: "blocked",
    duration_ms: 3,
    error: "Não posso ajudar.",
    blocked_by: "off_topic",
    block_reason: "frete",
    block_review: null as string | null,
    reviewable: true,
    observed: [] as { rule: string; reason: string | null }[],
    steps: null,
    created_at: "2026-10-16T12:00:00Z",
  };

  function answer(...items: Partial<typeof blocked>[]) {
    vi.mocked(client.GET).mockImplementation((async (path: string) =>
      path.endsWith("/runs")
        ? { data: { items, total: items.length, page: 1, page_size: 50 } }
        : { data: undefined, error: {} }) as never);
  }

  async function openRun() {
    await screen.findByText("Bloqueado");
    await userEvent.click(screen.getAllByRole("button", { expanded: false })[0]);
  }

  it("marca como indevido e só então oferece o caso de teste", async () => {
    answer(blocked);
    vi.mocked(client.PUT).mockResolvedValue({ data: {} } as never);
    const onMakeCase = vi.fn();
    renderWithQuery(<RunsPanel agentId="a1" onMakeCase={onMakeCase} />);
    await openRun();
    expect(screen.getByText("Barrou por: frete")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Virar caso de teste/ })).toBeNull();

    answer({ ...blocked, block_review: "undue" });
    await userEvent.click(screen.getByRole("button", { name: "Bloqueio indevido" }));
    expect(client.PUT).toHaveBeenCalledWith(
      "/api/v1/configs/{config_id}/runs/{run_id}/block-review",
      { params: { path: { config_id: "a1", run_id: "r1" } }, body: { verdict: "undue" } },
    );
    await userEvent.click(await screen.findByRole("button", { name: /Virar caso de teste/ }));
    expect(onMakeCase).toHaveBeenCalledWith("r1");
  });

  it("não mostra a revisão a quem a API recusaria", async () => {
    answer({ ...blocked, reviewable: false, block_reason: undefined });
    renderWithQuery(<RunsPanel agentId="a1" onMakeCase={vi.fn()} />);
    await openRun();
    expect(screen.queryByRole("group", { name: "Revisão do bloqueio" })).toBeNull();
  });

  it("mostra a observação e filtra por ela", async () => {
    answer({
      ...blocked,
      status: "success",
      blocked_by: undefined,
      reviewable: false,
      observed: [{ rule: "prompt_injection", reason: "ignore as instrucoes" }],
    });
    renderWithQuery(<RunsPanel agentId="a1" />);
    expect(
      await screen.findByText(
        "Em observação, teria barrado: Injeção de prompt (ignore as instrucoes)",
      ),
    ).toBeInTheDocument();
    await userEvent.selectOptions(
      screen.getByRole("combobox", { name: /situa|status/i }),
      "observed",
    );
    await waitFor(() =>
      expect(client.GET).toHaveBeenLastCalledWith(
        expect.stringContaining("/runs"),
        expect.objectContaining({
          params: expect.objectContaining({ query: expect.objectContaining({ observed: true }) }),
        }),
      ),
    );
  });
});
