import { afterEach, describe, expect, it, vi } from "vitest";
import client from "@/lib/api/client";
import { compareVersion } from "@/lib/run-comparison";

vi.mock("@/lib/api/client", () => ({ default: { GET: vi.fn() } }));

function stream(events: [string, object][]) {
  return new Response(
    events.map(([event, data]) => `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`).join(""),
  );
}

const target = {
  configId: "config",
  kind: "agents" as const,
  version: { id: "draft", version_number: 2 },
  message: "Qual é o prazo?",
  signal: new AbortController().signal,
  onRunId: vi.fn(),
};

afterEach(() => {
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

describe("comparação de versões", () => {
  it("pede a versão exata em sessão nova e associa custo e tempo ao run correto", async () => {
    const tool = { tool_name: "buscar_prazos", tool_call_id: "tool-1" };
    const fetch = vi.fn().mockResolvedValue(
      stream([
        ["RunStarted", { run_id: "draft-run" }],
        ["ToolCallStarted", { tool }],
        ["ToolCallCompleted", { tool }],
        ["RunContent", { content: "Prazo de " }],
        ["RunContent", { content: "três dias." }],
        ["RunCompleted", { run_id: "draft-run" }],
      ]),
    );
    vi.stubGlobal("fetch", fetch);
    vi.mocked(client.GET).mockResolvedValue({
      data: { duration_ms: 830, cost: 0, status: "success" },
    } as never);

    const result = await compareVersion(target);

    const [url, { body }] = fetch.mock.calls[0];
    expect(url).toBe("/api/agents/config/runs");
    expect(body.get("message")).toBe("Qual é o prazo?");
    expect(body.has("session_id")).toBe(false);
    expect(JSON.parse(body.get("factory_input"))).toEqual({
      version_id: "draft",
      comparison: true,
    });
    expect(client.GET).toHaveBeenCalledWith(
      "/api/v1/configs/{config_id}/runs/{run_id}/metrics",
      expect.objectContaining({ params: { path: { config_id: "config", run_id: "draft-run" } } }),
    );
    expect(result).toMatchObject({
      status: "done",
      response: "Prazo de três dias.",
      tools: ["buscar_prazos"],
      cost: 0,
      duration: 830,
      observedTime: false,
    });
  });

  it("no workflow usa a resposta final, inclui ferramenta da etapa e mantém a pausa independente", async () => {
    const run = (paused: boolean) =>
      stream([
        ["WorkflowStarted", { run_id: "workflow-run" }],
        ["RunContent", { content: "Texto interno da etapa" }],
        ["ToolCallStarted", { step_name: "Triagem", tool: { tool_name: "buscar" } }],
        paused
          ? ["WorkflowPaused", { run_id: "workflow-run" }]
          : ["WorkflowCompleted", { content: { prazo: 3 } }],
      ]);
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValueOnce(run(false)).mockResolvedValueOnce(run(true)),
    );
    vi.mocked(client.GET).mockResolvedValue({ error: {} } as never);

    const done = await compareVersion({ ...target, kind: "workflows" });
    const paused = await compareVersion({ ...target, kind: "workflows" });

    expect(done).toMatchObject({
      status: "done",
      response: '{\n  "prazo": 3\n}',
      tools: ["Triagem · buscar"],
      cost: null,
      observedTime: true,
    });
    expect(paused).toMatchObject({ status: "paused", response: "", tools: ["Triagem · buscar"] });
  });
});
