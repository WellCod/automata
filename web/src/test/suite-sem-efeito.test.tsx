import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import OperationsPage from "@/app/operacao/page";
import { EvalCaseForm } from "@/components/eval-case-form";
import { EvalScheduleSection } from "@/components/eval-schedule-section";
import { EvalSuitePanel } from "@/components/eval-suite-panel";
import { caseErrors } from "@/lib/eval-checks";

vi.mock("@/lib/api/client", () => ({
  default: { GET: vi.fn(), POST: vi.fn(), PUT: vi.fn(), DELETE: vi.fn() },
}));

import client from "@/lib/api/client";

const CONFIG = "/api/v1/configs/{config_id}";
const CANCEL = "crm_cancelar_assinatura";
const SEARCH = "crm_buscar_cliente";

function wrapper({ children }: { children: React.ReactNode }) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>;
}

// respostas da API por rota; cada teste troca o que precisa
let answers: Record<string, unknown>;

const tool = (name: string, real: boolean, readOnly: boolean | null = null) => ({
  name,
  read_only: readOnly,
  requires_confirmation: false,
  simulated_cases: real ? 0 : 1,
  real,
});

const report = (real: string[], writes: string[]) => ({
  version_id: "v1",
  total_cases: 1,
  tools: [tool(CANCEL, real.includes(CANCEL)), tool(SEARCH, real.includes(SEARCH), true)],
  real,
  writes,
  unmatched: [],
});

const suiteCase = {
  id: "c1",
  agent_config_id: "a1",
  name: "cancela",
  input: "Cancele o cliente 42",
  context: [],
  checks: [
    {
      type: "judge",
      criteria: "Confirma o cancelamento",
      mode: "numeric",
      threshold: 7,
      repeat: 3,
    },
  ],
  tool_responses: { [CANCEL]: "ok" },
  source_run_id: null,
  position: 0,
  updated_by: "u",
  created_at: "2026-12-22T10:00:00Z",
  updated_at: "2026-12-22T10:00:00Z",
};

const run = (extra: object = {}) => ({
  id: "r1",
  agent_config_id: "a1",
  version_id: "v1",
  version_number: 2,
  version_status: "published",
  status: "completed",
  total: 1,
  passed: 1,
  failed: 0,
  not_evaluated: 0,
  error: null,
  judge_model: "gpt-4o-mini",
  total_tokens: 81,
  cost: 0.0021,
  started_by: "u",
  trigger: "manual",
  target: null,
  verdict: "passed",
  created_at: "2026-12-22T10:00:00Z",
  started_at: null,
  finished_at: null,
  content_expired_at: null,
  model_id: null,
  ...extra,
});

const schedule = (extra: object = {}) => ({
  agent_config_id: "a1",
  cron_expr: "0 8 * * *",
  timezone: "America/Sao_Paulo",
  target: "current",
  judge_model: null,
  enabled: true,
  next_run_at: null,
  last_attempt_at: null,
  last_run_id: null,
  last_error: null,
  accepted_tools: null,
  accepted_by: null,
  accepted_at: null,
  pending_tools: [],
  blocked_at: null,
  webhook_host: null,
  webhook_last_status: null,
  webhook_last_at: null,
  updated_by: "u",
  updated_at: "2026-12-22T10:00:00Z",
  ...extra,
});

beforeEach(() => {
  vi.clearAllMocks();
  answers = {
    "/api/v1/me": { role: "owner", scopes: ["agent_os:admin"] },
    "/api/v1/models/capabilities": { "gpt-4o-mini": { structured_output: true } },
    "/api/v1/models/availability": {
      "claude-haiku-4-5": true,
      "claude-sonnet-4-6": true,
      "gpt-4o": false,
    },
    [`${CONFIG}/eval-cases`]: [suiteCase],
    [`${CONFIG}/eval-runs`]: [],
    [`${CONFIG}/eval-tools`]: report([SEARCH], []),
    [`${CONFIG}/eval-schedule`]: null,
    [`${CONFIG}/eval-model-comparisons`]: [],
    [`${CONFIG}/eval-settings`]: {
      require_passing_evals: false,
      draft_version_id: null,
      draft_run: null,
      can_publish: true,
      reason: null,
    },
  };
  vi.mocked(client.GET).mockImplementation((async (path: string) => ({
    data: path in answers ? answers[path] : [],
    error: undefined,
    response: { status: 200 },
  })) as never);
});

const panel = () =>
  render(<EvalSuitePanel configId="a1" currentVersion={{ id: "v1", version_number: 2 }} />, {
    wrapper,
  });

describe("caso com ferramenta simulada", () => {
  it("simula pelo nome oferecido e recusa a resposta vazia", async () => {
    const onSave = vi.fn();
    const user = userEvent.setup();
    render(
      <EvalCaseForm
        mcpTools={[CANCEL, SEARCH]}
        saving={false}
        onSave={onSave}
        onCancel={() => {}}
      />,
    );
    await user.type(screen.getByLabelText("Nome do caso"), "cancela");
    await user.type(screen.getByLabelText("Mensagem de entrada"), "Cancele");
    await user.type(screen.getByLabelText("Texto da checagem 1"), "feito");
    await user.click(screen.getByRole("button", { name: `Simular ${CANCEL}` }));
    expect(screen.getByRole("button", { name: "Salvar caso" })).toBeDisabled();
    await user.type(screen.getByLabelText(`Resposta simulada de ${CANCEL}`), "cancelada");
    await user.click(screen.getByRole("button", { name: "Salvar caso" }));
    expect(onSave).toHaveBeenCalledWith(
      expect.objectContaining({ tool_responses: { [CANCEL]: "cancelada" } }),
    );
  });

  it("editar o caso mantém as respostas simuladas e a repetição", async () => {
    vi.mocked(client.PUT).mockResolvedValue({ data: suiteCase, error: undefined } as never);
    const user = userEvent.setup();
    panel();
    expect(await screen.findByText(`Simula: ${CANCEL}`)).toBeInTheDocument();
    expect(screen.getByText("Critério do juiz (3 vezes)")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Editar cancela" }));
    await user.click(screen.getByRole("button", { name: "Salvar caso" }));
    await waitFor(() => expect(client.PUT).toHaveBeenCalled());
    expect(vi.mocked(client.PUT).mock.calls[0]![1]).toMatchObject({
      body: { tool_responses: { [CANCEL]: "ok" }, checks: [{ repeat: 3 }] },
    });
  });

  it("número par de repetições avisa que empate não passa", async () => {
    const user = userEvent.setup();
    render(
      <EvalCaseForm
        initial={{ name: "a", input: "b", checks: suiteCase.checks as never }}
        saving={false}
        onSave={vi.fn()}
        onCancel={() => {}}
      />,
    );
    expect(screen.queryByText(/Empate não passa/)).toBeNull();
    await user.selectOptions(screen.getByLabelText("Repetições do juiz da checagem 1"), "4");
    expect(screen.getByText(/Empate não passa/)).toBeInTheDocument();
  });

  it("resposta simulada vazia é erro do caso", () => {
    const checks = [{ type: "text", kind: "not_empty", value: "" }] as never;
    expect(
      caseErrors({ name: "a", input: "b", checks, tool_responses: { [CANCEL]: " " } }),
    ).toEqual(["Preencha ou remova a resposta simulada vazia."]);
  });
});

describe("rodar", () => {
  it("diz quantas ferramentas reais vai executar e quantas podem alterar dados", async () => {
    answers[`${CONFIG}/eval-tools`] = report([SEARCH, CANCEL], [CANCEL]);
    panel();
    const section = screen.getByRole("region", { name: "Rodar a suíte" });
    expect(
      await within(section).findByText(/Vai executar 2 ferramentas reais \(1 pode alterar dados\)/),
    ).toBeInTheDocument();
  });

  it("mostra a nota de cada vez do juiz repetido", async () => {
    answers[`${CONFIG}/eval-runs`] = [run()];
    const attempt = (score: number, status: string) => ({
      status,
      passed: status === "passed",
      score,
      reason: `nota ${score} por clareza`,
      duration_ms: 900,
    });
    answers[`${CONFIG}/eval-runs/{run_id}`] = {
      ...run(),
      results: [
        {
          id: "x1",
          case_id: "c1",
          case_name: "cancela",
          position: 0,
          status: "failed",
          checks: [
            {
              type: "judge",
              passed: false,
              attempts: [attempt(9, "passed"), attempt(3, "failed")],
            },
          ],
          output: "ok",
          tools_called: [],
          duration_ms: 1800,
          error: null,
          session_id: null,
        },
      ],
    };
    panel();
    const result = await screen.findByRole("listitem", { name: "cancela: falhou" });
    expect(within(result).getByText(/passou em 1 de 2 vezes/)).toBeInTheDocument();
    expect(within(result).getByText(/2ª vez: falhou · nota 3/)).toBeInTheDocument();
  });
});

describe("agenda", () => {
  const section = () =>
    render(<EvalScheduleSection configId="a1" needsJudge={false} judgeModels={[]} />, { wrapper });

  it("o proprietário aceita a lista mostrada antes de agendar", async () => {
    answers[`${CONFIG}/eval-tools`] = report([CANCEL], [CANCEL]);
    vi.mocked(client.PUT).mockResolvedValue({ data: schedule(), error: undefined } as never);
    const user = userEvent.setup();
    section();
    const accept = await screen.findByLabelText("Aceito que a agenda execute estas ferramentas");
    expect(screen.getByRole("button", { name: "Agendar" })).toBeDisabled();
    await user.click(accept);
    await user.click(screen.getByRole("button", { name: "Agendar" }));
    expect(vi.mocked(client.PUT).mock.calls[0]![1]).toMatchObject({
      body: { accept_tools: [CANCEL] },
    });
  });

  it("quem não é proprietário vê o motivo e não o aceite", async () => {
    answers["/api/v1/me"] = { role: "editor", scopes: ["evals:write"] };
    answers[`${CONFIG}/eval-tools`] = report([CANCEL], [CANCEL]);
    answers[`${CONFIG}/eval-schedule`] = schedule({
      blocked_at: "2026-12-22T11:00:00Z",
      pending_tools: [CANCEL],
      last_error: "sem aceite",
    });
    section();
    expect(await screen.findByText(/Só o proprietário pode aceitar/)).toBeInTheDocument();
    expect(screen.queryByRole("checkbox")).toBeNull();
    expect(screen.getByRole("alert")).toHaveTextContent(/A agenda está parada desde/);
    expect(screen.getByRole("button", { name: "Salvar agendamento" })).toBeDisabled();
  });

  it("com o aceite de pé, salva sem pedir de novo", async () => {
    answers[`${CONFIG}/eval-tools`] = report([CANCEL], [CANCEL]);
    answers[`${CONFIG}/eval-schedule`] = schedule({
      accepted_tools: [CANCEL],
      accepted_at: "2026-12-22T11:00:00Z",
    });
    vi.mocked(client.PUT).mockResolvedValue({ data: schedule(), error: undefined } as never);
    const user = userEvent.setup();
    section();
    expect(await screen.findByText(/Ferramentas aceitas em/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Salvar agendamento" }));
    expect(vi.mocked(client.PUT).mock.calls[0]![1]).not.toHaveProperty("body.accept_tools");
  });

  it("a caixa de entrada lista a agenda parada com link para a suíte", async () => {
    answers["/api/v1/operations/stopped-suites"] = [
      { config_id: "a1", name: "Atendimento", kind: "team", blocked_at: "2026-12-22T11:00:00Z" },
    ];
    render(<OperationsPage />, { wrapper });
    expect(await screen.findByRole("link", { name: /Atendimento/ })).toHaveAttribute(
      "href",
      "/times/a1?aba=suite",
    );
  });
});

describe("comparação de modelos", () => {
  it("compara de 2 a 4 modelos com chave e mostra acerto, custo e tempo", async () => {
    const comparison = {
      id: "cmp",
      status: "completed",
      version_number: 2,
      created_at: "2026-12-22T10:00:00Z",
      models: [
        {
          model_id: "claude-haiku-4-5",
          run: run({ id: "r-haiku", model_id: "claude-haiku-4-5", trigger: "manual" }),
          avg_duration_ms: 1500,
        },
        {
          model_id: "claude-sonnet-4-6",
          run: run({ id: "r-sonnet", status: "failed", passed: 0, cost: null }),
          avg_duration_ms: null,
        },
      ],
    };
    vi.mocked(client.POST).mockImplementation((async () => {
      answers[`${CONFIG}/eval-model-comparisons`] = [comparison];
      return { data: comparison, error: undefined };
    }) as never);
    const user = userEvent.setup();
    panel();
    const section = await screen.findByRole("region", { name: "Comparar modelos" });
    const button = within(section).getByRole("button", { name: "Comparar modelos" });
    expect(await within(section).findByLabelText(/gpt-4o/)).toBeDisabled();
    await user.click(within(section).getByLabelText("claude-haiku-4-5"));
    await user.click(within(section).getByLabelText("claude-sonnet-4-6"));
    // caso com juiz: a API recusaria sem o modelo
    expect(button).toBeDisabled();
    await user.selectOptions(screen.getByLabelText("Modelo do juiz"), "gpt-4o-mini");
    expect(within(section).getByText(/6 respostas no total/)).toBeInTheDocument();
    await user.click(button);
    expect(vi.mocked(client.POST).mock.calls[0]![1]).toMatchObject({
      body: {
        version_id: "v1",
        models: ["claude-haiku-4-5", "claude-sonnet-4-6"],
        judge_model: "gpt-4o-mini",
      },
    });
    const row = await within(section).findByRole("row", { name: /^claude-haiku-4-5/ });
    expect(row).toHaveTextContent("1 de 1");
    expect(row).toHaveTextContent("1,5 s");
    expect(within(section).getByRole("row", { name: /^claude-sonnet-4-6/ })).toHaveTextContent(
      "Não rodou",
    );
  });

  it("workflow não oferece a comparação", async () => {
    render(
      <EvalSuitePanel
        configId="a1"
        kind="workflow"
        currentVersion={{ id: "v1", version_number: 2 }}
      />,
      { wrapper },
    );
    await screen.findByText("cancela");
    expect(screen.queryByRole("region", { name: "Comparar modelos" })).toBeNull();
  });
});
